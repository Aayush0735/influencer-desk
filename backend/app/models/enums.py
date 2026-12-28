from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    VIEWER = "viewer"


class WorkflowType(StrEnum):
    EXISTING = "existing_database"
    DISCOVERY = "discovery"


class ExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_INPUT = "waiting_clarification"
    WAITING_SHORTLIST = "waiting_shortlist_approval"
    WAITING_MESSAGES = "waiting_message_approval"
    WAITING_RESPONSES = "waiting_responses"
    INTERRUPTED = "interrupted"
    FAILED = "failed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Stage(StrEnum):
    """Where one influencer is in one campaign."""

    IMPORTED = "imported"
    DISCOVERED = "discovered"
    ENRICHED = "enriched"
    EVALUATED = "evaluated"
    SHORTLISTED = "shortlisted"
    NOT_SELECTED = "not_selected"
    MESSAGE_READY = "message_ready"
    CONTACTED = "contacted"
    RESPONDED = "responded"
    FAILED = "failed"


class MessageStatus(StrEnum):
    PENDING = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    MANUAL = "manual_required"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    REPLIED = "replied"
    FOLLOW_UP = "follow_up_required"
    OPTED_OUT = "opted_out"


CONTACTED_STATUSES = (
    MessageStatus.SENT,
    MessageStatus.DELIVERED,
    MessageStatus.REPLIED,
    MessageStatus.FOLLOW_UP,
)


class ResponseCategory(StrEnum):
    INTERESTED = "Interested"
    NOT_INTERESTED = "Not Interested"
    MORE_INFO = "Requesting More Information"
    SHARED_PHONE = "Shared Phone Number"
    SHARED_EMAIL = "Shared Email"
    NEGOTIATING = "Negotiating Pricing"
    FOLLOW_UP = "Follow-up Required"
    NO_RESPONSE = "No Response"
    OPTED_OUT = "Opted Out"


class ContactProvenance(StrEnum):
    PROVIDED = "provided"  # the influencer wrote it to us
    PUBLIC = "publicly_listed"  # shown on the profile as a business contact
    AGENCY = "agency_supplied"  # came in the agency's own file
