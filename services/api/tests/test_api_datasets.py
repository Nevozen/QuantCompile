from __future__ import annotations

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from quantcompile.application import datasets, projects
from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings
from quantcompile.datasets.models import MAX_BYTES, DatasetImport
from quantcompile.workspace import Workspace
from quantcompile_fixtures.paths import SYNTHETIC_DATASETS_DIR

CSV = SYNTHETIC_DATASETS_DIR / "syn-usd-1d.csv"
DECLARATION = {
    "symbol": "SYN/USD",
    "venue": "synthetic",
    "source": "QuantCompile fixture",
    "license": "MIT",
    "timeframe": "1d",
    "timezone": "UTC",
    "timestamp_convention": "bar_open",
    "columns": {k: k for k in ("timestamp", "open", "high", "low", "close", "volume")},
}


def _url(client: TestClient, name: str = "Study") -> str:
    project = client.post("/api/v1/projects", json={"name": name}).json()
    return f"/api/v1/projects/{project['id']}/datasets"


def test_plain_utc_csv_runs_in_the_limited_import_worker(client: TestClient) -> None:
    # Exercise the large CSV path under the real worker limits, not in the pytest process.
    start = datetime(2024, 1, 1, tzinfo=UTC)
    rows = [
        f"{start + timedelta(minutes=i):%Y-%m-%dT%H:%M:%SZ},1.000000000000000001,2,1,1,0"
        for i in range(2_000)
    ]
    data = "timestamp,open,high,low,close,volume\r\n" + "\r\n".join(rows)
    result = client.post(
        _url(client),
        files={"file": ("minutes.csv", data.encode("ascii"))},
        data={"declaration": json.dumps({**DECLARATION, "timeframe": "1m"})},
    )
    assert result.status_code == 201, result.text
    report = result.json()["report"]
    assert report["rows"] == 2_000
    assert report["last_timestamp"] == "2024-01-02T09:19:00Z"
    assert report["preview"][0]["open"] == "1.000000000000000001"


def test_versions_are_project_scoped_and_preserve_provenance(
    client: TestClient, workspace: Workspace
) -> None:
    url = _url(client)
    files = {"file": (CSV.name, CSV.read_bytes(), "text/csv")}
    created = client.post(url, files=files, data={"declaration": json.dumps(DECLARATION)})
    assert created.status_code == 201, created.text
    detail = created.json()
    version = detail["version"]
    assert detail["report"]["rows"] == 731
    assert detail["report"]["preview"][0]["open"] == "99.94"
    assert version["declaration"] == DECLARATION
    assert workspace.artifacts.read_bytes(version["csv_sha256"]) == CSV.read_bytes()
    assert workspace.artifacts.read_bytes(version["parquet_sha256"]).startswith(b"PAR1")
    assert all(workspace.artifacts.verify(digest) for digest in workspace.artifacts.digests())
    revised = {**DECLARATION, "source": "Another source"}
    second = client.post(url, files=files, data={"declaration": json.dumps(revised)})
    latest = second.json()["version"]
    assert latest["parquet_sha256"] == version["parquet_sha256"]
    assert latest["id"] != version["id"]
    assert client.get(url).json()["items"] == [latest, version]
    assert client.get(f"{url}/{version['id']}").json() == detail
    other = _url(client, "Other")
    assert client.get(other).json()["items"] == []
    assert client.get(f"{other}/{version['id']}").status_code == 404
    assert not list(workspace.settings.scratch_dir.iterdir())


def test_reconciliation_keeps_only_referenced_datasets(settings: Settings) -> None:
    with closing(open_application(settings)) as first:
        with first.sessions.begin() as session:
            project_id = projects.create_project(session, name="Study").id
        with CSV.open("rb") as stream:
            version, report = datasets.import_dataset(
                first, project_id, stream, DatasetImport.model_validate(DECLARATION)
            )
    with closing(open_application(settings)) as reopened:
        assert set(reopened.artifacts.digests()) == {
            version.csv_sha256,
            version.parquet_sha256,
            version.report_sha256,
        }
        with reopened.sessions.begin() as session:
            loaded = datasets.get_version(session, project_id, version.id)
            assert datasets.read_report(reopened.artifacts, loaded) == report
            projects.delete_project(session, project_id, confirm_name="Study")
    with closing(open_application(settings)) as last:
        assert not list(last.artifacts.digests())


def test_reimport_verifies_artifacts_and_only_reuses_the_same_mapping(
    client: TestClient, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = _url(client)
    files = {"file": (CSV.name, CSV.read_bytes())}
    first = client.post(url, files=files, data={"declaration": json.dumps(DECLARATION)}).json()
    shifted = {**DECLARATION, "timestamp_convention": "bar_close"}
    other = client.post(url, files=files, data={"declaration": json.dumps(shifted)}).json()
    assert other["report"]["first_timestamp"] != first["report"]["first_timestamp"]

    def unexpected_conversion(*args: object) -> None:
        pytest.fail("A provenance-only edit should not parse the same source again")

    monkeypatch.setattr(datasets, "_convert", unexpected_conversion)
    update = {"declaration": json.dumps({**DECLARATION, "license": "private"})}
    revised = client.post(url, files=files, data=update).json()
    assert revised["report"] == first["report"]
    assert revised["version"]["declaration"]["license"] == "private"
    assert revised["version"]["id"] != first["version"]["id"]
    with workspace.artifacts.path(first["version"]["parquet_sha256"]).open("ab") as stored:
        stored.write(b"damaged")
    retry = client.post(url, files=files, data=update)
    assert retry.status_code == 409
    assert retry.json()["error"]["code"] == "dataset_changed"
    assert len(client.get(url).json()["items"]) == 3


def test_enforce_file_limit_and_required_metadata(client: TestClient) -> None:
    url = _url(client)
    rejected = client.post(
        url,
        files={"file": ("large.csv", b"x" * (MAX_BYTES + 1))},
        data={"declaration": json.dumps(DECLARATION)},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "too_large"
    rejected = client.post(
        url,
        files={"file": (CSV.name, CSV.read_bytes())},
        data={"declaration": json.dumps({**DECLARATION, "license": " "})},
    )
    assert rejected.status_code == 422
    assert client.get(url).json()["items"] == []


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"timestamp,open,high,low,close,close\n", "invalid_header"),
        (b"timestamp,open,high,low,close,qty\n", "invalid_mapping"),
        (b"\xff\xff", "invalid_csv"),
        (b"timestamp,open,high,low,close,volume\n2024-01-01,1,2,1,2,-1", "negative_volume"),
    ],
)
def test_rejected_upload_leaves_no_partial_version(
    client: TestClient, workspace: Workspace, data: bytes, code: str
) -> None:
    url = _url(client)
    result = client.post(
        url, files={"file": ("bars.csv", data)}, data={"declaration": json.dumps(DECLARATION)}
    )
    assert result.status_code == 422, result.text
    assert result.json()["error"]["code"] == code
    assert client.get(url).json()["items"] == []
    assert not list(workspace.artifacts.digests())
    assert not list(workspace.settings.scratch_dir.iterdir())
