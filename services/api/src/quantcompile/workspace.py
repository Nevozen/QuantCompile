"""Opens the local data directory: database, migrations, artifact store and job queue."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from quantcompile.config import Settings
from quantcompile.jobs.manager import Handler, JobManager
from quantcompile.persistence.database import create_database_engine, migrate, session_factory
from quantcompile.storage.artifacts import ArtifactStore

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Workspace:
    settings: Settings
    engine: Engine
    sessions: sessionmaker[Session]
    artifacts: ArtifactStore
    jobs: JobManager

    @classmethod
    def open(cls, settings: Settings, handlers: Mapping[str, Handler] | None = None) -> Workspace:
        """Create or upgrade the data directory and recover from an unclean shutdown."""
        for directory in (settings.data_dir, settings.artifacts_dir, settings.scratch_dir):
            directory.mkdir(parents=True, exist_ok=True)
        engine = create_database_engine(settings.database_path)
        migrate(engine)
        sessions = session_factory(engine)
        jobs = JobManager(sessions, handlers, workers=settings.job_workers)
        interrupted = jobs.recover()
        if interrupted:
            logger.warning("marked %d job(s) from a previous run as interrupted", len(interrupted))
        return cls(settings, engine, sessions, ArtifactStore(settings.artifacts_dir), jobs)

    def close(self) -> None:
        self.jobs.stop()
        self.engine.dispose()
