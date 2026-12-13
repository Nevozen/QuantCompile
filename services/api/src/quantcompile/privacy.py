"""Refuse obvious credential material before sharing or retaining generated content."""

import re

from quantcompile.errors import InvalidRequestError

_PRIVATE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:sk-(?:proj-|ant-)?|gh[pousr]_|github_pat_)[\w-]{16,}|"
    r"\b(?:bearer|basic)\s+[a-z0-9._~+/=-]{12,}|"
    r"\b(?:api[_-]?key|access[_-]?token|client[_-]?secret|password|authorization)"
    r"""['"]?\s*[:=]\s*['"]?[^'"\s,}]{6,}|#token=[\w-]{16,}""",
    re.IGNORECASE,
)


def require_shareable(text: str) -> None:
    if _PRIVATE.search(text):
        raise InvalidRequestError(
            "sensitive_material", "Remove credential-like material before continuing."
        )
