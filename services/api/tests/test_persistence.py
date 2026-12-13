from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import event, inspect, text
from sqlalchemy.exc import IntegrityError, StatementError

from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings, default_data_dir
from quantcompile.errors import ConflictError
from quantcompile.persistence.database import (
    MIGRATIONS_PACKAGE,
    create_database_engine,
    current_revision,
    head_revision,
    migrate,
)
from quantcompile.persistence.models import Base, Job, Project
from quantcompile.storage.artifacts import ArtifactStore
from quantcompile.workspace import Workspace


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [
        pytest.param(
            "win32",
            {"LOCALAPPDATA": "C:/Users/u/AppData/Local"},
            Path("C:/Users/u/AppData/Local/QuantCompile"),
            id="windows",
        ),
        pytest.param(
            "darwin", {}, Path("/home/u/Library/Application Support/QuantCompile"), id="macos"
        ),
        pytest.param("linux", {}, Path("/home/u/.local/share/quantcompile"), id="linux"),
        pytest.param("linux", {"XDG_DATA_HOME": "/xdg"}, Path("/xdg/quantcompile"), id="linux-xdg"),
        pytest.param("win32", {"QUANTCOMPILE_DATA_DIR": "/custom"}, Path("/custom"), id="override"),
    ],
)
def test_default_data_dir_follows_os_conventions(
    platform: str, env: dict[str, str], expected: Path
) -> None:
    assert default_data_dir(env, platform, home=Path("/home/u")) == expected


def test_migrations_reach_head_and_match_the_models(tmp_path: Path) -> None:
    engine = create_database_engine(tmp_path / "db.sqlite3")
    migrate(engine)
    assert current_revision(engine) == head_revision()
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"render_as_batch": True})
        assert compare_metadata(context, Base.metadata) == []
    engine.dispose()


def test_migrating_twice_is_a_no_op(tmp_path: Path) -> None:
    engine = create_database_engine(tmp_path / "db.sqlite3")
    migrate(engine)
    migrate(engine)
    assert current_revision(engine) == head_revision()
    engine.dispose()


def test_upgrade_rolls_back_ddl_and_keeps_the_original_project(settings: Settings) -> None:
    engine = create_database_engine(settings.database_path)
    config = Config()
    config.set_main_option("script_location", f"{MIGRATIONS_PACKAGE}:.")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0001")
        connection.execute(
            text(
                "INSERT INTO projects VALUES ('old', 'Existing study', 'preserve', 0, "
                "'2026-12-01T00:00:00.000000Z', '2026-12-01T00:00:00.000000Z')"
            )
        )

    def fail_after_first_table(_conn: Any, _cursor: Any, sql: str, *_: Any) -> None:
        if "CREATE TABLE paper_pages" in sql:
            raise OSError("interrupted migration")

    event.listen(engine, "before_cursor_execute", fail_after_first_table)
    with pytest.raises(OSError, match="interrupted migration"):
        migrate(engine)
    assert current_revision(engine) == "0001"
    assert "papers" not in inspect(engine).get_table_names()
    engine.dispose()
    reopened = open_application(settings)
    try:
        assert current_revision(reopened.engine) == head_revision()
        with reopened.sessions() as session:
            project = session.get(Project, "old")
            assert project is not None
            assert project.name == "Existing study"
    finally:
        reopened.close()


def test_missing_database_never_reconciles_retained_artifacts(settings: Settings) -> None:
    store = ArtifactStore(settings.artifacts_dir)
    study = store.put_bytes(b"recover me")
    with pytest.raises(ConflictError, match="without a versioned database"):
        open_application(settings)
    assert not settings.database_path.exists()
    assert store.read_bytes(study.sha256) == b"recover me"
    settings.database_path.touch()
    with pytest.raises(ConflictError, match="without a versioned database"):
        open_application(settings)
    assert store.verify(study.sha256)


def test_sqlite_enforces_foreign_keys_and_uses_wal(workspace: Workspace) -> None:
    with workspace.engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
    with pytest.raises(IntegrityError), workspace.sessions.begin() as session:
        session.add(Job(type="noop", input={}, project_id="missing"))


def test_timestamps_round_trip_as_utc(workspace: Workspace) -> None:
    created = datetime(2026, 12, 6, 15, 30, 1, 123456, tzinfo=timezone(timedelta(hours=7)))
    with workspace.sessions.begin() as session:
        project = Project(name="p", created_at=created, updated_at=created)
        session.add(project)
    with workspace.sessions() as session:
        loaded = session.get(Project, project.id)
        assert loaded is not None
        assert loaded.created_at == created
        assert loaded.created_at.tzinfo is UTC


def test_naive_timestamps_are_rejected(workspace: Workspace) -> None:
    with (
        pytest.raises(StatementError, match="timezone-aware"),
        workspace.sessions.begin() as session,
    ):
        session.add(Project(name="p", created_at=datetime(2026, 1, 1)))


def test_data_survives_reopening_the_workspace(settings: Settings) -> None:
    first = Workspace.open(settings)
    with first.sessions.begin() as session:
        session.add(Project(name="persisted", description="kept across restarts"))
    first.close()
    second = Workspace.open(settings)
    with second.sessions() as session:
        names = [project.name for project in session.query(Project)]
    second.close()
    assert names == ["persisted"]
