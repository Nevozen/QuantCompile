"""Manual paper analyses."""

from __future__ import annotations

from fastapi import APIRouter, status
from sqlalchemy.orm import Session

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep
from quantcompile.application import analyses
from quantcompile.application.papers import get_paper
from quantcompile.persistence.models import Analysis
from quantcompile_contracts.analysis import blank_analysis

router = APIRouter(tags=["analyses"])


def _full(session: Session, analysis: Analysis) -> schemas.Analysis:
    paper = get_paper(session, analysis.paper_id)
    issues = analyses.check_analysis(session, paper, analysis.content)
    return schemas.Analysis(
        **schemas.AnalysisSummary.model_validate(analysis).model_dump(),
        content=analysis.content,
        issues=[schemas.Issue(**analyses.issue_dict(issue)) for issue in issues],
    )


@router.get("/papers/{paper_id}/analyses")
def list_analyses(paper_id: str, session: SessionDep) -> schemas.AnalysisList:
    return schemas.AnalysisList(
        items=[
            schemas.AnalysisSummary.model_validate(item)
            for item in analyses.list_analyses(session, paper_id)
        ]
    )


@router.get("/papers/{paper_id}/analyses/template")
def analysis_template(paper_id: str, session: SessionDep) -> schemas.AnalysisTemplate:
    """A valid starting document in which every finding is unknown."""
    return schemas.AnalysisTemplate(content=blank_analysis(get_paper(session, paper_id).title))


@router.post("/papers/{paper_id}/analyses", status_code=status.HTTP_201_CREATED)
def create_analysis(
    paper_id: str, body: schemas.AnalysisCreate, session: SessionDep
) -> schemas.Analysis:
    """Save a new revision. Drafts may have issues; approval requires none."""
    analysis = analyses.save_analysis(session, paper_id, body.content, body.base_revision)
    return _full(session, analysis)


@router.get("/analyses/{analysis_id}")
def read_analysis(analysis_id: str, session: SessionDep) -> schemas.Analysis:
    return _full(session, analyses.get_analysis(session, analysis_id))


@router.post("/analyses/{analysis_id}/approve")
def approve_analysis(
    analysis_id: str, body: schemas.ApprovalRequest, session: SessionDep
) -> schemas.Analysis:
    analysis = analyses.approve_analysis(
        session, analysis_id, content_sha256=body.content_sha256, approved_by=body.approved_by
    )
    return _full(session, analysis)
