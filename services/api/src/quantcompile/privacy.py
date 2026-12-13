"""Refuse recognizable credentials and private paths before sharing research."""

import json
import re
from pathlib import Path

from quantcompile.errors import InvalidRequestError

_PRIVATE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"file://|(?<!\w)[A-Z]:[\\/]|(?<!\w)/(?:Users|home)/[^/\s]+/|"
    r"\b(?:sk-(?:proj-|ant-)?|gh[pousr]_|github_pat_)[\w-]{16,}|"
    r"\b(?:bearer|basic)\s+[a-z0-9._~+/=-]{12,}|"
    r"\b(?:api[_-]?key|(?:access|refresh|launch)[_-]?token|client[_-]?secret|password|authorization)"
    r"""['"]?\s*[:=]\s*['"]?[^'"\s,}]{6,}|#token=[\w-]{16,}""",
    re.IGNORECASE,
)


def require_shareable(text: str) -> None:
    if _PRIVATE.search(text.replace(r"\"", '"')):
        raise InvalidRequestError(
            "sensitive_material", "Remove credentials and private paths before continuing."
        )


def check_download(archive: bytes, directory: Path, launch_token: str) -> None:
    # v1 stores members uncompressed. Check actual local values even in unlabeled notes.
    paths = {str(directory), directory.as_posix()}
    paths.update(json.dumps(path, ensure_ascii=False)[1:-1] for path in tuple(paths))
    if launch_token.encode() in archive or any(path.encode() in archive for path in paths):
        raise InvalidRequestError(
            "sensitive_material", "Remove private workspace information before sharing."
        )
