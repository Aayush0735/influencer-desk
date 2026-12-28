"""Rules for approving, editing and sending messages. Agent 6 (Outreach Execution) lives here."""

import logging
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.messaging import problems
from app.config import get_settings
from app.database.session import session_scope
from app.integrations.errors import IntegrationError, RateLimited, TransientError
from app.integrations.outreach import OutreachProvider, build_outreach_providers
from app.models import CampaignInfluencer, OutreachEvent, OutreachMessage, Stage
from app.models import MessageStatus as M
from app.providers.registry import limiter_for
from app.schemas.agents import MessageSettings
from app.services.suppression import is_suppressed
from app.utils.retry import with_retry
from app.utils.security import body_hash
from app.utils.time import utcnow

log = logging.getLogger(__name__)
EDITABLE = {M.PENDING, M.APPROVED, M.REJECTED, M.MANUAL, M.FAILED}
SENDABLE = {M.APPROVED, M.FAILED, M.MANUAL}


class MessageRuleError(ValueError):
    """The action is not allowed. The message is shown to the user."""


def event(message: OutreachMessage, kind: str, detail: str | None = None, user_id: int | None = None, provider: str | None = None, ref: str | None = None) -> None:
    message.events.append(OutreachEvent(event_type=kind, detail=detail, user_id=user_id, provider=provider, provider_ref=ref))


def _select(db: Session, message: OutreachMessage) -> None:
    """Make this the one chosen version for its influencer."""
    if not message.selected:
        db.execute(
            update(OutreachMessage).where(OutreachMessage.campaign_influencer_id == message.campaign_influencer_id, OutreachMessage.selected).values(selected=False)
        )
        db.flush()
        message.selected = True


def edit(db: Session, message: OutreachMessage, body: str, user_id: int) -> None:
    if message.status not in EDITABLE:
        raise MessageRuleError("This message was already sent, so it cannot be edited.")
    body = body.strip()
    settings = MessageSettings(**(message.campaign_influencer.campaign.message_settings or {}))
    message.warnings = problems(body, settings)
    if body == message.body:
        return
    message.body, message.status = body, M.PENDING
    message.approved_hash = message.approved_by = message.approved_at = None
    message.engine = message.engine if message.engine.endswith("+edited") else f"{message.engine}+edited"
    event(message, "edited", "Approval reset", user_id)


def approve(db: Session, message: OutreachMessage, user_id: int) -> None:
    if message.status not in (M.PENDING, M.REJECTED):
        raise MessageRuleError(f"A message with status '{message.status}' cannot be approved.")
    if is_suppressed(db, message.campaign_influencer.influencer.username):
        raise MessageRuleError("This influencer opted out.")
    settings = MessageSettings(**(message.campaign_influencer.campaign.message_settings or {}))
    blocking = [p for p in problems(message.body, settings) if "placeholder" in p or "limit" in p or "empty" in p]
    if blocking:
        raise MessageRuleError(f"Fix this first: {'; '.join(blocking)}.")
    other = db.scalar(
        select(OutreachMessage).where(
            OutreachMessage.campaign_influencer_id == message.campaign_influencer_id,
            OutreachMessage.id != message.id,
            OutreachMessage.status.not_in([M.PENDING, M.REJECTED]),
        )
    )
    if other:
        if other.status not in (M.APPROVED, M.MANUAL):
            raise MessageRuleError("Another version was already sent to this influencer.")
        other.status, other.approved_hash = M.PENDING, None
    _select(db, message)
    message.status, message.approved_hash = M.APPROVED, body_hash(message.body)
    message.approved_by, message.approved_at = user_id, utcnow()
    event(message, "approved", user_id=user_id)


def reject(message: OutreachMessage, user_id: int, reason: str | None = None) -> None:
    if message.status not in (M.PENDING, M.APPROVED, M.MANUAL):
        raise MessageRuleError(f"A message with status '{message.status}' cannot be rejected.")
    message.status, message.approved_hash = M.REJECTED, None
    message.approved_by = message.approved_at = None
    event(message, "rejected", reason, user_id)


def record_manual_send(db: Session, message: OutreachMessage, user_id: int) -> None:
    """A person sent the approved text from the brand's own account and records it here."""
    if message.status not in (M.APPROVED, M.MANUAL, M.FAILED):
        raise MessageRuleError("Approve the message before recording it as sent.")
    if message.approved_hash != body_hash(message.body):
        raise MessageRuleError("The text changed after approval. Approve it again.")
    if is_suppressed(db, message.campaign_influencer.influencer.username):
        raise MessageRuleError("This influencer opted out.")
    _mark_sent(message, "manual", None, message.campaign_influencer.influencer.is_simulated)
    event(message, "sent_manually", user_id=user_id, provider="manual")


def _mark_sent(message: OutreachMessage, provider: str, ref: str | None, simulated: bool) -> None:
    now = utcnow()
    message.status, message.provider, message.provider_message_id = M.SENT, provider, ref
    message.sent_at, message.is_simulated, message.error = now, simulated, None
    message.next_follow_up_at = now + timedelta(days=get_settings().follow_up_days)
    message.campaign_influencer.stage = Stage.CONTACTED


def mark_follow_ups_due(db: Session) -> None:
    db.execute(update(OutreachMessage).where(OutreachMessage.status.in_([M.SENT, M.DELIVERED]), OutreachMessage.next_follow_up_at < utcnow()).values(status=M.FOLLOW_UP))


class OutreachExecutionAgent:
    """Agent 6. Sends one approved message at most once.

    The message is marked 'sending' and committed before the provider is called. If the process dies in between, the message
    stays in that state and is never resent automatically, because nobody can tell whether it went out.
    """

    name = "Outreach Execution Agent"

    def __init__(self, providers: list[OutreachProvider] | None = None):
        self.providers = providers if providers is not None else build_outreach_providers()

    def dispatch(self, message_id: int, user_id: int | None = None) -> str:
        """Returns the resulting status."""
        with session_scope() as db:
            message = db.scalar(select(OutreachMessage).where(OutreachMessage.id == message_id).with_for_update())
            if message is None:
                raise MessageRuleError("Message not found.")
            if message.status == M.SENDING:
                message.status = M.FAILED
                message.error = "Interrupted while sending. Check the conversation before trying again."
                event(message, "outcome_unknown", message.error)
                return message.status
            if message.status not in SENDABLE or not message.selected:
                raise MessageRuleError(f"A message with status '{message.status}' cannot be sent.")
            if not message.approved_hash or message.approved_hash != body_hash(message.body):
                raise MessageRuleError("The message needs approval first.")
            ci: CampaignInfluencer = message.campaign_influencer
            influencer = ci.influencer
            if is_suppressed(db, influencer.username):
                message.status = M.OPTED_OUT
                event(message, "blocked", "On the suppression list", user_id)
                return message.status
            provider, reasons = None, []
            for candidate in self.providers:
                verdict = candidate.check(influencer)
                if verdict.allowed:
                    provider = candidate
                    break
                reasons.append(verdict.reason)
            if provider is None:
                message.status, message.provider = M.MANUAL, "manual"
                event(message, "manual_required", "; ".join(reasons) or "No messaging integration is enabled", user_id)
                return message.status
            message.status, message.provider = M.SENDING, provider.name
            message.attempts += 1
            body, attempt = message.body, message.attempts
            event(message, "sending", f"Attempt {attempt}", user_id, provider.name)

        error, result = None, None

        def send():
            if not provider.simulated:
                limiter_for(f"outreach:{provider.name}").acquire()
            return provider.send(influencer, body, attempt)

        try:
            # Only a rate-limit refusal is safe to repeat. After a timeout the message may already be out.
            result = with_retry(send, retry_on=RateLimited)
        except TransientError as exc:
            unclear = not isinstance(exc, RateLimited)
            error = f"{exc}. The outcome is unknown; check the conversation before trying again." if unclear else str(exc)
        except IntegrationError as exc:
            error = str(exc)
        except Exception as exc:  # a provider bug must not leave the message stuck in 'sending'
            log.exception("Outreach provider failed")
            error = f"Unexpected provider error: {type(exc).__name__}"

        with session_scope() as db:
            message = db.get(OutreachMessage, message_id)
            if error:
                message.status, message.error = M.FAILED, error[:1000]
                event(message, "failed", error[:1000], user_id, provider.name)
            else:
                _mark_sent(message, provider.name, result.provider_message_id, provider.simulated)
                event(message, "sent", None, user_id, provider.name, result.provider_message_id)
            return message.status
