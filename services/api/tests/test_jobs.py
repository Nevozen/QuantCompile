from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from quantcompile.config import Settings
from quantcompile.errors import ConflictError
from quantcompile.jobs.manager import JobContext, JobFailedError, JobManager
from quantcompile.persistence.models import Job
from quantcompile.workspace import Workspace


def _enqueue(jobs: JobManager, workspace: Workspace, job_type: str, data: Any = None) -> str:
    with workspace.sessions.begin() as session:
        job = jobs.enqueue(session, job_type=job_type, input=data or {})
        job_id = job.id
    jobs.notify()
    return job_id


def _job(workspace: Workspace, job_id: str) -> Job:
    with workspace.sessions() as session:
        job = session.get(Job, job_id)
        assert job is not None
        return job


def _wait_for(workspace: Workspace, job_id: str, states: set[str], timeout: float = 10) -> Job:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = _job(workspace, job_id)
        if job.state in states:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not reach {states}")


def test_successful_job_records_result_and_milestones(workspace: Workspace) -> None:
    def handler(context: JobContext) -> dict[str, Any]:
        context.milestone("halfway")
        return {"echo": context.input["value"]}

    workspace.jobs.register("echo", handler)
    job_id = _enqueue(workspace.jobs, workspace, "echo", {"value": 3})
    assert _job(workspace, job_id).state == "queued"
    assert workspace.jobs.run_until_idle() == 1
    job = _job(workspace, job_id)
    assert (job.state, job.result, job.milestone) == ("succeeded", {"echo": 3}, "completed")
    assert job.started_at is not None
    assert job.finished_at is not None
    assert job.started_at <= job.finished_at


def test_handler_failure_keeps_its_error_code(workspace: Workspace) -> None:
    def handler(context: JobContext) -> None:
        raise JobFailedError("corrupt_pdf", "the PDF could not be parsed")

    workspace.jobs.register("fail", handler)
    job_id = _enqueue(workspace.jobs, workspace, "fail")
    workspace.jobs.run_until_idle()
    job = _job(workspace, job_id)
    assert (job.state, job.error_code) == ("failed", "corrupt_pdf")
    assert job.result is None


def test_unexpected_exception_fails_without_leaking_details(
    workspace: Workspace, caplog: pytest.LogCaptureFixture
) -> None:
    def handler(context: JobContext) -> None:
        raise RuntimeError("secret path C:/Users/someone")

    workspace.jobs.register("boom", handler)
    job_id = _enqueue(workspace.jobs, workspace, "boom")
    workspace.jobs.run_until_idle()
    job = _job(workspace, job_id)
    assert (job.state, job.error_code) == ("failed", "internal_error")
    assert "secret" not in (job.error_message or "")
    assert job_id in caplog.text
    assert "secret path" not in caplog.text


def test_cancelling_a_queued_job_prevents_it_from_running(workspace: Workspace) -> None:
    calls: list[str] = []
    workspace.jobs.register("noop", lambda context: calls.append(context.job_id))
    job_id = _enqueue(workspace.jobs, workspace, "noop")
    assert workspace.jobs.cancel(job_id).state == "cancelled"
    assert workspace.jobs.run_until_idle() == 0
    assert calls == []
    with pytest.raises(ConflictError):
        workspace.jobs.cancel(job_id)


def test_cancelling_a_running_job_stops_it(workspace: Workspace) -> None:
    started = threading.Event()

    def handler(context: JobContext) -> None:
        started.set()
        context.cancel_event.wait(10)
        context.check_cancelled()

    workspace.jobs.register("wait", handler)
    workspace.jobs.start()
    job_id = _enqueue(workspace.jobs, workspace, "wait")
    assert started.wait(10)
    workspace.jobs.cancel(job_id)
    job = _wait_for(workspace, job_id, {"cancelled"})
    assert job.cancel_requested


def test_stopping_the_manager_interrupts_running_jobs(workspace: Workspace) -> None:
    started = threading.Event()

    def handler(context: JobContext) -> None:
        started.set()
        context.cancel_event.wait(10)
        context.check_cancelled()

    workspace.jobs.register("wait", handler)
    workspace.jobs.start()
    job_id = _enqueue(workspace.jobs, workspace, "wait")
    assert started.wait(10)
    workspace.jobs.stop()
    job = _job(workspace, job_id)
    assert (job.state, job.error_code) == ("interrupted", "interrupted")


def test_jobs_left_running_by_a_crash_are_interrupted_on_start(settings: Settings) -> None:
    first = Workspace.open(settings)
    with first.sessions.begin() as session:
        session.add(Job(id="crashed", type="noop", input={}, state="running"))
        session.add(Job(id="waiting", type="noop", input={}, state="queued"))
    with pytest.raises(ConflictError, match="Cannot lock"):
        Workspace.open(settings)
    assert _job(first, "crashed").state == "running"
    first.close()

    second = Workspace.open(settings)
    try:
        assert _job(second, "crashed").state == "interrupted"
        assert _job(second, "waiting").state == "queued"
    finally:
        second.close()


def test_retry_creates_a_new_attempt_and_keeps_the_old_record(workspace: Workspace) -> None:
    outcomes = iter([JobFailedError("timeout", "too slow"), None])

    def handler(context: JobContext) -> str:
        outcome = next(outcomes)
        if outcome is not None:
            raise outcome
        return f"attempt {context.attempt}"

    workspace.jobs.register("flaky", handler)
    first_id = _enqueue(workspace.jobs, workspace, "flaky", {"x": 1})
    workspace.jobs.run_until_idle()
    with workspace.sessions.begin() as session:
        retry_id = workspace.jobs.retry(session, first_id).id
    workspace.jobs.run_until_idle()
    first, retry = _job(workspace, first_id), _job(workspace, retry_id)
    assert (first.state, first.attempt) == ("failed", 1)
    assert (retry.state, retry.attempt, retry.retry_of) == ("succeeded", 2, first_id)
    assert (retry.input, retry.result) == ({"x": 1}, "attempt 2")
    with workspace.sessions.begin() as session, pytest.raises(ConflictError):
        workspace.jobs.retry(session, retry_id)


def test_unregistered_job_types_are_refused(workspace: Workspace) -> None:
    with workspace.sessions.begin() as session, pytest.raises(ValueError, match="no handler"):
        workspace.jobs.enqueue(session, job_type="unknown", input={})
