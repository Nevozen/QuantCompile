from __future__ import annotations

import hashlib
import io
import json
import time
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from quantcompile.api.security import AccessPolicy
from quantcompile.cli import main
from quantcompile.datasets.models import DatasetImport
from quantcompile.errors import InvalidRequestError
from quantcompile.privacy import check_download, require_shareable
from quantcompile.research.archive import ROOT, can_include, unpack
from quantcompile.strategies.signals import SMA_SOURCE
from quantcompile.workspace import Workspace

EXAMPLE = Path(__file__).resolve().parents[3] / "fixtures/datasets/synthetic/syn-usd-1d.csv"


def _run(
    client: TestClient, example: tuple[str, dict[str, str]], hypothesis: str | None = None
) -> tuple[str, dict[str, Any]]:
    url, inputs = example
    request: dict[str, Any] = dict(inputs)
    if hypothesis:
        request["experiment"] = {"hypothesis": hypothesis, "holdout_start": "2021-01-01T00:00:00Z"}
    preview = client.post(url + "/preview", json=request).json()
    ticket = preview["review"]
    submission = client.post(
        url,
        json={
            "request": request,
            "approval_id": ticket["approval_id"],
            "expires_at": ticket["expires_at"],
            "content_sha256": preview["content_sha256"],
            "approved_by": "Private reviewer",
        },
    )
    assert submission.status_code == 202, submission.text
    path = url + "/" + submission.json()["job"]["id"]
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        run: dict[str, Any] = client.get(path).json()
        if run["job"]["state"] not in {"running", "queued"}:
            assert run["job"]["state"] == "succeeded", run["job"]
            return path + "/export", run
        time.sleep(0.05)
    raise AssertionError("Run did not finish")


def test_parquet_replay_needs_the_exact_external_source(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    workspace: Workspace,
    tmp_path: Path,
) -> None:
    runs, request = example_run
    datasets = runs.removesuffix("/runs") + "/datasets"
    [example] = client.get(datasets).json()["items"]
    source = workspace.artifacts.path(example["parquet_sha256"])
    with source.open("rb") as stream:
        imported = client.post(
            datasets,
            files={"file": ("source.parquet", stream)},
            data={"declaration": json.dumps({**example["declaration"], "license": "CC0"})},
        )
    assert imported.status_code == 201
    inputs = {
        **request,
        "dataset_id": imported.json()["version"]["id"],
        "start": "2020-03-01T00:00:00Z",
    }
    url, run = _run(client, (runs, inputs), "Hold out the last year")
    options = {"results_sha256": run["manifest"]["results_sha256"]}
    denied = client.post(
        url, json={**options, "include_dataset": True, "redistribution_confirmed": True}
    )
    assert denied.status_code == 422
    archive = tmp_path / "research.zip"
    archive.write_bytes(client.post(url, json=options).content)
    args = ["verify", str(archive), "--replay", "--parquet"]
    assert main([*args, str(source)]) == 0
    assert main([*args, str(EXAMPLE)]) != 0


def test_clean_replay_includes_all_scenarios_and_no_private_workspace(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, run = _run(client, example_run, "Compare frozen signals")
    request = {"results_sha256": run["manifest"]["results_sha256"]}
    assert client.post(url, json={**request, "include_dataset": True}).status_code == 422
    assert client.post(url, json={"results_sha256": "0" * 64}).status_code == 409
    other = url.replace(run["plan"]["project_id"], "different")
    assert client.post(other, json=request).status_code == 404
    options = {**request, "include_dataset": True, "redistribution_confirmed": True}
    response = client.post(url, json=options)
    assert response.status_code == 200, response.text[:100]
    assert response.headers["content-type"] == "application/zip"
    raw = response.content
    assert response.headers["X-Package-Sha256"] == hashlib.sha256(raw).hexdigest()
    assert client.post(url, json=options).content == raw
    assert b"Private reviewer" not in raw
    assert b"%PDF-" not in raw
    assert b"test-launch-token" not in raw
    manifest, members = unpack(raw)
    assert members["strategy.py"] == SMA_SOURCE.encode()
    assert members["equity.parquet"].startswith(b"PAR1")
    assert members["trades.csv"].count(b"strategy,") == 4
    assert members["dataset.csv"].count(b"\n") == 732
    assert b"no reported metric" in members["report.md"]
    assert manifest.validation
    report = json.loads(members["validation.json"])
    assert len(report["outcomes"]) == 4
    assert (
        manifest.validation.report_sha256 == hashlib.sha256(members["validation.json"]).hexdigest()
    )
    data_dir = tmp_path / "not-created"
    monkeypatch.setenv("QUANTCOMPILE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")
    package = tmp_path / "offline study.zip"
    package.write_bytes(raw)
    assert main(["verify", str(package), "--sha256", "b" * 64]) != 0
    assert (
        main(["verify", str(package), "--sha256", response.headers["X-Package-Sha256"], "--replay"])
        == 0
    )
    assert "replay matched" in capsys.readouterr().out
    assert not data_dir.exists()


def test_bars_omitted_by_default_require_the_exact_original_csv(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url, run = _run(client, example_run)
    response = client.post(url, json={"results_sha256": run["manifest"]["results_sha256"]})
    assert response.status_code == 200
    raw = response.content
    _, members = unpack(raw)
    assert "dataset.csv" not in members
    assert json.loads(members["validation.json"]) == {"status": "not_run"}
    assert "preview" not in json.loads(members["dataset-manifest.json"])["coverage"]
    assert b"Dataset omitted" in members["report.md"]
    path = tmp_path / "private.zip"
    path.write_bytes(raw)
    args = ["verify", str(path)]
    assert main(args) == 0
    assert main([*args, "--replay"]) != 0
    assert "Dataset omitted" in capsys.readouterr().err
    assert main([*args, "--replay", "--csv", str(EXAMPLE)]) == 0
    other = tmp_path / "other.csv"
    other.write_bytes(EXAMPLE.read_bytes() + b"\n")
    assert main([*args, "--replay", "--csv", str(other)]) != 0
    declaration = DatasetImport.model_validate(run["plan"]["dataset"])
    assert not can_include(declaration, "1" * 64)
    assert not can_include(
        declaration.model_copy(update={"license": "restricted"}), run["plan"]["csv_sha256"]
    )


def test_verifier_rejects_altered_members_before_replay(
    client: TestClient, example_run: tuple[str, dict[str, str]], tmp_path: Path
) -> None:
    url, run = _run(client, example_run)
    raw = client.post(url, json={"results_sha256": run["manifest"]["results_sha256"]}).content
    path = tmp_path / "changed.zip"
    with ZipFile(io.BytesIO(raw)) as source, ZipFile(path, "w") as changed:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == ROOT + "strategy.py":
                data += b"\n# altered after review\n"
            changed.writestr(entry, data)
    assert main(["verify", str(path)]) != 0
    extra = io.BytesIO(raw)
    with ZipFile(extra, "a") as archive:
        archive.writestr(ROOT + "extra.txt", b"not a package member")
    with pytest.raises(ValueError, match="Invalid package member"):
        unpack(extra.getvalue())


def test_export_refuses_sensitive_text_and_changed_scenario(
    client: TestClient, example_run: tuple[str, dict[str, str]], workspace: Workspace
) -> None:
    url, run = _run(client, example_run, "client_secret = " + "x" * 20)
    request = {"results_sha256": run["manifest"]["results_sha256"]}
    result = client.post(url, json=request)
    assert result.json()["error"]["code"] == "sensitive_material"
    assert "x" * 20 not in result.text
    stress = run["manifest"]["validation"]["portfolios"]["stress"]
    workspace.artifacts.path(stress).write_bytes(b"damaged in fixture")
    assert client.post(url, json=request).json()["error"]["code"] == "scenario_changed"


def test_download_blocks_a_launch_value_even_without_a_label(
    client: TestClient, example_run: tuple[str, dict[str, str]], policy: AccessPolicy
) -> None:
    url, run = _run(client, example_run, f"Notes for {policy.token}")
    result = client.post(url, json={"results_sha256": run["manifest"]["results_sha256"]})
    assert result.status_code == 422
    assert result.json()["error"]["code"] == "sensitive_material"
    assert policy.token not in result.text


def test_sharing_refuses_private_paths_and_serialized_credentials(tmp_path: Path) -> None:
    for text in (
        r"C:\Users\example\project",
        "Researcher at /home/example/work",
        "file:///mnt/private/data",
        '{"refresh_token":"not-a-real-credential"}',
    ):
        with pytest.raises(InvalidRequestError, match="credentials"):
            require_shareable(json.dumps({"notes": text}))
    with pytest.raises(InvalidRequestError, match="workspace"):
        check_download(json.dumps(str(tmp_path)).encode(), tmp_path, "test-launch-token")
