"""Opens the workspace with every job handler registered and stale artifacts reconciled."""

from __future__ import annotations

import logging

from quantcompile.agents.proposals import AGENT_JOB
from quantcompile.application import agents, datasets, papers, runs
from quantcompile.config import Settings
from quantcompile.workspace import Workspace

logger = logging.getLogger(__name__)


def open_application(settings: Settings) -> Workspace:
    workspace = Workspace.open(settings)
    try:
        _initialize(workspace)
    except BaseException:
        workspace.close()
        raise
    return workspace


def _initialize(workspace: Workspace) -> None:
    workspace.jobs.register(papers.EXTRACT_JOB, papers.extraction_handler(workspace))
    workspace.jobs.register(runs.BACKTEST, runs.handler(workspace), requires_review=True)
    workspace.jobs.register(AGENT_JOB, agents.handler(workspace), requires_review=True)
    with workspace.sessions() as session:
        referenced = papers.referenced_artifacts(session) | datasets.referenced_artifacts(session)
        referenced.update(runs.referenced_artifacts(session))
    removed = workspace.artifacts.reconcile(referenced)
    if removed:
        logger.info("removed %d unreferenced artifact(s)", len(removed))
    for leftover in workspace.settings.scratch_dir.glob("extract-*.json"):
        leftover.unlink(missing_ok=True)
