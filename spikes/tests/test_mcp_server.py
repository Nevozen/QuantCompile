from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from typing import Any

import anyio
import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from quantcompile_fixtures.paths import SPECIFICATIONS_DIR
from quantcompile_spikes.mcp_server import SAMPLE_PROJECT_ID

SERVER = StdioServerParameters(
    command=sys.executable,
    args=["-m", "quantcompile_spikes.mcp_server", "--project-id", SAMPLE_PROJECT_ID],
)
SPEC_TEXT = (SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json").read_text(encoding="utf-8")
Call = tuple[str, dict[str, Any]]


async def _session(calls: Sequence[Call]) -> tuple[set[str], list[Any]]:
    async with stdio_client(SERVER) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        results = [await session.call_tool(name, arguments) for name, arguments in calls]
        return {tool.name for tool in tools.tools}, results


def _call(*calls: Call) -> tuple[set[str], list[Any]]:
    return anyio.run(_session, calls)


def _refusal(result: Any) -> dict[str, Any]:
    assert result.is_error
    text: str = result.content[0].text
    return dict(json.loads(text.split(": ", 1)[1]))


def test_only_scoped_read_and_validation_tools_are_exposed() -> None:
    tools, _ = _call()
    assert tools == {
        "get_project_context",
        "read_paper_pages",
        "get_strategy_spec",
        "get_dataset_metadata",
        "propose_strategy_spec",
    }


def test_authorized_project_is_readable() -> None:
    _, (context, pages, spec, dataset) = _call(
        ("get_project_context", {"project_id": SAMPLE_PROJECT_ID}),
        ("read_paper_pages", {"project_id": SAMPLE_PROJECT_ID, "first_page": 2, "last_page": 2}),
        (
            "get_strategy_spec",
            {"project_id": SAMPLE_PROJECT_ID, "spec_id": "synthetic/sma-crossover-spec"},
        ),
        ("get_dataset_metadata", {"project_id": SAMPLE_PROJECT_ID}),
    )
    assert not any(result.is_error for result in (context, pages, spec, dataset))
    assert context.structured_content["papers"][0]["pages"] == 3
    page = pages.structured_content["pages"][0]
    assert (page["page"], page["label"]) == (2, "13")
    assert "SMA(n, t)" in page["text"]
    assert pages.structured_content["untrusted_content"] is True
    assert spec.structured_content["approval"]["status"] == "needs_review"
    assert dataset.structured_content["symbol"] == "SYN/USD"


@pytest.mark.parametrize(
    ("call", "code"),
    [
        pytest.param(
            ("get_project_context", {"project_id": "other"}), "project_not_authorized", id="scope"
        ),
        pytest.param(
            (
                "read_paper_pages",
                {"project_id": SAMPLE_PROJECT_ID, "first_page": 0, "last_page": 9},
            ),
            "invalid_page_range",
            id="pages",
        ),
        pytest.param(
            ("get_strategy_spec", {"project_id": SAMPLE_PROJECT_ID, "spec_id": "missing"}),
            "not_found",
            id="missing-spec",
        ),
        pytest.param(
            ("propose_strategy_spec", {"project_id": SAMPLE_PROJECT_ID, "specification_json": "{"}),
            "invalid_json",
            id="bad-json",
        ),
    ],
)
def test_refusals_carry_stable_codes(call: Call, code: str) -> None:
    _, (result,) = _call(call)
    assert _refusal(result)["code"] == code


def test_proposals_are_validated_but_never_stored_or_approved() -> None:
    spec = json.loads(SPEC_TEXT)
    spec["approval"] = {"status": "approved"}
    leveraged = json.loads(SPEC_TEXT)
    leveraged["execution"]["leverage"] = 3
    _, (draft, approved, invalid) = _call(
        (
            "propose_strategy_spec",
            {"project_id": SAMPLE_PROJECT_ID, "specification_json": SPEC_TEXT},
        ),
        (
            "propose_strategy_spec",
            {"project_id": SAMPLE_PROJECT_ID, "specification_json": json.dumps(spec)},
        ),
        (
            "propose_strategy_spec",
            {"project_id": SAMPLE_PROJECT_ID, "specification_json": json.dumps(leveraged)},
        ),
    )
    assert draft.structured_content["valid_draft"] is True
    assert draft.structured_content["stored"] is False
    assert {issue["code"] for issue in approved.structured_content["issues"]} >= {
        "approval_not_allowed"
    }
    assert invalid.structured_content["valid_draft"] is False
