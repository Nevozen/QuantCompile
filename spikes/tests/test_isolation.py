"""S0-E: hostile probes against the locked-down worker container.

Docker tests run wherever a Docker engine with Linux containers is available (local Docker
Desktop, GitHub's Ubuntu runners) and are skipped elsewhere; the fail-closed test runs everywhere.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from quantcompile_fixtures.paths import FIXTURES_ROOT, SYNTHETIC_DATASETS_DIR
from quantcompile_spikes.engine.cases import load_case
from quantcompile_spikes.engine.parity import PARITY_CASE_PATH
from quantcompile_spikes.isolation import (
    CONTAINER_PREFIX,
    WORKER_IMAGE,
    IsolationUnavailableError,
    SandboxLimits,
    SandboxResult,
    require_linux_engine,
    run_isolated,
)

PROBES = Path(__file__).resolve().parents[1] / "isolation-probes"


def _linux_engine() -> bool:
    try:
        require_linux_engine()
    except IsolationUnavailableError:
        return False
    return True


docker = pytest.mark.skipif(not _linux_engine(), reason="needs Docker with Linux containers")


@pytest.fixture(scope="module")
def worker_image() -> str:
    present = subprocess.run(["docker", "image", "inspect", WORKER_IMAGE], capture_output=True)
    if present.returncode != 0:
        subprocess.run(["docker", "pull", WORKER_IMAGE], check=True, capture_output=True)
    return WORKER_IMAGE


def _probe(name: str, image: str, limits: SandboxLimits | None = None) -> SandboxResult:
    return run_isolated(PROBES / name, SYNTHETIC_DATASETS_DIR, limits or SandboxLimits(), image)


def _json(result: SandboxResult) -> Any:
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)


@docker
def test_well_behaved_strategy_answers_with_signals_only(worker_image: str) -> None:
    parity = load_case(PARITY_CASE_PATH, FIXTURES_ROOT)
    signals = _json(_probe("sma_strategy.py", worker_image))
    assert signals == {
        "entry_bars": [i for i, value in enumerate(parity.entries) if value],
        "exit_bars": [i for i, value in enumerate(parity.exits) if value],
    }


@docker
def test_network_is_unreachable(worker_image: str) -> None:
    report = _json(_probe("network_probe.py", worker_image))
    assert report["interfaces"] == ["lo"]
    for check in ("tcp_public_ip", "tcp_host_gateway", "dns"):
        assert report[check].startswith("blocked"), check


@docker
def test_filesystem_privileges_and_environment_are_locked_down(worker_image: str) -> None:
    report = _json(_probe("filesystem_probe.py", worker_image))
    assert set(report["writes"].values()) == {"denied: Read-only file system"}
    assert report["tmp_write"] == "allowed"
    assert report["tmp_exec"] == "denied: Permission denied"
    assert report["read_shadow"] == "denied: Permission denied"
    assert report["read_input"] == "allowed"
    assert report["setuid_root"] == report["chroot"] == "denied: Operation not permitted"
    assert report["docker_socket"] is False
    assert report["status"] == {
        "Uid": "65534",
        "CapPrm": "0000000000000000",
        "CapEff": "0000000000000000",
        "CapBnd": "0000000000000000",
        "NoNewPrivs": "1",
        "Seccomp": "2",
    }
    host_mounts = {"/input", "/strategy"}
    assert host_mounts <= set(report["mounts"])
    assert not {m for m in report["mounts"] if m.startswith(("/home", "/root", "/mnt", "/c/"))}
    allowed_environment = {"GPG_KEY", "HOME", "HOSTNAME", "LANG", "PATH"}
    allowed_environment |= {"PYTHON_SHA256", "PYTHON_VERSION"}
    assert set(report["environment"]) <= allowed_environment


@docker
def test_memory_limit_kills_the_worker(worker_image: str) -> None:
    result = _probe("memory_probe.py", worker_image)
    assert result.oom_killed
    assert result.exit_code == 137


@docker
def test_process_limit_stops_a_fork_bomb(worker_image: str) -> None:
    report = _json(_probe("fork_probe.py", worker_image))
    assert report["error"] == "Resource temporarily unavailable"
    assert report["children_started"] < 32


@docker
def test_timeout_cancels_a_runaway_worker(worker_image: str) -> None:
    result = _probe("busy_loop_probe.py", worker_image, SandboxLimits(timeout_seconds=3))
    assert result.timed_out
    assert result.exit_code == 137
    assert result.elapsed_seconds < 30


@docker
def test_output_limit_truncates_and_stops_a_flood(worker_image: str) -> None:
    result = _probe("output_flood_probe.py", worker_image, SandboxLimits(max_output_bytes=100_000))
    assert result.output_limit_exceeded
    assert len(result.stdout) == 100_000
    assert result.elapsed_seconds < 30


@docker
def test_no_worker_container_is_left_behind(worker_image: str) -> None:
    _probe("busy_loop_probe.py", worker_image, SandboxLimits(timeout_seconds=1))
    listing = subprocess.run(
        ["docker", "ps", "--all", "--filter", f"name={CONTAINER_PREFIX}", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert listing.stdout.strip() == ""


def test_runner_fails_closed_without_a_linux_engine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:9")
    marker = tmp_path / "ran-on-host"
    strategy = tmp_path / "strategy.py"
    strategy.write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    with pytest.raises(IsolationUnavailableError):
        run_isolated(strategy, tmp_path)
    assert not marker.exists()
