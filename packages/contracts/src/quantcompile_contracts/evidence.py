"""Checks that evidence locators point at real pages and quote text that is on them."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from quantcompile_contracts.specification import Issue


@dataclass(frozen=True, slots=True)
class PageText:
    number: int
    label: str | None
    text: str


def normalize(text: str) -> str:
    """Collapse whitespace so line breaks and column layout do not hide a quotation."""
    return " ".join(text.split())


def check_evidence(
    locations: Iterable[tuple[str, Mapping[str, Any]]],
    pages: Mapping[int, PageText],
    *,
    page_count: int | None = None,
) -> list[Issue]:
    """Verify each ``(json_pointer, evidence)`` pair against the paper's extracted pages."""
    issues: list[Issue] = []
    count = page_count if page_count is not None else len(pages)
    normalized = {number: normalize(page.text) for number, page in pages.items()}
    for path, item in locations:
        page = pages.get(item["page"])
        if page is None:
            issues.append(
                Issue(
                    "evidence_page_out_of_range",
                    f"{path}/page",
                    f"page {item['page']} is not one of the paper's {count} pages",
                )
            )
            continue
        label = item.get("page_label")
        if label is not None and label != page.label:
            expected = page.label if page.label is not None else "no printed label"
            issues.append(
                Issue(
                    "evidence_label_mismatch",
                    f"{path}/page_label",
                    f"PDF page {page.number} has {expected!r}, not {label!r}",
                )
            )
        excerpt = item.get("excerpt")
        if excerpt and normalize(excerpt) not in normalized[page.number]:
            issues.append(
                Issue(
                    "excerpt_not_found",
                    f"{path}/excerpt",
                    f"the excerpt does not appear on PDF page {page.number}",
                )
            )
    return issues
