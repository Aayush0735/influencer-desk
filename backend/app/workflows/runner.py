"""Runs workflows in background threads. The state lives in PostgreSQL, so a restart loses nothing."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import select, update

from app.config import get_settings
from app.database.session import session_scope
from app.models import ExecutionStatus as S
from app.models import WorkflowExecution as Execution
from app.services import responses
from app.utils.time import utcnow
from app.workflows.graph import build_graph
from app.workflows.tracking import Cancelled, set_execution

log = logging.getLogger(__name__)
WAITING = {"clarification": S.WAITING_INPUT, "shortlist": S.WAITING_SHORTLIST, "messages": S.WAITING_MESSAGES, "responses": S.WAITING_RESPONSES}


class NotReady(ValueError):
    """The run is not in a state that allows this action."""


class WorkflowRunner:
    def __init__(self, database_url: str | None = None):
        s = get_settings()
        url = (database_url or s.database_url).replace("postgresql+psycopg://", "postgresql://")
        self.pool = ConnectionPool(
            url, min_size=1, max_size=s.workflow_workers + 4, open=True, kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
        )
        self.saver = PostgresSaver(self.pool)
        self.saver.setup()
        self.graph = build_graph(self.saver)
        self.executor = ThreadPoolExecutor(max_workers=s.workflow_workers, thread_name_prefix="workflow")

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.pool.close()

    def recover(self) -> int:
        """At startup, mark runs that were cut off by a crash or restart. The dashboard offers to resume them."""
        with session_scope() as db:
            return db.execute(
                update(Execution)
                .where(Execution.status.in_([S.RUNNING, S.QUEUED]))
                .values(status=S.INTERRUPTED, error="The server stopped during this run. Resume continues from the last checkpoint.")
            ).rowcount

    def start(self, execution_id: str) -> Future:
        return self._submit(execution_id, [S.QUEUED], None, first=True)

    def answer(self, execution_id: str, expected: S, payload: dict) -> Future:
        """Continue a run that waits for a person."""
        return self._submit(execution_id, [expected], Command(resume=payload))

    def resume(self, execution_id: str) -> Future:
        """Continue a failed or interrupted run from its last checkpoint."""
        return self._submit(execution_id, [S.INTERRUPTED, S.FAILED], None)

    def cancel(self, execution_id: str) -> None:
        with session_scope() as db:
            done = db.execute(
                update(Execution)
                .where(Execution.id == execution_id, Execution.status.not_in([S.COMPLETED, S.CANCELLED]))
                .values(status=S.CANCELLED, finished_at=utcnow(), current_agent=None)
            ).rowcount
        if not done:
            raise NotReady("This run has already finished.")

    def _submit(self, execution_id: str, allowed: list[S], payload, first: bool = False) -> Future:
        # The conditional update is the lock: of two simultaneous clicks, only one gets through.
        with session_scope() as db:
            values = {"status": S.RUNNING, "error": None} | ({"started_at": utcnow()} if first else {})
            claimed = db.execute(update(Execution).where(Execution.id == execution_id, Execution.status.in_(allowed)).values(**values)).rowcount
        if not claimed:
            raise NotReady("This run is not waiting for that action. Refresh the page to see its current state.")
        return self.executor.submit(self._run, execution_id, payload)

    def _run(self, execution_id: str, payload) -> None:
        config = {"configurable": {"thread_id": execution_id}, "max_concurrency": get_settings().agent_concurrency, "recursion_limit": 1000}
        try:
            while True:
                snapshot = self.graph.get_state(config)
                if payload is None and not snapshot.created_at:
                    with session_scope() as db:
                        e = db.get(Execution, execution_id)
                        payload = {"execution_id": e.id, "campaign_id": e.campaign_id, "workflow_type": e.workflow_type}
                self.graph.invoke(payload, config)
                snapshot = self.graph.get_state(config)
                if not snapshot.next:
                    set_execution(execution_id, status=S.COMPLETED, finished_at=utcnow(), current_agent=None, current_stage="completed")
                    return
                kind = next((i.value["kind"] for t in snapshot.tasks for i in t.interrupts), None)
                if kind is None:
                    raise RuntimeError(f"The run stopped at {snapshot.next} without a request for input")
                with session_scope() as db:
                    more = kind == "responses" and bool(responses.unprocessed(db, execution_id))
                    if not more:
                        db.execute(
                            update(Execution)
                            .where(Execution.id == execution_id, Execution.status == S.RUNNING)
                            .values(status=WAITING[kind], current_stage=WAITING[kind], current_agent=None)
                        )
                        return
                payload = Command(resume={"action": "process"})  # replies arrived while the run was busy
        except Cancelled:
            log.info("Run %s was cancelled", execution_id)
        except Exception as exc:
            log.exception("Run %s failed", execution_id)
            set_execution(execution_id, status=S.FAILED, error=f"{type(exc).__name__}: {str(exc)[:1000]}", current_agent=None)

    def process_responses(self, campaign_id: int) -> int:
        """Wake every waiting run of this campaign that has new replies."""
        with session_scope() as db:
            waiting = list(db.scalars(select(Execution.id).where(Execution.campaign_id == campaign_id, Execution.status == S.WAITING_RESPONSES)))
            ready = [e for e in waiting if responses.unprocessed(db, e)]
        started = 0
        for execution_id in ready:
            try:
                self.answer(execution_id, S.WAITING_RESPONSES, {"action": "process"})
                started += 1
            except NotReady:
                pass  # another request woke it first
        return started
