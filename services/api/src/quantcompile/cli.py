"""Local server, API contract generation and offline research package verification."""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
import socket
import sys
import tempfile
import threading
import webbrowser
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn

from quantcompile import __version__
from quantcompile.api.app import create_app, openapi_document
from quantcompile.api.security import AccessPolicy, new_launch_token
from quantcompile.application.bootstrap import open_application
from quantcompile.config import DEFAULT_PORT, Settings, default_data_dir
from quantcompile.datasets.models import MAX_BYTES, MAX_PARQUET_BYTES
from quantcompile.errors import AppError
from quantcompile.papers.runner import python_module_command, run_worker
from quantcompile.research.archive import MAX_PACKAGE, digest

_SOURCE_UI_DIR = Path(__file__).resolve().parents[4] / "apps" / "web" / "dist"


def _loopback(value: str) -> str:
    try:
        address = ipaddress.ip_address(value)
        if address.is_loopback and "%" not in value:
            return str(address)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("the API binds to a loopback address only, e.g. 127.0.0.1")


def _development_origin(value: str) -> str:
    parts = urlsplit(value)
    if parts.hostname and parts.port and parts.scheme == "http":
        host = "localhost" if parts.hostname == "localhost" else _loopback(parts.hostname)
        authority = f"[{host}]" if ":" in host else host
        expected = f"http://{authority}:{parts.port}"
        if value in {expected, expected + "/"}:
            return expected
    raise argparse.ArgumentTypeError("use a local UI origin, e.g. http://localhost:5173")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quantcompile", description="QuantCompile")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the local application")
    serve.add_argument("--data-dir", type=Path, help="user data directory")
    serve.add_argument("--host", type=_loopback, default="127.0.0.1")
    serve.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help="local port (0: choose a free port)"
    )
    serve.add_argument("--ui-dir", type=Path, help="built web UI (default: apps/web/dist)")
    serve.add_argument(
        "--dev-ui-origin",
        action="append",
        type=_development_origin,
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
    data = verify.add_mutually_exclusive_group()
    data.add_argument("--csv", type=Path, help="original CSV when bars were omitted (replay only)")
    data.add_argument("--parquet", type=Path, help="original Parquet file (replay only)")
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
    if (args.csv or args.parquet) and not args.replay:
        print("Use --csv or --parquet only with --replay.", file=sys.stderr)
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
            if args.parquet:
                if not args.parquet.is_file():
                    raise ValueError
                with (
                    args.parquet.open("rb") as source,
                    (work / "original.parquet").open("xb") as out,
                ):
                    while chunk := source.read(1024**2):
                        if out.tell() + len(chunk) > MAX_PARQUET_BYTES:
                            raise ValueError
                        out.write(chunk)
            command = python_module_command("quantcompile.research.verify")
            if args.replay:
                command.append("--replay")
            outcome = run_worker(command, cwd=work, cancel_event=threading.Event(), timeout=180)
    except (OSError, ValueError):
        print("Check local input files, size limits and temporary storage.", file=sys.stderr)
        return 2
    if outcome.returncode != 0 or outcome.timed_out:
        message = {
            3: "Dataset omitted. Use --replay with --csv PATH or --parquet PATH.",
            4: "Custom strategy not executed. Use the reviewed, isolated application workflow.",
            5: "Replay did not reproduce the recorded results. Check the environment.",
        }.get(outcome.returncode or 2, "Invalid or incompatible package, dataset or runtime.")
        print(message, file=sys.stderr)
        return 1
    print(f"Package checksums and run bindings verified. ZIP SHA-256: {fingerprint}")
    print("Portfolio replay matched." if args.replay else "Replay not requested.")
    print("Checksums do not authenticate the author or verify paper claims.")
    return 0


def _serve(args: argparse.Namespace, listener: socket.socket) -> int:
    if not 0 <= args.port <= 65535:
        print("Use a port between 0 and 65535.", file=sys.stderr)
        return 2
    try:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((args.host, args.port))
        listener.listen()
    except OSError:
        print(
            "Cannot reserve the local port. Close the other listener or use --port 0.",
            file=sys.stderr,
        )
        return 1
    settings = Settings(
        data_dir=(args.data_dir or default_data_dir()).expanduser().resolve(),
        host=args.host,
        port=listener.getsockname()[1],
    )
    ui_dir: Path = args.ui_dir or _SOURCE_UI_DIR
    token = new_launch_token()
    policy = AccessPolicy.for_local(
        token=token, host=settings.host, port=settings.port, extra_origins=args.dev_ui_origin
    )
    try:
        workspace = open_application(settings)
    except AppError as error:
        print(error.message, file=sys.stderr)
        return 1
    except Exception:
        print(
            "Cannot open the workspace. Check permissions and the database version.",
            file=sys.stderr,
        )
        return 1
    with closing(workspace):
        app = create_app(workspace, policy, ui_dir=ui_dir)
        host = f"[{settings.host}]" if ":" in settings.host else settings.host
        origin = (args.dev_ui_origin or [f"http://{host}:{settings.port}"])[0]
        url = f"{origin}/#token={token}"
        if not (ui_dir / "index.html").is_file() and not args.dev_ui_origin:
            print(f"No built web UI at {ui_dir}; only the API is available.", file=sys.stderr)
        print(f"QuantCompile {__version__} at {origin}", file=sys.stderr)
        if args.no_browser or not webbrowser.open(url):
            print(f"Open {url}", file=sys.stderr, flush=True)
        config = uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            server_header=False,
            proxy_headers=False,
            access_log=False,
            log_level="info",
        )
        uvicorn.Server(config).run(sockets=[listener])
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
    family = socket.AF_INET6 if ":" in args.host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as listener:
        return _serve(args, listener)


if __name__ == "__main__":
    raise SystemExit(main())
