"""Policy for external tools. All resource IDs come from the user's grant, never the model."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from quantcompile.agents import proposals
from quantcompile.agents.access import Connections, Grant, Pairing, Scope
from quantcompile.application import agents, datasets, papers, runs, strategies
from quantcompile.application.projects import get_project
from quantcompile.errors import AppError, InvalidRequestError
from quantcompile.persistence.models import Approval, Job
from quantcompile.persistence.types import utc_now
from quantcompile.privacy import require_shareable
from quantcompile.workspace import Workspace
from quantcompile_contracts import analysis, specification
from quantcompile_contracts.specification import canonical_json

Tool = Literal[
    "get_project_context",
    "read_paper_pages",
    "get_strategy_spec",
    "get_dataset_metadata",
    "get_backtest_results",
    "propose_analysis",
    "propose_strategy_spec",
    "submit_strategy_spec",
    "propose_strategy_code",
]


class Call(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Tool
    text: str | None = Field(default=None, max_length=proposals.LIMIT)
    first_page: int | None = None
    last_page: int | None = None


def _check_scope(session: Session, project: str, scope: Scope) -> None:
    get_project(session, project)
    if scope.paper_id:
        paper = proposals.project_paper(session, project, scope.paper_id)
        if not (
            scope.first_page <= scope.last_page <= (paper.page_count or 0)
            and scope.last_page - scope.first_page < 50
        ):
            raise InvalidRequestError("invalid_range", "Choose up to 50 existing PDF pages.")
    if scope.revision_id:
        strategies.approved_spec(session, project, scope.revision_id)
    if scope.dataset_id:
        datasets.get_version(session, project, scope.dataset_id)
    if scope.run_id and runs.get_run(session, project, scope.run_id).state != "succeeded":
        raise InvalidRequestError("run_unavailable", "Choose a completed backtest.")
    if not any((scope.paper_id, scope.revision_id, scope.dataset_id, scope.run_id)):
        raise InvalidRequestError("empty_scope", "Choose at least one resource to share.")


def pair(workspace: Workspace, connections: Connections, project: str, pairing: Pairing) -> Grant:
    with connections.issue(project, pairing) as grant, workspace.sessions.begin() as session:
        _check_scope(session, project, pairing.scope)
        session.add(
            Approval(
                project_id=project,
                artifact_id=grant.id,
                artifact_type="mcp_connection",
                content_sha256=hashlib.sha256(
                    canonical_json(grant.model_dump(mode="json"))
                ).hexdigest(),
                actor=pairing.approved_by,
                decision="approved",
            )
        )
        agents.audit(
            session,
            project,
            grant.id,
            "external_mcp",
            "connected",
            f"Authorized for 15 minutes: {pairing.scope.model_dump_json(exclude_none=True)}",
        )
    return grant


def _denied() -> InvalidRequestError:
    return InvalidRequestError("scope_denied", "The current grant does not include this action.")


def _context(session: Session, grant: Grant) -> dict[str, Any]:
    scope = grant.scope
    result: dict[str, Any] = {
        "project_id": grant.project_id,
        "scope": scope.model_dump(exclude_none=True),
        "expires_at": grant.expires_at.isoformat(),
    }
    if scope.paper_id:
        paper = proposals.project_paper(session, grant.project_id, scope.paper_id)
        result["paper"] = {"id": paper.id, "title": paper.title, "pdf_sha256": paper.sha256}
    return result


def _propose(session: Session, grant: Grant, call: Call) -> dict[str, Any]:
    scope = grant.scope
    validate_only = call.tool == "propose_strategy_spec"
    if not call.text or (not validate_only and not scope.allow_proposals):
        raise _denied()
    output: Any = call.text
    target = scope.revision_id if call.tool == "propose_strategy_code" else scope.paper_id
    if not target:
        raise _denied()
    require_shareable(call.text)
    if call.tool == "propose_strategy_code":
        request = proposals.AgentRequest(task="code", target_id=target)
    else:
        try:
            output = specification.parse_specification(call.text)
        except (ValueError, RecursionError) as exc:
            raise InvalidRequestError(
                "invalid_json", "Provide strict JSON without duplicates."
            ) from exc
        if len(canonical_json(output)) > proposals.LIMIT:
            raise InvalidRequestError("proposal_too_large", "Limit drafts to 128 KiB.")
        require_shareable(canonical_json(output).decode())
        # Check the page range before looking up excerpts, including for rejected proposals.
        if call.tool == "propose_analysis":
            request = proposals.AgentRequest(task="analysis", target_id=target)
            locators = (
                []
                if analysis.validate(output)
                else [item for _, item in analysis.evidence_locations(output)]
            )
        else:
            request = proposals.AgentRequest(task="specification", target_id=target)
            locators = [] if specification.schema_issues(output) else output["evidence"]
        if any(not scope.first_page <= item["page"] <= scope.last_page for item in locators):
            raise _denied()
    project = grant.project_id
    bound = proposals.bind(session, project, request, "external_mcp")
    candidate = proposals.validate(session, project, bound, output)
    if validate_only:
        return {"status": "validated_only", "blockers": candidate.blockers}
    now = utc_now()
    # MCP validates synchronously. Record the completed proposal, not an executable job.
    job = Job(
        project_id=project,
        type=proposals.AGENT_JOB,
        input=bound.model_dump(),
        state="succeeded",
        result=candidate.model_dump(),
        milestone="validated",
        created_at=now,
        started_at=now,
        finished_at=now,
    )
    session.add(job)
    session.flush()
    agents.audit(
        session,
        project,
        job.id,
        "external_mcp",
        "artifact_proposed",
        f"Pending local review. Connection {grant.id}.",
    )
    return {"proposal_id": job.id, "status": "pending_review", "blockers": candidate.blockers}


def _execute(session: Session, workspace: Workspace, grant: Grant, call: Call) -> dict[str, Any]:
    scope, project = grant.scope, grant.project_id
    get_project(session, project)
    if call.tool == "get_project_context":
        return _context(session, grant)
    if call.tool == "read_paper_pages" and scope.paper_id:
        first, last = call.first_page or 0, call.last_page or 0
        if not scope.first_page <= first <= last <= scope.last_page or last - first >= 5:
            raise InvalidRequestError("invalid_page_range", "Choose up to five authorized pages.")
        proposals.project_paper(session, project, scope.paper_id)
        pages = [papers.get_page(session, scope.paper_id, n) for n in range(first, last + 1)]
        return {"pages": [{"page": p.number, "label": p.label, "text": p.text} for p in pages]}
    if call.tool == "get_strategy_spec" and scope.revision_id:
        rev = strategies.approved_spec(session, project, scope.revision_id)
        return {
            "content_sha256": rev.content_sha256,
            "specification": {k: v for k, v in rev.content.items() if k != "approval"},
        }
    if call.tool == "get_dataset_metadata" and scope.dataset_id:
        data = datasets.get_version(session, project, scope.dataset_id)
        report = datasets.read_report(workspace.artifacts, data)
        return {
            "sha256": data.parquet_sha256,
            "market": {k: data.declaration[k] for k in ("symbol", "venue", "timeframe")},
            "coverage": report.model_dump(mode="json", exclude={"gaps", "preview"}),
        }
    if call.tool == "get_backtest_results" and scope.run_id:
        job = runs.get_run(session, project, scope.run_id)
        raw = runs.results(workspace, job)
        result = json.loads(raw)
        return {
            "results_sha256": hashlib.sha256(raw).hexdigest(),
            "strategy": result["strategy"]["metrics"],
            "benchmark": result["benchmark"]["metrics"],
            "warning_codes": sorted({item["code"] for item in result["strategy"]["warnings"]}),
        }
    if call.tool.startswith("propose_") or call.tool == "submit_strategy_spec":
        return _propose(session, grant, call)
    raise _denied()


def dispatch(workspace: Workspace, grant: Grant, call: Call) -> dict[str, Any]:
    """Keep a refusal in the audit trail without persisting arguments or returned content."""
    failure: AppError | None = None
    with workspace.sessions.begin() as session:
        get_project(session, grant.project_id)
        agents.audit(
            session, grant.project_id, grant.id, "external_mcp", "tool_requested", call.tool
        )
        try:
            with session.begin_nested():
                result = _execute(session, workspace, grant, call)
                payload = canonical_json(result)
                if len(payload) > 256 * 1024:
                    raise InvalidRequestError(
                        "output_limit", "Choose a smaller scope or page range."
                    )
                require_shareable(payload.decode())
        except AppError as exc:
            failure = exc
        except (ValueError, RecursionError, OverflowError):
            failure = InvalidRequestError("invalid_payload", "Use valid, bounded JSON.")
        agents.audit(
            session,
            grant.project_id,
            grant.id,
            "external_mcp",
            "tool_refused" if failure else "tool_completed",
            f"{call.tool}: {failure.code}" if failure else call.tool,
        )
    if failure:
        raise failure
    return {"untrusted_content": True, **result}
