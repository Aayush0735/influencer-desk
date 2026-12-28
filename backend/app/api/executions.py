from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.campaigns import Filters
from app.api.deps import DB, AnyUser, Editor, Runner, allowed_campaigns, execution_for
from app.models import (
    AgentExecutionLog,
    Approval,
    MessageStatus,
    OutreachMessage,
    Stage,
    WorkflowExecution,
    WorkflowType,
)
from app.models import CampaignInfluencer as CI
from app.models import ExecutionStatus as S
from app.services import audit, llm, metrics
from app.utils.time import utcnow
from app.workflows.runner import NotReady

router = APIRouter(prefix="/executions", tags=["executions"])


class ShortlistIn(BaseModel):
    approved_ids: list[int]


def out(e: WorkflowExecution) -> dict:
    end = e.finished_at or (e.updated_at if e.status not in (S.RUNNING, S.QUEUED) else utcnow())
    return {
        "id": e.id,
        "campaign_id": e.campaign_id,
        "campaign_name": e.campaign.name,
        "workflow_type": e.workflow_type,
        "status": e.status,
        "current_stage": e.current_stage,
        "current_agent": e.current_agent,
        "total_records": e.total_records,
        "stage_total": e.stage_total,
        "stage_processed": e.stage_processed,
        "retry_count": e.retry_count,
        "summary": e.summary,
        "error": e.error,
        "started_at": e.started_at,
        "finished_at": e.finished_at,
        "created_at": e.created_at,
        "elapsed_seconds": int((end - e.started_at).total_seconds()) if e.started_at else 0,
        "is_retry": bool((e.input or {}).get("retry_ids")),
        "filename": (e.input or {}).get("filename"),
    }


def act(fn):
    try:
        return fn()
    except NotReady as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("")
def list_executions(db: DB, user: AnyUser, campaign_id: int | None = None, limit: int = 50) -> list[dict]:
    query = select(WorkflowExecution).order_by(WorkflowExecution.created_at.desc()).limit(min(limit, 200))
    ids = allowed_campaigns(db, user, campaign_id)
    if ids is not None:
        query = query.where(WorkflowExecution.campaign_id.in_(ids))
    return [out(e) for e in db.scalars(query)]


@router.get("/{execution_id}")
def detail(execution_id: str, db: DB, user: AnyUser) -> dict:
    e = execution_for(db, user, execution_id)
    logs = db.scalars(select(AgentExecutionLog).where(AgentExecutionLog.execution_id == e.id).order_by(AgentExecutionLog.id))
    approvals = db.scalars(select(Approval).where(Approval.execution_id == e.id).order_by(Approval.id))
    messages = dict(
        db.execute(select(OutreachMessage.status, func.count()).join(CI).where(CI.execution_id == e.id, OutreachMessage.selected).group_by(OutreachMessage.status)).all()
    )
    return out(e) | {
        "funnel": metrics.funnel(db, [e.campaign_id], e.id),
        "requirements": e.campaign.requirements,
        "message_counts": messages,
        "failed_records": db.scalar(select(func.count()).select_from(CI).where(CI.execution_id == e.id, CI.stage == Stage.FAILED)),
        "engine": llm.engine_name(),
        "logs": [{c.name: getattr(log, c.name) for c in AgentExecutionLog.__table__.columns} for log in logs],
        "approvals": [{"type": a.approval_type, "status": a.status, "detail": a.detail, "requested_at": a.requested_at, "decided_at": a.decided_at} for a in approvals],
    }


@router.post("/{execution_id}/clarify", status_code=202)
def clarify(execution_id: str, body: Filters, db: DB, user: Editor, runner: Runner) -> dict:
    e = execution_for(db, user, execution_id)
    answers = {k: v for k, v in body.model_dump().items() if v not in (None, "", [])}
    if not answers:
        raise HTTPException(422, "Answer at least one question.")
    e.campaign.form_filters = {**(e.campaign.form_filters or {}), **answers}
    db.commit()
    act(lambda: runner.answer(execution_id, S.WAITING_INPUT, {"answered": True}))
    return {"status": "running"}


@router.post("/{execution_id}/approve-shortlist", status_code=202)
def approve_shortlist(execution_id: str, body: ShortlistIn, db: DB, user: Editor, runner: Runner) -> dict:
    execution_for(db, user, execution_id)
    mine = set(db.scalars(select(CI.id).where(CI.execution_id == execution_id, CI.stage == Stage.EVALUATED)))
    if set(body.approved_ids) - mine:
        raise HTTPException(422, "Some of the selected influencers do not belong to this run.")
    if not body.approved_ids:
        raise HTTPException(422, "Select at least one influencer, or cancel the run.")
    audit.record(db, user.id, "shortlist.approved", "execution", execution_id, count=len(body.approved_ids))
    db.commit()
    act(lambda: runner.answer(execution_id, S.WAITING_SHORTLIST, {"approved_ids": body.approved_ids, "user_id": user.id}))
    return {"status": "running"}


@router.post("/{execution_id}/start-outreach", status_code=202)
def start_outreach(execution_id: str, db: DB, user: Editor, runner: Runner) -> dict:
    """Second approval gate: continue with the messages approved so far."""
    execution_for(db, user, execution_id)
    approved = db.scalar(
        select(func.count()).select_from(OutreachMessage).join(CI).where(CI.execution_id == execution_id, OutreachMessage.status == MessageStatus.APPROVED)
    )
    if not approved:
        raise HTTPException(422, "Approve at least one message first.")
    audit.record(db, user.id, "outreach.started", "execution", execution_id, approved=approved)
    db.commit()
    act(lambda: runner.answer(execution_id, S.WAITING_MESSAGES, {"user_id": user.id}))
    return {"status": "running", "approved": approved}


@router.post("/{execution_id}/close", status_code=202)
def close(execution_id: str, db: DB, user: Editor, runner: Runner) -> dict:
    execution_for(db, user, execution_id)
    act(lambda: runner.answer(execution_id, S.WAITING_RESPONSES, {"action": "close"}))
    return {"status": "running"}


@router.post("/{execution_id}/resume", status_code=202)
def resume(execution_id: str, db: DB, user: Editor, runner: Runner) -> dict:
    execution_for(db, user, execution_id)
    audit.record(db, user.id, "workflow.resumed", "execution", execution_id)
    db.commit()
    act(lambda: runner.resume(execution_id))
    return {"status": "running"}


@router.post("/{execution_id}/cancel")
def cancel(execution_id: str, db: DB, user: Editor, runner: Runner) -> dict:
    execution_for(db, user, execution_id)
    audit.record(db, user.id, "workflow.cancelled", "execution", execution_id)
    db.commit()
    act(lambda: runner.cancel(execution_id))
    return {"status": "cancelled"}


@router.post("/{execution_id}/retry-failed", status_code=202)
def retry_failed(execution_id: str, db: DB, user: Editor, runner: Runner) -> dict:
    """Start a new run with only the failed records. Successful results stay where they are."""
    e = execution_for(db, user, execution_id)
    ids = list(db.scalars(select(CI.id).where(CI.execution_id == e.id, CI.stage == Stage.FAILED)))
    if not ids:
        raise HTTPException(409, "This run has no failed records.")
    retry = WorkflowExecution(campaign_id=e.campaign_id, workflow_type=WorkflowType.EXISTING, input={"retry_ids": ids, "retry_of": e.id}, started_by=user.id)
    db.add(retry)
    audit.record(db, user.id, "workflow.retry_failed", "execution", execution_id, count=len(ids))
    db.commit()
    runner.start(retry.id)
    return {"execution_id": retry.id, "records": len(ids)}
