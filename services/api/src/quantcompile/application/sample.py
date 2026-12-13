"""Creates the offline example project from the bundled synthetic paper and specification."""

from __future__ import annotations

import io
import json
import time
from importlib.resources import files
from typing import Final

from quantcompile.application.datasets import import_dataset
from quantcompile.application.papers import import_paper
from quantcompile.application.projects import create_project
from quantcompile.application.specifications import create_specification
from quantcompile.datasets.models import Columns, DatasetImport
from quantcompile.persistence.models import TERMINAL_JOB_STATES, Job, Paper
from quantcompile.workspace import Workspace

SAMPLE_PACKAGE: Final = "quantcompile.sample"
PDF_NAME: Final = "synthetic-sma-crossover.pdf"
SPEC_NAME: Final = "synthetic-sma-crossover.spec.json"
CSV_NAME: Final = "syn-usd-1d.csv"
PROJECT_NAME: Final = "Example: synthetic SMA crossover"
PROJECT_DESCRIPTION: Final = (
    "Example shipped with QuantCompile. The paper is synthetic and reports no results; the "
    "specification is a draft whose cost assumptions still need your review."
)


def _wait_for_extraction(workspace: Workspace, paper_id: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with workspace.sessions() as session:
            paper = session.get(Paper, paper_id)
            job = (
                session.get(Job, paper.extraction_job_id)
                if paper and paper.extraction_job_id
                else None
            )
            if job is None or job.state in TERMINAL_JOB_STATES:
                return
        time.sleep(0.05)


def create_sample_project(workspace: Workspace, *, wait_seconds: float = 30.0) -> str:
    """Create the example project, import its paper and bars, and add the draft specification.

    The specification is added after extraction finishes (or ``wait_seconds`` pass), so its
    evidence is checked against the extracted pages. Returns the project ID.
    """
    with workspace.sessions.begin() as session:
        project_id = create_project(session, name=PROJECT_NAME, description=PROJECT_DESCRIPTION).id
    sample = files(SAMPLE_PACKAGE)
    pdf = sample.joinpath(PDF_NAME).read_bytes()
    paper_id = import_paper(workspace, project_id, PDF_NAME, io.BytesIO(pdf))
    import_dataset(
        workspace,
        project_id,
        io.BytesIO(sample.joinpath(CSV_NAME).read_bytes()),
        DatasetImport(
            symbol="SYN/USD",
            venue="synthetic",
            timeframe="1d",
            timezone="UTC",
            timestamp_convention="bar_open",
            source="QuantCompile synthetic fixture v1",
            license="MIT",
            columns=Columns(
                timestamp="timestamp",
                open="open",
                high="high",
                low="low",
                close="close",
                volume="volume",
            ),
        ),
    )
    _wait_for_extraction(workspace, paper_id, wait_seconds)
    spec = json.loads(sample.joinpath(SPEC_NAME).read_text(encoding="utf-8"))
    spec["source"]["paper_id"] = paper_id
    with workspace.sessions.begin() as session:
        create_specification(
            session,
            project_id,
            name=spec["name"],
            paper_id=paper_id,
            text=json.dumps(spec, indent=2, ensure_ascii=False),
        )
    return project_id
