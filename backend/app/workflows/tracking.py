"""Execution progress and agent logs, written so the dashboard can follow a run live."""

from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy import func, select, update

from app.database.session import session_scope
from app.models import AgentExecutionLog as Log
from app.models import ExecutionStatus
from app.models import WorkflowExecution as Execution
from app.utils.time import utcnow


class Cancelled(Exception):
    """The user cancelled the run."""


def check_cancelled(execution_id: str) -> None:
    with session_scope() as db:
        if db.scalar(select(Execution.status).where(Execution.id == execution_id)) == ExecutionStatus.CANCELLED:
            raise Cancelled


def start_step(execution_id: str, agent: str, stage: str, total: int = 0, engine: str | None = None) -> int:
    check_cancelled(execution_id)
    with session_scope() as db:
        db.execute(update(Execution).where(Execution.id == execution_id).values(current_stage=stage, current_agent=agent, stage_total=total, stage_processed=0))
        # A step that runs again after a crash replaces its unfinished log entry.
        db.execute(
            update(Log)
            .where(Log.execution_id == execution_id, Log.stage == stage, Log.status == "running")
            .values(status="interrupted", message="Stopped before finishing; run again after resume")
        )
        log = Log(execution_id=execution_id, agent=agent, stage=stage, status="running", engine=engine)
        db.add(log)
        db.flush()
        return log.id


def progress(execution_id: str, log_id: int, succeeded: int = 0, failed: int = 0, retries: int = 0, errors: list | None = None) -> None:
    """Atomic increments: parallel batches report here at the same time."""
    succeeded, failed = int(succeeded), int(failed)
    done = succeeded + failed
    with session_scope() as db:
        db.execute(
            update(Execution).where(Execution.id == execution_id).values(stage_processed=Execution.stage_processed + done, retry_count=Execution.retry_count + retries)
        )
        db.execute(
            update(Log)
            .where(Log.id == log_id)
            .values(
                records_processed=Log.records_processed + done,
                records_succeeded=Log.records_succeeded + succeeded,
                records_failed=Log.records_failed + failed,
                retry_count=Log.retry_count + retries,
                **({"errors": Log.errors.op("||")(errors[:50])} if errors else {}),
            )
        )


def finish_step(log_id: int, message: str | None = None, engine: str | None = None, status: str | None = None) -> None:
    with session_scope() as db:
        log = db.get(Log, log_id)
        elapsed = db.scalar(select(func.extract("epoch", func.clock_timestamp() - Log.started_at)).where(Log.id == log_id))
        log.duration_ms = int(float(elapsed or 0) * 1000)
        log.status = status or ("partial" if log.records_failed else "succeeded")
        log.message = message or log.message
        log.engine = engine or log.engine


@dataclass
class Step:
    log_id: int
    execution_id: str
    message: str | None = None
    engine: str | None = None
    extra: dict = field(default_factory=dict)

    def progress(self, **kwargs) -> None:
        progress(self.execution_id, self.log_id, **kwargs)


@contextmanager
def step(execution_id: str, agent: str, stage: str, total: int = 0):
    """For steps that run as a single node."""
    current = Step(start_step(execution_id, agent, stage, total), execution_id)
    try:
        yield current
    except Exception as exc:
        finish_step(current.log_id, f"{type(exc).__name__}: {str(exc)[:500]}", current.engine, "failed")
        raise
    finish_step(current.log_id, current.message, current.engine)


def set_execution(execution_id: str, **values) -> None:
    with session_scope() as db:
        db.execute(update(Execution).where(Execution.id == execution_id).values(updated_at=utcnow(), **values))


__all__ = ["Cancelled", "Step", "check_cancelled", "finish_step", "progress", "set_execution", "start_step", "step"]
