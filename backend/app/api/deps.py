from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Campaign, CampaignInfluencer, Client, ClientMember, Influencer, Role, User, WorkflowExecution
from app.utils.security import read_token
from app.workflows.runner import WorkflowRunner

bearer = HTTPBearer(auto_error=False)
# scope="function": the transaction commits before the response is sent, so a client that refetches sees its own change.
DB = Annotated[Session, Depends(get_db, scope="function")]


def current_user(db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    user_id = read_token(credentials.credentials) if credentials else None
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    return user


def _require(*roles: Role):
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
        return user

    return check


AnyUser = Annotated[User, Depends(current_user)]
Editor = Annotated[User, Depends(_require(Role.ADMIN, Role.MANAGER))]
Admin = Annotated[User, Depends(_require(Role.ADMIN))]


def get_runner(request: Request) -> WorkflowRunner:
    return request.app.state.runner


Runner = Annotated[WorkflowRunner, Depends(get_runner)]


# ---- Client isolation. Everything outside a user's clients answers 404, so its existence is not revealed. ----


def allowed_clients(db: Session, user: User) -> list[int] | None:
    """None means all clients (administrators)."""
    if user.role == Role.ADMIN:
        return None
    return list(db.scalars(select(ClientMember.client_id).where(ClientMember.user_id == user.id)))


def allowed_campaigns(db: Session, user: User, campaign_id: int | None = None) -> list[int] | None:
    if campaign_id is not None:
        return [campaign_for(db, user, campaign_id).id]
    clients = allowed_clients(db, user)
    return None if clients is None else list(db.scalars(select(Campaign.id).where(Campaign.client_id.in_(clients))))


def _visible(db: Session, user: User, client_id: int) -> bool:
    return user.role == Role.ADMIN or db.get(ClientMember, (client_id, user.id)) is not None


def client_for(db: Session, user: User, client_id: int) -> Client:
    client = db.get(Client, client_id)
    if not client or not _visible(db, user, client.id):
        raise HTTPException(404, "Client not found.")
    return client


def campaign_for(db: Session, user: User, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if not campaign or not _visible(db, user, campaign.client_id):
        raise HTTPException(404, "Campaign not found.")
    return campaign


def execution_for(db: Session, user: User, execution_id: str) -> WorkflowExecution:
    execution = db.get(WorkflowExecution, execution_id)
    if not execution or not _visible(db, user, execution.campaign.client_id):
        raise HTTPException(404, "Workflow run not found.")
    return execution


def influencer_for(db: Session, user: User, influencer_id: int) -> Influencer:
    influencer = db.get(Influencer, influencer_id)
    campaigns = allowed_campaigns(db, user)
    if (
        influencer
        and campaigns is not None
        and not db.scalar(select(CampaignInfluencer.id).where(CampaignInfluencer.influencer_id == influencer_id, CampaignInfluencer.campaign_id.in_(campaigns)).limit(1))
    ):
        influencer = None
    if not influencer:
        raise HTTPException(404, "Influencer not found.")
    return influencer
