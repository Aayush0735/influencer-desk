from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from app.api.deps import DB, AnyUser, allowed_campaigns
from app.models import Campaign, Influencer, MessageStatus, OutreachEvent, OutreachMessage, WorkflowExecution
from app.models import CampaignInfluencer as CI
from app.models import ExecutionStatus as S
from app.services import audit, metrics, reports
from app.services.messages import mark_follow_ups_due

router = APIRouter(tags=["insights"])
NEEDS_PERSON = [S.WAITING_INPUT, S.WAITING_SHORTLIST, S.WAITING_MESSAGES, S.INTERRUPTED, S.FAILED]


@router.get("/dashboard")
def dashboard(db: DB, user: AnyUser, campaign_id: int | None = None) -> dict:
    mark_follow_ups_due(db)
    ids = allowed_campaigns(db, user, campaign_id)

    def mine(query, column=CI.campaign_id):
        return query if ids is None else query.where(column.in_(ids))

    attention = db.scalars(
        mine(
            select(WorkflowExecution).where(WorkflowExecution.status.in_(NEEDS_PERSON)).order_by(WorkflowExecution.updated_at.desc()).limit(8),
            WorkflowExecution.campaign_id,
        )
    )
    events = db.execute(
        mine(
            select(OutreachEvent, Influencer.username, Influencer.id)
            .join(OutreachMessage, OutreachMessage.id == OutreachEvent.message_id)
            .join(CI)
            .join(Influencer)
            .where(OutreachEvent.event_type.not_in(["generated", "sending"]))
            .order_by(OutreachEvent.id.desc())
            .limit(12)
        )
    )
    recommendations = dict(db.execute(mine(select(CI.recommendation, func.count()).where(CI.recommendation.is_not(None)).group_by(CI.recommendation))).all())
    follow_ups = db.scalar(mine(select(func.count()).select_from(OutreachMessage).join(CI).where(OutreachMessage.status == MessageStatus.FOLLOW_UP)))
    simulated = db.scalar(mine(select(func.count()).select_from(CI).join(Influencer).where(Influencer.is_simulated)))
    return {
        "funnel": metrics.funnel(db, ids),
        "responses": metrics.response_breakdown(db, ids),
        "recommendations": recommendations,
        "follow_ups_due": follow_ups,
        "simulated_records": simulated,
        "attention": [{"id": e.id, "campaign_id": e.campaign_id, "campaign_name": e.campaign.name, "status": e.status} for e in attention],
        "activity": [{"at": e.created_at, "kind": e.event_type, "detail": e.detail, "username": name, "influencer_id": iid} for e, name, iid in events],
    }


@router.get("/reports")
def list_reports(_: AnyUser) -> list[dict]:
    return [{"id": k, "title": v} for k, v in reports.REPORTS.items()]


@router.get("/reports/{kind}")
def report(kind: str, db: DB, user: AnyUser, campaign_id: int | None = None, format: Literal["json", "csv", "xlsx"] = "json"):
    if kind not in reports.REPORTS:
        raise HTTPException(404, "Report not found.")
    ids = allowed_campaigns(db, user, campaign_id)
    export = format != "json"
    result = reports.build(db, kind, ids, reveal_contacts=export and user.role != "viewer")
    if not export:
        return {"title": result.title, "columns": result.columns, "rows": result.rows[:200], "total": len(result.rows)}
    audit.record(db, user.id, "report.exported", "report", kind, campaign_id=campaign_id, format=format, rows=len(result.rows))
    scope = db.get(Campaign, campaign_id).name if campaign_id else "All campaigns available to the user"
    name = f"{kind}-report{f'-campaign-{campaign_id}' if campaign_id else ''}.{format}"
    content, media = (
        (reports.to_csv(result), "text/csv; charset=utf-8")
        if format == "csv"
        else (reports.to_xlsx(result, scope), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    )
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
