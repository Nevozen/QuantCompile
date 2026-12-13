"""One project-scoped task per agent session. Nothing here approves or runs a strategy."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

from sqlalchemy.orm import Session

from quantcompile.agents import bridge, proposals
from quantcompile.agents.proposals import AgentInput, AgentRequest, Provider
from quantcompile.application import runs, sample, strategies
from quantcompile.errors import AppError, InvalidRequestError
from quantcompile.jobs.manager import Handler, JobContext, JobFailedError
from quantcompile.persistence.models import AgentEvent, Job
from quantcompile.strategies.signals import SMA_SOURCE
from quantcompile.workspace import Workspace
from quantcompile_contracts.analysis import blank_analysis


def audit(
    session: Session, project: str, session_id: str, provider: Provider, kind: str, message: str
) -> None:
    session.add(
        AgentEvent(
            project_id=project, session_id=session_id, provider=provider, kind=kind, message=message
        )
    )


def example_hash() -> str:
    data = json.loads(files(sample.SAMPLE_PACKAGE).joinpath(sample.SPEC_NAME).read_bytes())
    return str(data["source"]["pdf_sha256"])


def _example(session: Session, project: str, bound: AgentInput) -> dict[str, Any]:
    spec = json.loads(files(sample.SAMPLE_PACKAGE).joinpath(sample.SPEC_NAME).read_bytes())
    target = bound.target_id
    required = InvalidRequestError(
        "fixture_only", "The offline example adapter only covers the bundled SMA paper and rules."
    )
    if bound.task == "code":
        approved = strategies.approved_spec(session, project, target).content
        if any(approved[k] != spec[k] for k in ("features", "signals", "warmup_bars")):
            raise required
        for key in ("fast_window", "slow_window"):
            if approved["parameters"].get(key) != spec["parameters"][key]:
                raise required
        target = approved["source"]["paper_id"]
    paper = proposals.project_paper(session, project, target)
    if paper.sha256 != spec["source"]["pdf_sha256"]:
        raise required
    spec["source"]["paper_id"] = target
    if bound.task == "code":
        return {"strategy": SMA_SOURCE}
    if bound.task == "analysis":
        return {"template": blank_analysis(spec["source"]["title"]), "specification": spec}
    return {"specification": spec}


def start(workspace: Workspace, project: str, request: AgentRequest) -> Job:
    with workspace.sessions.begin() as session:
        bound = proposals.bind(session, project, request, "fixture")
        if bound.task not in {"diagnosis", "explanation"}:
            _example(session, project, bound)
        job = workspace.jobs.enqueue(
            session, job_type=proposals.AGENT_JOB, project_id=project, input=bound.model_dump()
        )
        audit(session, project, job.id, "fixture", "queued", f"Requested {bound.task}.")
    workspace.jobs.notify()
    return job


def _inputs(workspace: Workspace, project: str, bound: AgentInput) -> dict[str, Any]:
    with workspace.sessions() as session:
        if bound.task not in {"diagnosis", "explanation"}:
            return _example(session, project, bound)
        run = runs.get_run(session, project, bound.target_id)
        if run.state == "failed":
            return {"failure": run.error_code}
        portfolio = json.loads(runs.results(workspace, run))["strategy"]
        return {"warnings": len(portfolio["warnings"])}


def handler(workspace: Workspace) -> Handler:
    def run(context: JobContext) -> dict[str, Any]:
        project = context.project_id
        bound = AgentInput.model_validate(context.input)
        if not project or bound.provider != "fixture":
            raise JobFailedError("unsupported_adapter", "Choose a supported provider.")
        messages = {
            "session_started": "Local fixture v1. No network or model request.",
            "message_delta": bridge.PROGRESS[bound.task],
            "artifact_proposed": "Validating the proposed artifact.",
            "validated": "Validation finished. No approval or execution.",
        }

        def report(kind: str) -> None:
            context.check_cancelled()
            context.milestone(messages[kind])
            with workspace.sessions.begin() as session:
                audit(session, project, context.job_id, "fixture", kind, messages[kind])

        try:
            data = _inputs(workspace, project, bound)
            output = bridge.invoke(context, bound.task, data, report)
            with workspace.sessions() as session:
                candidate = proposals.validate(session, project, bound, output)
            report("validated")
            return candidate.model_dump()
        except AppError as exc:
            raise JobFailedError(exc.code, exc.message) from exc
        except (ValueError, RecursionError) as exc:
            raise JobFailedError("invalid_candidate", "The proposed draft was invalid.") from exc

    return run
