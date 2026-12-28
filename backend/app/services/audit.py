from sqlalchemy.orm import Session

from app.models import AuditLog


def record(db: Session, user_id: int | None, action: str, entity: str | None = None, entity_id: object = None, **detail) -> None:
    """Never put message text or contact values in `detail`."""
    db.add(AuditLog(user_id=user_id, action=action, entity=entity, entity_id=None if entity_id is None else str(entity_id), detail=detail))
