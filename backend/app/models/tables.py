import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base

TS = DateTime(timezone=True)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class User(Base, Timestamped):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (CheckConstraint("role in ('admin','manager','viewer')", name="ck_users_role"),)


class Client(Base, Timestamped):
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    industry: Mapped[str | None] = mapped_column(String(200))
    brand_voice: Mapped[str | None] = mapped_column(Text)


class ClientMember(Base):
    """Which non-admin users may see a client's campaigns and people."""

    __tablename__ = "client_members"
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class Campaign(Base, Timestamped):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    brief: Mapped[str] = mapped_column(Text, default="")
    requirements: Mapped[dict] = mapped_column(JSONB, default=dict)
    form_filters: Mapped[dict] = mapped_column(JSONB, default=dict)
    scoring_weights: Mapped[dict] = mapped_column(JSONB, default=dict)
    message_settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    client: Mapped[Client] = relationship()
    __table_args__ = (UniqueConstraint("client_id", "name", name="uq_campaign_client_name"),)


class Influencer(Base, Timestamped):
    __tablename__ = "influencers"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(30), default="instagram")
    username: Mapped[str] = mapped_column(String(30))
    profile_url: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(255))
    bio: Mapped[str | None] = mapped_column(Text)
    niche: Mapped[list] = mapped_column(JSONB, default=list)
    captions: Mapped[list] = mapped_column(JSONB, default=list)
    city: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    languages: Mapped[list] = mapped_column(JSONB, default=list)
    audience: Mapped[dict | None] = mapped_column(JSONB)
    rate_min: Mapped[int | None] = mapped_column(Integer)
    rate_currency: Mapped[str | None] = mapped_column(String(3))
    followers: Mapped[int | None] = mapped_column(BigInteger)
    following: Mapped[int | None] = mapped_column(BigInteger)
    posts_count: Mapped[int | None] = mapped_column(Integer)
    engagement_rate: Mapped[float | None] = mapped_column(Float)
    ig_scoped_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(TS)
    # Which provider supplied each field, e.g. {"followers": "csv", "bio": "meta_graph_api"}
    field_sources: Mapped[dict] = mapped_column(JSONB, default=dict)
    source: Mapped[str] = mapped_column(String(60), default="csv")
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    data_retrieved_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (
        UniqueConstraint("platform", "username", name="uq_influencer_platform_username"),
        CheckConstraint("username = lower(username)", name="ck_influencer_username_lower"),
        Index("ix_influencers_followers", "followers"),
        Index("ix_influencers_niche", "niche", postgresql_using="gin"),
    )


class InfluencerMetric(Base):
    """Append-only metric snapshots, so trends and data age stay visible."""

    __tablename__ = "influencer_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    influencer_id: Mapped[int] = mapped_column(ForeignKey("influencers.id", ondelete="CASCADE"), index=True)
    followers: Mapped[int | None] = mapped_column(BigInteger)
    following: Mapped[int | None] = mapped_column(BigInteger)
    posts_count: Mapped[int | None] = mapped_column(Integer)
    engagement_rate: Mapped[float | None] = mapped_column(Float)
    avg_likes: Mapped[float | None] = mapped_column(Float)
    avg_comments: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(60))
    retrieved_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class InfluencerSource(Base):
    __tablename__ = "influencer_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    influencer_id: Mapped[int] = mapped_column(ForeignKey("influencers.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(60))
    reference: Mapped[str | None] = mapped_column(String(255))
    # What this provider supplied, field by field. CSVDataProvider reads its own rows back from here.
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    retrieved_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (UniqueConstraint("influencer_id", "provider", name="uq_source_influencer_provider"),)


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    columns: Mapped[list] = mapped_column(JSONB)
    rows: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class WorkflowExecution(Base, Timestamped):
    __tablename__ = "workflow_executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    workflow_type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(40), default="queued", index=True)
    current_stage: Mapped[str | None] = mapped_column(String(60))
    current_agent: Mapped[str | None] = mapped_column(String(80))
    total_records: Mapped[int] = mapped_column(Integer, default=0)
    stage_total: Mapped[int] = mapped_column(Integer, default=0)
    stage_processed: Mapped[int] = mapped_column(Integer, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    input: Mapped[dict] = mapped_column(JSONB, default=dict)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    campaign: Mapped[Campaign] = relationship()


class CampaignInfluencer(Base, Timestamped):
    __tablename__ = "campaign_influencers"
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    influencer_id: Mapped[int] = mapped_column(ForeignKey("influencers.id", ondelete="CASCADE"), index=True)
    execution_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_executions.id", ondelete="SET NULL"), index=True)
    origin: Mapped[str] = mapped_column(String(20), default="upload")  # upload | discovery
    stage: Mapped[str] = mapped_column(String(30), default="imported", index=True)
    overall_score: Mapped[float | None] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)
    scores: Mapped[dict] = mapped_column(JSONB, default=dict)
    recommendation: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
    missing_fields: Mapped[list] = mapped_column(JSONB, default=list)
    flags: Mapped[list] = mapped_column(JSONB, default=list)
    analysis_engine: Mapped[str | None] = mapped_column(String(60))
    rank: Mapped[int | None] = mapped_column(Integer)
    suggested: Mapped[bool] = mapped_column(Boolean, default=False)  # the agent's proposal
    # Null until a person decides (discovery) or the list is accepted as uploaded.
    shortlisted: Mapped[bool | None] = mapped_column(Boolean)
    failed_stage: Mapped[str | None] = mapped_column(String(60))
    error: Mapped[str | None] = mapped_column(Text)
    influencer: Mapped[Influencer] = relationship()
    campaign: Mapped[Campaign] = relationship()
    __table_args__ = (UniqueConstraint("campaign_id", "influencer_id", name="uq_campaign_influencer"),)


class OutreachMessage(Base, Timestamped):
    __tablename__ = "outreach_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_influencer_id: Mapped[int] = mapped_column(ForeignKey("campaign_influencers.id", ondelete="CASCADE"), index=True)
    variant: Mapped[int] = mapped_column(Integer, default=1)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = mapped_column(Text)
    tone: Mapped[str | None] = mapped_column(String(30))
    language: Mapped[str | None] = mapped_column(String(30))
    engine: Mapped[str] = mapped_column(String(60), default="rules-v1")
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(30), default="pending_approval", index=True)
    # SHA-256 of the body that was approved. Sending is refused when the body no longer matches.
    approved_hash: Mapped[str | None] = mapped_column(String(64))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(TS)
    provider: Mapped[str | None] = mapped_column(String(40))
    provider_message_id: Mapped[str | None] = mapped_column(String(255))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(TS)
    next_follow_up_at: Mapped[datetime | None] = mapped_column(TS)
    error: Mapped[str | None] = mapped_column(Text)
    campaign_influencer: Mapped[CampaignInfluencer] = relationship()
    events: Mapped[list["OutreachEvent"]] = relationship(order_by="OutreachEvent.id", cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("campaign_influencer_id", "variant", name="uq_message_variant"),
        # At most one chosen message per influencer per campaign: the database itself blocks duplicates.
        Index("uq_message_selected", "campaign_influencer_id", unique=True, postgresql_where="selected"),
    )


class OutreachEvent(Base):
    __tablename__ = "outreach_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("outreach_messages.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str | None] = mapped_column(String(40))
    provider_ref: Mapped[str | None] = mapped_column(String(255))
    detail: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class InfluencerResponse(Base):
    __tablename__ = "influencer_responses"
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_influencer_id: Mapped[int] = mapped_column(ForeignKey("campaign_influencers.id", ondelete="CASCADE"), index=True)
    body: Mapped[str | None] = mapped_column(Text)  # null after retention purge
    source: Mapped[str] = mapped_column(String(40))
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True)
    category: Mapped[str | None] = mapped_column(String(40), index=True)
    summary: Mapped[str | None] = mapped_column(Text)
    engine: Mapped[str | None] = mapped_column(String(60))
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(TS)
    campaign_influencer: Mapped[CampaignInfluencer] = relationship()


class ContactDetail(Base, Timestamped):
    """Values are encrypted; value_hash (keyed) allows duplicate detection without decrypting."""

    __tablename__ = "contact_details"
    id: Mapped[int] = mapped_column(primary_key=True)
    influencer_id: Mapped[int] = mapped_column(ForeignKey("influencers.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    response_id: Mapped[int | None] = mapped_column(ForeignKey("influencer_responses.id", ondelete="SET NULL"))
    contact_type: Mapped[str] = mapped_column(String(10))
    value_encrypted: Mapped[str] = mapped_column(Text)
    value_hash: Mapped[str] = mapped_column(String(64), index=True)
    provenance: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(120))
    validation_status: Mapped[str] = mapped_column(String(20), default="unchecked")
    flags: Mapped[list] = mapped_column(JSONB, default=list)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    verified_at: Mapped[datetime | None] = mapped_column(TS)
    influencer: Mapped[Influencer] = relationship()
    __table_args__ = (
        UniqueConstraint("influencer_id", "campaign_id", "contact_type", "value_hash", name="uq_contact"),
        CheckConstraint("contact_type in ('phone','email')", name="ck_contact_type"),
    )


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id", ondelete="CASCADE"), index=True)
    approval_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    requested_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(TS)


class AgentExecutionLog(Base):
    __tablename__ = "agent_execution_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(80))
    stage: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))
    records_processed: Mapped[int] = mapped_column(Integer, default=0)
    records_succeeded: Mapped[int] = mapped_column(Integer, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    engine: Mapped[str | None] = mapped_column(String(60))
    message: Mapped[str | None] = mapped_column(Text)
    errors: Mapped[list] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class Suppression(Base):
    __tablename__ = "suppression_list"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(30), default="instagram")
    username: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(60))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (UniqueConstraint("platform", "username", name="uq_suppression"),)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), index=True)
