"""Opens the local data directory: database, migrations, artifact store and job queue."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from quantcompile.config import Settings
from quantcompile.datasets.models import RecentWindow
from quantcompile.errors import ConflictError
from quantcompile.jobs.manager import Handler, JobManager
from quantcompile.persistence.database import (
    create_database_engine,
    current_revision,
    migrate,
    session_factory,
)
from quantcompile.storage.artifacts import ArtifactStore
from quantcompile.storage.ownership import acquire, reject_links

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Workspace:
    settings: Settings
    engine: Engine
    sessions: sessionmaker[Session]
    artifacts: ArtifactStore
    jobs: JobManager
    _resources: ExitStack
    recent_window: RecentWindow | None = field(default=None, repr=False)

    @classmethod
    def open(cls, settings: Settings, handlers: Mapping[str, Handler] | None = None) -> Workspace:
        """Create or upgrade the data directory and recover from an unclean shutdown."""
        with ExitStack() as stack:
            stack.enter_context(acquire(settings.data_dir))
            db = settings.database_path
            reject_links(
                settings.artifacts_dir,
                settings.scratch_dir,
                db,
                *(Path(f"{db}{suffix}") for suffix in ("-wal", "-shm", "-journal")),
            )
            for directory in (settings.artifacts_dir, settings.scratch_dir):
                directory.mkdir(mode=0o700, exist_ok=True)
            artifacts = ArtifactStore(settings.artifacts_dir)
            engine = create_database_engine(db)
            stack.callback(engine.dispose)
            # A fresh database must never make an existing artifact store look empty.
            if (not db.is_file() or not current_revision(engine)) and next(
                artifacts.digests(), None
            ):
                raise ConflictError(
                    "missing_metadata",
                    "Artifacts exist without a versioned database. Restore the full workspace "
                    "from a backup or choose a different data directory.",
                )
            migrate(engine)
            sessions = session_factory(engine)
            jobs = JobManager(sessions, handlers, workers=settings.job_workers)
            interrupted = jobs.recover()
            if interrupted:
                logger.warning(
                    "marked %d job(s) from a previous run as interrupted", len(interrupted)
                )
            stack.callback(jobs.stop)
            return cls(settings, engine, sessions, artifacts, jobs, stack.pop_all())

    def close(self) -> None:
        self._resources.close()
        self.recent_window = None
