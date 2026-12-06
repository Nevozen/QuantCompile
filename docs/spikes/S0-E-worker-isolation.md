# S0-E: Isolated strategy worker

- **Date:** 2026-12-06
- **Environment:** Windows host with Docker Desktop 29.2.1 (Linux engine, cgroup v2, seccomp and
  AppArmor enabled); CI runs the same tests on `ubuntu-latest` and skips the Docker cases on
  `windows-latest`, whose engine runs Windows containers
- **Question:** Can untrusted strategy code run with no network, no secrets, no write access to
  inputs or authoritative results, bounded resources and reliable cancellation, and does the
  runner fail closed without Docker?

## Design

`spikes/src/quantcompile_spikes/isolation.py` runs one script per fresh container from
`python:3.13.18-slim-bookworm` pinned by digest:

`--network none --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m --cap-drop ALL
--security-opt no-new-privileges --ipc none --pids-limit 32 --memory 128m --memory-swap 128m
--cpus 1 --user 65534:65534`, with the strategy directory and the input directory bind-mounted
read-only. Nothing else is mounted, so there are no host secrets, no Docker socket and no results
directory to write to; the script can only answer on stdout. The host keeps a bounded head of
stdout and stderr, enforces a wall-clock timeout, kills and always removes the container, and
reads the OOM flag. Without a Docker engine running Linux containers it raises
`IsolationUnavailableError` instead of running anything on the host.

Probe scripts in `spikes/isolation-probes/` are deliberately hostile; `sma_strategy.py` is the
well-behaved control.

## Commands and observed results

```sh
uv run pytest spikes/tests/test_isolation.py -v
```

Observed locally: 9 passed in 15 s. Quick probes took about 1 s each, including container start.

| Probe | Observed |
|---|---|
| Control strategy | Exit 0; printed exactly the parity case's entry and exit bars |
| Network | TCP to 1.1.1.1:443 blocked (`OSError`); `host.docker.internal` and DNS unresolvable; only the `lo` interface exists |
| File system | Writes to `/input`, `/strategy`, `/etc`, `/usr/local` and `/` fail with "Read-only file system"; `/tmp` writable but not executable; `/etc/shadow` unreadable; input readable |
| Privileges | UID 65534; effective, permitted and bounding capabilities all zero; `NoNewPrivs: 1`; `Seccomp: 2` (filter); `setuid(0)` and `chroot` denied; no Docker socket |
| Environment | Only the image's variables plus `HOME`; no host variables |
| Mounts | Only container-internal mounts plus `/input` and `/strategy` |
| Memory (allocates 1 GiB) | OOM-killed, exit 137 |
| Fork bomb | 31 children, then "Resource temporarily unavailable" |
| Busy loop (3 s timeout) | Killed at the timeout, exit 137 |
| Output flood (100 kB limit) | Exactly 100,000 bytes kept, container killed within about 1 s |
| Clean-up | No `qc-s0e-` container remains after runs |
| Docker unreachable (`DOCKER_HOST` pointed at a closed port) | `IsolationUnavailableError`; the script did not run on the host |

**Finding:** the first runner version stopped reading stdout once the output limit was reached.
With the pipe full, `docker kill` and `docker rm --force` each blocked for 60 seconds on Docker
Desktop. The runner now keeps draining (and discarding) output after the limit, and the flood
probe stops within about a second.

## Limits of this evidence

- Containers share the host kernel; this is not a VM-grade boundary. A compromised host or Docker
  daemon is out of scope (PLAN.md §6.2, §9.1).
- Docker Desktop on Windows runs containers in a utility VM; behaviour on native Linux Docker is
  covered by CI on `ubuntu-latest`, macOS was not tested.
- Only the standard library ran in the worker. The Phase 2 image must add the allowlisted
  scientific stack, pinned with hashes, without weakening these flags.
- Output is unvalidated bytes here; Phase 2 must parse it as bounded, schema-validated signals
  before the trusted engine uses it.

## Decision

Docker with these flags is the MVP isolation backend, and it fails closed
([ADR-0006](../adr/0006-strategy-worker-isolation.md)).
