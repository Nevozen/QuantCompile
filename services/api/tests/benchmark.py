"""Measure a private 1m OHLCV workload in a disposable workspace, never the user's database."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy, new_launch_token
from quantcompile.application import datasets, runs
from quantcompile.application.bootstrap import open_application
from quantcompile.backtesting.plans import RunPlan
from quantcompile.config import MIB, Settings
from quantcompile.datasets.models import Columns, DatasetImport
from quantcompile.strategies.signals import SMA_SOURCE
from quantcompile.workspace import Workspace

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
else:
    import resource


def peak_mib() -> float:
    if sys.platform == "win32":

        class Counters(ctypes.Structure):
            _fields_ = [
                ("size", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak", ctypes.c_size_t),
                ("other", ctypes.c_size_t * 7),
            ]

        counters = Counters()
        size = ctypes.sizeof(counters)
        process = ctypes.WinDLL("kernel32").GetCurrentProcess
        process.restype = wintypes.HANDLE
        info = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not info(process(), ctypes.byref(counters), size):
            raise OSError("Cannot read peak working set.")
        return float(counters.peak) / MIB
    else:
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return rss / (MIB if sys.platform == "darwin" else 1024)


@contextmanager
def measure(name: str, count: int = 1) -> Iterator[None]:
    wall, cpu = time.perf_counter(), time.process_time()
    yield
    elapsed, used = time.perf_counter() - wall, time.process_time() - cpu
    print(
        f"{name}: wall={elapsed * 1000 / count:.2f}ms cpu={used * 1000 / count:.2f}ms "
        f"peak={peak_mib():.1f}MiB",
        flush=True,
    )


def strategy(client: TestClient, root: str) -> str:
    [spec] = client.get(f"{root}/specifications").json()["items"]
    url = f"/api/v1/specifications/{spec['id']}/revisions"
    doc = client.get(f"{url}/1").json()["content"]
    doc["research_mode"] = "adaptation"
    doc["market"].update(asset_class="crypto_spot", symbols=["TEST"], timeframe="1m", venue="test")
    for assumption in doc["assumptions"]:
        assumption["status"] = "approved"
    revision = client.post(url, json={"content_text": json.dumps(doc), "base_revision": 1})
    revision.raise_for_status()
    approved = client.post(
        f"{url}/2/approve",
        json={"content_sha256": revision.json()["content_sha256"], "approved_by": "Benchmark"},
    )
    approved.raise_for_status()
    code = client.post(
        f"{root}/strategies",
        json={
            "specification_revision_id": approved.json()["id"],
            "base_version": 0,
            "source": SMA_SOURCE,
        },
    ).json()
    client.post(
        f"{root}/strategies/{code['id']}/review",
        json={
            "content_sha256": code["content_sha256"],
            "decision": "approved",
            "reviewer": "Benchmark",
        },
    ).raise_for_status()
    return str(code["id"])


def exercise(workspace: Workspace, client: TestClient, path: Path, repeat: int) -> None:
    project = client.post("/api/v1/projects/sample").json()["id"]
    root = f"/api/v1/projects/{project}"
    declaration = DatasetImport(
        symbol="TEST",
        venue="test",
        timeframe="1m",
        timezone="UTC",
        timestamp_convention="bar_open",
        source="Local benchmark",
        license="Private",
        columns=Columns(
            timestamp="time", open="open", high="high", low="low", close="close", volume="volume"
        ),
    )
    with path.open("rb") as stream, measure("import (CPU and peak exclude worker)"):
        data, report = datasets.import_dataset(workspace, project, stream, declaration)
    store = workspace.artifacts
    print(
        f"rows={report.rows} missing={report.missing_bars} source={path.stat().st_size} "
        f"normalized={store.path(data.parquet_sha256).stat().st_size} bytes"
    )
    original = set(store.digests())
    with path.open("rb") as stream, measure("same-project reimport (API process)"):
        duplicate, again = datasets.import_dataset(workspace, project, stream, declaration)
    assert duplicate.id != data.id
    assert report == again
    assert original == set(store.digests())
    url = f"{root}/runs"
    request = {
        "dataset_id": data.id,
        "strategy_id": strategy(client, root),
        "initial_cash": "10000",
    }
    end = report.last_timestamp
    preview = client.post(f"{url}/preview", json=request)
    preview.raise_for_status()
    review = preview.json()["review"]
    plan = RunPlan.model_validate(review["plan"])
    short = plan.model_copy(update={"start": end - timedelta(minutes=119)})
    with measure("verified last 120 minutes (first read)"):
        expected = runs.read_window(workspace, short)
        assert expected[0].timestamp == short.start
        assert expected[-1].timestamp == end
    with measure("verified last 120 minutes (repeat)", repeat):
        for _ in range(repeat):
            assert runs.read_window(workspace, short) == expected
    if report.rows <= 100_000:
        study = {
            "hypothesis": "Timing only",
            "holdout_start": (end - timedelta(days=7)).isoformat(),
        }
        with measure("holdout preview", repeat):
            for _ in range(repeat):
                result = client.post(f"{url}/preview", json={**request, "experiment": study})
                result.raise_for_status()
    before = set(store.digests())
    with measure("approved backtest"):
        run = client.post(
            url,
            json={
                "request": request,
                "approval_id": review["approval_id"],
                "expires_at": review["expires_at"],
                "approved_by": "Benchmark",
                "content_sha256": preview.json()["content_sha256"],
            },
        )
        run.raise_for_status()
        job_id = run.json()["job"]["id"]
        route = f"{url}/{job_id}"
        deadline = time.monotonic() + 600
        while (view := client.get(route).json())["job"]["state"] in {"queued", "running"}:
            assert time.monotonic() < deadline, "Backtest timed out"
            time.sleep(0.05)
        assert view["job"]["state"] == "succeeded", view["job"]["error_code"]
    manifest = view["manifest"]
    assert manifest["bars"] == report.rows
    stored = sum(store.path(key).stat().st_size for key in set(store.digests()) - before)
    if manifest.get("storage"):
        with measure("open results (overview + first fills)"):
            overview = client.get(f"{route}/overview", headers={"Accept-Encoding": "gzip"})
            overview.raise_for_status()
        size = int(overview.headers["content-length"])
        assert overview.json()["bars"] == report.rows
        assert len(overview.json()["first_fills"]["fills"]) <= 25
        with measure("inspect one bar"):
            point = client.get(f"{route}/points/{report.rows // 2}")
            point.raise_for_status()
        # TestClient would buffer the entire streaming response. Verify the same body directly.
        with workspace.sessions() as session:
            job = runs.get_run(session, project, job_id)
            chunks = runs.result_body(workspace, job)
            assert not isinstance(chunks, bytes)
            digest = hashlib.sha256()
            logical = 0
            for chunk in chunks:
                digest.update(chunk)
                logical += len(chunk)
            assert digest.hexdigest() == manifest["results_sha256"]
    else:
        with measure("open results"):
            response = client.get(f"{route}/results")
            response.raise_for_status()
        assert hashlib.sha256(response.content).hexdigest() == manifest["results_sha256"]
        logical = len(response.content)
        size = int(response.headers["content-length"])
    print(f"logical={logical} stored={stored} body={size} bytes hash={manifest['results_sha256']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="UTC time,open,high,low,close,volume; >7 days")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    token = new_launch_token()
    policy = AccessPolicy.for_local(token=token, host="127.0.0.1", port=8765)
    with (
        tempfile.TemporaryDirectory() as folder,
        closing(open_application(Settings(Path(folder), job_workers=1))) as workspace,
        TestClient(
            create_app(workspace, policy),
            base_url="http://127.0.0.1:8765",
            headers={"Authorization": f"Bearer {token}"},
        ) as client,
    ):
        exercise(workspace, client, args.file, max(1, args.repeat))


if __name__ == "__main__":
    main()
