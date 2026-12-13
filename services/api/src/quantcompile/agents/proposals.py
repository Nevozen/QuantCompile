"""Validate untrusted candidates separately from the human-owned revision history."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quantcompile.agents.bridge import Task
from quantcompile.application import analyses, papers, runs, specifications, strategies
from quantcompile.errors import ConflictError, InvalidRequestError, NotFoundError
from quantcompile.persistence.models import Analysis, Approval, Job, Paper, StrategyVersion
from quantcompile_contracts.specification import canonical_json

AGENT_JOB = "agent"
LIMIT = 128 * 1024
Provider = Literal["fixture", "external_mcp"]
NOTES = {
    "isolation": "Check the Linux container engine and the pinned image in Settings. "
    "Custom code cannot run on the host.",
    "window": "Choose existing UTC bar opens and allow at least two bars after warm-up.",
    "review": "Review the recorded job error and the signal contract before staging new code.",
    "warnings": "Inspect the execution log for unfilled signals and remaining exposure.",
    "no_warnings": "No execution warnings were recorded. This does not rule out leakage.",
    "benchmark": "Compare marked total return with buy and hold over the same window. "
    "Closed-trade statistics exclude open positions. These are not paper claims.",
}


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    task: Task
    target_id: str = Field(min_length=1, max_length=36)


class AgentInput(AgentRequest):
    provider: Provider
    target_sha256: str | None
    base_version: int


class Candidate(BaseModel):
    text: str
    blockers: list[str]


def project_paper(session: Session, project: str, paper_id: str) -> Paper:
    paper = papers.get_paper(session, paper_id)
    if paper.project_id != project:
        raise NotFoundError("paper_not_found", "No such paper in this project.")
    if not paper.page_count:
        raise ConflictError("paper_not_extracted", "Choose a paper with extracted text.")
    return paper


def bind(session: Session, project: str, request: AgentRequest, provider: Provider) -> AgentInput:
    task, target = request.task, request.target_id
    version = 0
    digest: str | None
    if task in {"analysis", "specification"}:
        digest = project_paper(session, project, target).sha256
        if task == "analysis":
            version = (
                session.scalar(
                    select(func.max(Analysis.revision)).where(Analysis.paper_id == target)
                )
                or 0
            )
    elif task == "code":
        revision = strategies.approved_spec(session, project, target)
        digest = revision.content_sha256
        version = (
            session.scalar(
                select(func.max(StrategyVersion.version)).where(
                    StrategyVersion.specification_revision_id == target
                )
            )
            or 0
        )
    else:
        run = runs.get_run(session, project, target)
        if run.state not in {"succeeded", "failed"} or (
            task == "explanation" and run.state != "succeeded"
        ):
            raise ConflictError("attempt_unavailable", "Choose a completed attempt.")
        digest = run.result["results_sha256"] if run.result else None
    return AgentInput(
        task=task, target_id=target, provider=provider, target_sha256=digest, base_version=version
    )


def validate(session: Session, project: str, bound: AgentInput, output: Any) -> Candidate:
    if bound != bind(session, project, bound, bound.provider):
        raise ConflictError("stale_target", "The target changed. Request a new proposal.")
    invalid = InvalidRequestError("invalid_proposal", "Invalid candidate for this task.")
    if len(canonical_json(output)) > LIMIT:
        raise InvalidRequestError("proposal_too_large", "The draft exceeds 128 KiB.")
    if bound.task in {"diagnosis", "explanation"}:
        if not isinstance(output, str) or output not in NOTES:
            raise invalid
        return Candidate(text=NOTES[output], blockers=[])
    if bound.task == "code":
        if not isinstance(output, str):
            raise invalid
        revision = strategies.approved_spec(session, project, bound.target_id)
        return Candidate(text=strategies.validate_source(output, revision), blockers=[])
    if not isinstance(output, dict):
        raise invalid
    paper = project_paper(session, project, bound.target_id)
    blockers: list[str] = []
    if bound.task == "analysis":
        issues = analyses.check_analysis(session, paper, output)
        if not issues and any(
            value["status"] == "user_assumption" for value in output["findings"].values()
        ):
            raise InvalidRequestError("user_only", "Only a researcher may set user assumptions.")
    else:
        assessment = specifications.assess(session, output, paper)
        issues = assessment.issues
        if not issues and (
            output["approval"] not in ({"status": "draft"}, {"status": "needs_review"})
            or any(item["status"] != "pending_review" for item in output["assumptions"])
        ):
            raise InvalidRequestError("user_only", "Proposals cannot contain review decisions.")
        blockers = [item.code for item in assessment.blockers]
    if issues:
        raise InvalidRequestError(
            "invalid_evidence_or_schema",
            "Correct the document and page citations before proposing it again.",
            {"issues": [{"path": i.path, "code": i.code} for i in issues[:12]]},
        )
    text = json.dumps(output, indent=2, ensure_ascii=False)
    if len(text.encode()) > LIMIT:
        raise InvalidRequestError("proposal_too_large", "The formatted draft exceeds 128 KiB.")
    return Candidate(text=text, blockers=blockers)


def get(session: Session, project: str, job_id: str) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.type != AGENT_JOB or job.project_id != project:
        raise NotFoundError("session_not_found", "No such agent session in this project.")
    return job


def digest(job: Job) -> str:
    return hashlib.sha256(
        canonical_json([job.id, job.project_id, job.input, job.result])
    ).hexdigest()


def decide(
    session: Session,
    project: str,
    job: Job,
    actor: str,
    decision: Literal["stage", "dismiss"],
    content_sha256: str,
) -> Approval:
    """A decision can create at most one draft. It is never a research or execution approval."""
    bound = AgentInput.model_validate(job.input)
    if job.state != "succeeded" or digest(job) != content_sha256:
        raise ConflictError("stale_proposal", "Review the exact, completed proposal.")
    if not actor.strip() or bound.task in {"diagnosis", "explanation"}:
        raise InvalidRequestError("invalid_decision", "Choose a draft and provide a name.")
    review = Approval(
        id=job.id,
        project_id=project,
        artifact_type="agent_proposal",
        artifact_id=job.id,
        decision=decision,
        actor=actor.strip(),
        content_sha256=content_sha256,
    )
    session.add(review)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError("already_decided", "This proposal already has a decision.") from exc
    if decision == "dismiss":
        return review
    candidate = Candidate.model_validate(job.result)
    target, base = bound.target_id, bound.base_version
    if bound.task == "code":
        validate(session, project, bound, candidate.text)
        review.artifact_id = strategies.stage(
            session, project, target, candidate.text, base, origin="agent"
        ).id
    else:
        document = specifications.parse_text(candidate.text)
        validate(session, project, bound, document)
        if bound.task == "specification":
            review.artifact_id = specifications.create_specification(
                session, project, name=document["name"], paper_id=target, text=candidate.text
            ).id
        else:
            review.artifact_id = analyses.save_analysis(
                session, target, document, base or None, origin="agent"
            ).id
    return review
