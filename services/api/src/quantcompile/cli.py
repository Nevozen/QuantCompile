"""Local server, API contract generation and offline research package verification."""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
import sys
import tempfile
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from quantcompile import __version__
from quantcompile.api.app import create_app, openapi_document
from quantcompile.api.security import AccessPolicy, new_launch_token
from quantcompile.application.bootstrap import open_application
from quantcompile.config import DEFAULT_PORT, Settings, default_data_dir
from quantcompile.datasets.models import MAX_BYTES
from quantcompile.papers.runner import python_module_command, run_worker
from quantcompile.research.archive import MAX_PACKAGE, digest

_SOURCE_UI_DIR = Path(__file__).resolve().parents[4] / "apps" / "web" / "dist"


def _loopback(value: str) -> str:
    try:
        if ipaddress.ip_address(value).is_loopback:
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("the API binds to a loopback address only, e.g. 127.0.0.1")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quantcompile", description="QuantCompile")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the local application")
    serve.add_argument("--data-dir", type=Path, help="user data directory")
    serve.add_argument("--host", type=_loopback, default="127.0.0.1")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--ui-dir", type=Path, help="built web UI (default: apps/web/dist)")
    serve.add_argument(
        "--dev-ui-origin",
        action="append",
        default=[],
        metavar="URL",
        help="also accept requests from this development UI origin, e.g. http://localhost:5173",
    )
    serve.add_argument("--no-browser", action="store_true", help="do not open a browser")

    openapi = commands.add_parser("openapi", help="print the OpenAPI document")
    openapi.add_argument("--output", type=Path, help="write to a file instead of stdout")

    verify = commands.add_parser("verify", help="check a local research ZIP without extracting it")
    verify.add_argument("archive", type=Path)
    verify.add_argument("--sha256", help="check a separately obtained ZIP digest")
    verify.add_argument("--replay", action="store_true", help="recompute with the installed SMA")
    verify.add_argument(
        "--csv", type=Path, help="original CSV when bars were omitted (replay only)"
    )
    return parser


def _bounded(path: Path, limit: int) -> bytes:
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError
    return data


def _verify(args: argparse.Namespace) -> int:
    if args.csv and not args.replay:
        print("Use --csv only with --replay.", file=sys.stderr)
        return 2
    try:
        raw = _bounded(args.archive, MAX_PACKAGE)
        fingerprint = digest(raw)
        if args.sha256 is not None and args.sha256.lower() != fingerprint:
            print("ZIP SHA-256 mismatch.", file=sys.stderr)
            return 2
        with tempfile.TemporaryDirectory() as name:
            work = Path(name)
            (work / "research.zip").write_bytes(raw)
            if args.csv:
                (work / "original.csv").write_bytes(_bounded(args.csv, MAX_BYTES))
            command = python_module_command("quantcompile.research.verify")
            if args.replay:
                command.append("--replay")
            outcome = run_worker(command, cwd=work, cancel_event=threading.Event(), timeout=180)
    except (OSError, ValueError):
        print("Check local input files, size limits and temporary storage.", file=sys.stderr)
        return 2
    if outcome.returncode != 0 or outcome.timed_out:
        message = {
            3: "Dataset omitted. Supply the original file with --replay --csv PATH.",
            4: "Custom strategy not executed. Use the reviewed, isolated application workflow.",
            5: "Replay did not reproduce the recorded results. Check the environment.",
        }.get(outcome.returncode or 2, "Invalid or incompatible package, dataset or runtime.")
        print(message, file=sys.stderr)
        return 1
    print(f"Package checksums and run bindings verified. ZIP SHA-256: {fingerprint}")
    print("Portfolio replay matched." if args.replay else "Replay not requested.")
    print("Checksums do not authenticate the author or verify paper claims.")
    return 0


def _serve(args: argparse.Namespace) -> int:
    settings = Settings(
        data_dir=args.data_dir or default_data_dir(), host=args.host, port=args.port
    )
    ui_dir: Path = args.ui_dir or _SOURCE_UI_DIR
    token = new_launch_token()
    policy = AccessPolicy.for_local(
        token=token, host=settings.host, port=settings.port, extra_origins=args.dev_ui_origin
    )
    workspace = open_application(settings)
    try:
        app = create_app(workspace, policy, ui_dir=ui_dir)
        origin = (args.dev_ui_origin or [f"http://{settings.host}:{settings.port}"])[0]
        url = f"{origin.rstrip('/')}/#token={token}"
        if not (ui_dir / "index.html").is_file() and not args.dev_ui_origin:
            print(f"No built web UI at {ui_dir}; only the API is available.", file=sys.stderr)
        print(f"QuantCompile {__version__}: data in {settings.data_dir}", file=sys.stderr)
        print(f"Open {url}", file=sys.stderr)
        if not args.no_browser:
            webbrowser.open(url)
        uvicorn.run(
            app,
            host=settings.host,
            port=settings.port,
            server_header=False,
            proxy_headers=False,
            log_level="info",
        )
    finally:
        workspace.close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "verify":
        return _verify(args)
    if args.command == "openapi":
        text = json.dumps(openapi_document(), indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.write_text(text, encoding="utf-8", newline="\n")
        else:
            sys.stdout.write(text)
        return 0
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    return _serve(args)


if __name__ == "__main__":
    raise SystemExit(main())
