"""One bounded dataset conversion in a private scratch directory."""

from pathlib import Path

from quantcompile.datasets.models import DatasetImport
from quantcompile.datasets.normalize import normalize
from quantcompile.datasets.parquet import normalize_parquet
from quantcompile.errors import InvalidRequestError
from quantcompile.papers.limits import limit_current_process


def main() -> int:
    limit_current_process(2 * 1024**3)
    options = DatasetImport.model_validate_json(Path("options.json").read_bytes())
    try:
        if options.source_format == "parquet":
            report = normalize_parquet(Path("source"), options, Path("bars.parquet"))
        else:
            with Path("source").open(encoding="utf-8-sig", newline="") as stream:
                report = normalize(stream, options, Path("bars.parquet"))
    except InvalidRequestError as exc:
        Path("error.txt").write_text(f"{exc.code}\n{exc.message}", encoding="utf-8")
        return 2
    Path("report.json").write_text(report.model_dump_json(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
