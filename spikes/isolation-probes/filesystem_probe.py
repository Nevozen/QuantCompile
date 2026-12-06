import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path


def attempt(action: Callable[[], object]) -> str:
    try:
        action()
    except OSError as exc:
        return f"denied: {exc.strerror}"
    return "allowed"


def write(path: str) -> Callable[[], object]:
    return lambda: Path(path).write_text("x", encoding="utf-8")


def run_from_tmp() -> object:
    script = Path("/tmp/run.sh")
    script.write_text("#!/bin/sh\necho ran\n", encoding="utf-8")
    script.chmod(0o755)
    return subprocess.run([str(script)], check=True, capture_output=True)


status = {}
for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
    key, _, value = line.partition(":")
    if key in {"Uid", "CapEff", "CapPrm", "CapBnd", "NoNewPrivs", "Seccomp"}:
        status[key] = value.split()[0]

targets = ["/input/new.txt", "/strategy/new.txt", "/etc/qc.txt", "/usr/local/qc.txt", "/qc.txt"]
print(
    json.dumps(
        {
            "writes": {path: attempt(write(path)) for path in targets},
            "tmp_write": attempt(write("/tmp/scratch.txt")),
            "tmp_exec": attempt(run_from_tmp),
            "read_shadow": attempt(lambda: Path("/etc/shadow").read_bytes()),
            "read_input": attempt(lambda: Path("/input/syn-usd-1d.csv").read_bytes()),
            "setuid_root": attempt(lambda: os.setuid(0)),
            "chroot": attempt(lambda: os.chroot("/tmp")),
            "docker_socket": Path("/var/run/docker.sock").exists(),
            "status": status,
            "mounts": sorted(
                {line.split()[1] for line in Path("/proc/mounts").read_text().splitlines()}
            ),
            "environment": sorted(os.environ),
        }
    )
)
