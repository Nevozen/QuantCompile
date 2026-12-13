"""Persistent local job queue.

Jobs are committed in state ``queued`` before they are acknowledged, claimed one at a time by
worker threads, and finish as ``succeeded``, ``failed`` or ``cancelled``. A job that was running
when the process stopped is marked ``interrupted`` (at shutdown, or at the next start-up after a
crash) rather than reported as successful; retrying it creates a new attempt and keeps the old
record.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from quantcompile.errors import ConflictError, NotFoundError
from quantcompile.persistence.models import TERMINAL_JOB_STATES, Job
from quantcompile.persistence.types import utc_now

logger = logging.getLogger(__name__)

RETRYABLE_STATES: Final = frozenset({"failed", "cancelled", "interrupted"})
INTERNAL_ERROR: Final = "internal_error"
_INTERRUPTED: Final = {
    "error_code": "interrupted",
    "error_message": "the application stopped while the job was running",
}


class JobFailedError(Exception):
    """Raised by a handler to fail its job with a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class JobCancelledError(Exception):
    """Raised by a handler that stopped because cancellation was requested."""


@dataclass(slots=True)
class JobContext:
    job_id: str
    type: str
    project_id: str | None
    input: Any
    attempt: int
    cancel_event: threading.Event
    _report: Callable[[str, str], None] = field(repr=False)

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def check_cancelled(self) -> None:
        if self.cancelled:
            raise JobCancelledError

    def milestone(self, text: str) -> None:
        """Record a real progress milestone; never an estimated percentage."""
        self._report(self.job_id, text)


Handler = Callable[[JobContext], Any]


class JobManager:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        handlers: Mapping[str, Handler] | None = None,
        *,
        workers: int = 2,
        poll_interval: float = 1.0,
    ) -> None:
        if workers < 1:
            raise ValueError("at least one worker is required")
        self._sessions = sessions
        self._handlers = dict(handlers or {})
        self._requires_review: set[str] = set()
        self._workers = workers
        self._poll_interval = poll_interval
        self._claim_lock = threading.Lock()
        self._running: dict[str, threading.Event] = {}
        self._running_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def register(self, job_type: str, handler: Handler, *, requires_review: bool = False) -> None:
        self._handlers[job_type] = handler
        if requires_review:
            self._requires_review.add(job_type)

    def enqueue(
        self,
        session: Session,
        *,
        job_type: str,
        input: Any,
        project_id: str | None = None,
        retry_of: Job | None = None,
    ) -> Job:
        """Add a queued job to ``session``; workers see it once the caller commits.

        Call :meth:`notify` after committing to wake an idle worker immediately.
        """
        if job_type not in self._handlers:
            raise ValueError(f"no handler is registered for job type {job_type!r}")
        job = Job(
            type=job_type,
            input=input,
            project_id=project_id,
            attempt=retry_of.attempt + 1 if retry_of else 1,
            retry_of=retry_of.id if retry_of else None,
        )
        session.add(job)
        session.flush()
        return job

    def notify(self) -> None:
        self._wake.set()

    @staticmethod
    def get(session: Session, job_id: str) -> Job:
        job = session.get(Job, job_id)
        if job is None:
            raise NotFoundError("job_not_found", "the job does not exist", {"job_id": job_id})
        return job

    def cancel(self, job_id: str) -> Job:
        """Cancel a queued job at once, or ask a running job to stop."""
        with self._claim_lock, self._sessions.begin() as session:
            job = self.get(session, job_id)
            if job.state in TERMINAL_JOB_STATES:
                raise ConflictError(
                    "job_finished", f"the job is already {job.state}", {"state": job.state}
                )
            now = utc_now()
            if job.state == "queued":
                job.state, job.finished_at, job.milestone = "cancelled", now, "cancelled"
            job.cancel_requested, job.updated_at = True, now
        with self._running_lock:
            event = self._running.get(job_id)
        if event is not None:
            event.set()
        return job

    def retry(self, session: Session, job_id: str) -> Job:
        job = self.get(session, job_id)
        if job.type in self._requires_review:
            raise ConflictError(
                "review_required", "Review the inputs and approve a new attempt in the workspace."
            )
        if job.state not in RETRYABLE_STATES:
            raise ConflictError(
                "job_not_retryable", f"a {job.state} job cannot be retried", {"state": job.state}
            )
        return self.enqueue(
            session,
            job_type=job.type,
            input=job.input,
            project_id=job.project_id,
            retry_of=job,
        )

    def recover(self) -> list[str]:
        """Mark jobs left running by a previous process as interrupted; return their IDs."""
        now = utc_now()
        with self._sessions.begin() as session:
            ids = list(session.scalars(select(Job.id).where(Job.state == "running")))
            if ids:
                session.execute(
                    update(Job)
                    .where(Job.id.in_(ids))
                    .values(state="interrupted", finished_at=now, updated_at=now, **_INTERRUPTED)
                )
        return ids

    def _claim(self) -> Job | None:
        with self._claim_lock, self._sessions.begin() as session:
            job = session.scalars(
                select(Job).where(Job.state == "queued").order_by(Job.created_at, Job.id).limit(1)
            ).first()
            if job is None:
                return None
            now = utc_now()
            job.state, job.started_at, job.updated_at = "running", now, now
            job.milestone = "started"
            return job

    def _report(self, job_id: str, text: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(Job)
                .where(Job.id == job_id, Job.state == "running")
                .values(milestone=text[:200], updated_at=utc_now())
            )

    def _finish(self, job_id: str, state: str, **values: Any) -> None:
        now = utc_now()
        with self._claim_lock, self._sessions.begin() as session:
            # A cancellation accepted just as the handler returned must win over publication.
            if session.scalar(select(Job.cancel_requested).where(Job.id == job_id)):
                state, values = "cancelled", {"milestone": "cancelled"}
            session.execute(
                update(Job)
                .where(Job.id == job_id, Job.state == "running")
                .values(state=state, finished_at=now, updated_at=now, **values)
            )

    def _cancel_requested(self, job_id: str) -> bool:
        with self._sessions() as session:
            return bool(session.scalar(select(Job.cancel_requested).where(Job.id == job_id)))

    def run_once(self) -> bool:
        """Claim and run one queued job in the calling thread. Returns False if none is queued."""
        job = self._claim()
        if job is None:
            return False
        event = threading.Event()
        with self._running_lock:
            self._running[job.id] = event
        if self._stop.is_set() or self._cancel_requested(job.id):
            event.set()
        context = JobContext(
            job_id=job.id,
            type=job.type,
            project_id=job.project_id,
            input=job.input,
            attempt=job.attempt,
            cancel_event=event,
            _report=self._report,
        )
        try:
            handler = self._handlers.get(job.type)
            if handler is None:
                raise JobFailedError("unknown_job_type", f"no handler for {job.type!r}")
            context.check_cancelled()
            result = handler(context)
            context.check_cancelled()
        except JobCancelledError:
            if self._cancel_requested(job.id):
                self._finish(job.id, "cancelled", milestone="cancelled")
            else:
                self._finish(job.id, "interrupted", **_INTERRUPTED)
        except JobFailedError as exc:
            self._finish(job.id, "failed", error_code=exc.code, error_message=exc.message)
        except Exception:
            logger.exception("job %s (%s) failed unexpectedly", job.id, job.type)
            self._finish(
                job.id,
                "failed",
                error_code=INTERNAL_ERROR,
                error_message="the job failed unexpectedly; see the application log",
            )
        else:
            self._finish(job.id, "succeeded", result=result, milestone="completed")
        finally:
            with self._running_lock:
                self._running.pop(job.id, None)
        return True

    def run_until_idle(self) -> int:
        """Run queued jobs in the calling thread until none is left; return how many ran."""
        count = 0
        while self.run_once():
            count += 1
        return count

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                ran = self.run_once()
            except Exception:
                logger.exception("the job worker loop failed")
                ran = False
            if not ran:
                self._wake.wait(self._poll_interval)
                self._wake.clear()

    def start(self) -> None:
        if self._threads:
            return
        self._stop.clear()
        for index in range(self._workers):
            thread = threading.Thread(target=self._loop, name=f"qc-job-{index}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self, timeout: float = 10.0) -> None:
        """Stop the workers. Running jobs are asked to stop and are recorded as interrupted."""
        self._stop.set()
        self._wake.set()
        with self._running_lock:
            events = list(self._running.values())
        for event in events:
            event.set()
        for thread in self._threads:
            thread.join(timeout)
        self._threads.clear()
