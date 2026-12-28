"""Graph nodes. Each one runs an agent, saves the result in one transaction per record, and returns a small state update.

Every node may run more than once (retry, crash, resume), so each one skips work that is already done.
"""

import logging

from langgraph.types import Send, interrupt
from sqlalchemy import func, select, update

from app.agents.campaign_understanding import CampaignUnderstandingAgent
from app.agents.contact_verification import ContactVerificationAgent
from app.agents.discovery import InfluencerDiscoveryAgent
from app.agents.enrichment import ProfileEnrichmentAgent
from app.agents.evaluation import InfluencerEvaluationAgent
from app.agents.messaging import MessageGenerationAgent
from app.agents.response_analysis import ResponseAnalysisAgent
from app.config import get_settings
from app.database.session import session_scope
from app.integrations.errors import IntegrationError, NotConfigured, ProfileNotFound
from app.models import (
    AgentExecutionLog,
    Approval,
    Campaign,
    ContactProvenance,
    Influencer,
    InfluencerResponse,
    MessageStatus,
    OutreachMessage,
    Stage,
    Upload,
    WorkflowType,
)
from app.models import CampaignInfluencer as CI
from app.models import WorkflowExecution as Execution
from app.providers.registry import build_providers
from app.schemas.agents import CampaignRequirements, MessageSettings, ScoringWeights
from app.services import crm, llm, metrics
from app.services import responses as response_service
from app.services.imports import validate_rows
from app.services.messages import MessageRuleError, OutreachExecutionAgent, event, mark_follow_ups_due
from app.services.suppression import suppressed_among
from app.utils.security import decrypt, encrypt
from app.utils.time import utcnow
from app.workflows.state import BatchInput, WorkflowState
from app.workflows.tracking import check_cancelled, finish_step, progress, start_step, step

log = logging.getLogger(__name__)
CRM = "CRM and Reporting Agent"
GOOD = ("Highly Recommended", "Recommended")
providers_for_run = build_providers  # tests replace this


def requirements(state: WorkflowState | BatchInput) -> CampaignRequirements:
    return CampaignRequirements(**(state.get("campaign_requirements") or {}))


# ---------------------------------------------------------------- entry points


def route_start(state: WorkflowState) -> str:
    return "campaign_understanding" if state["workflow_type"] == WorkflowType.DISCOVERY else "input_validation"


def input_validation(state: WorkflowState) -> dict:
    """Workflow A: check uploaded rows, or reload the failed records of an earlier run."""
    with step(state["execution_id"], "Input Validation", "input_validation") as s, session_scope() as db:
        execution = db.get(Execution, state["execution_id"])
        campaign = db.get(Campaign, state["campaign_id"])
        if execution.input.get("retry_ids"):
            names = list(db.scalars(select(Influencer.username).join(CI).where(CI.id.in_(execution.input["retry_ids"]))))
            report = {"uploaded": len(names), "valid": len(names), "invalid": 0, "duplicates": 0}
        else:
            upload = db.get(Upload, execution.input["upload_id"])
            result = validate_rows(upload.columns, upload.rows, execution.input["mapping"])
            names = [r["username"] for r in result["valid"]]
            report = {"uploaded": result["total"], "valid": len(names), "invalid": len(result["invalid"]), "duplicates": len(result["duplicates"])}
            ids = crm.ensure_influencers(db, names, "csv")
            _save_uploaded_fields(db, campaign.id, ids, result["valid"])
            upload.rows = []  # the file may hold personal data; its accepted values are stored now
            execution.input = {**execution.input, "usernames": names, "report": report}
        s.message = f"{report['valid']} valid, {report['invalid']} invalid, {report['duplicates']} duplicates"
        s.progress(succeeded=report["valid"], failed=report["invalid"])
        # An uploaded list may have no campaign brief yet; use whatever filters the form supplied.
        req = campaign.requirements or CampaignUnderstandingAgent().run(campaign.name, campaign.brief, campaign.form_filters).value.model_dump()
        campaign.requirements = req
    return {"influencer_records": names, "campaign_requirements": req, "execution_summary": {"import": report}}


def _save_uploaded_fields(db, campaign_id: int, ids: dict[str, int], rows: list[dict]) -> None:
    checker = ContactVerificationAgent()
    for row in rows:
        data = dict(row["data"])
        for key, check in (("business_email", checker.email), ("business_phone", checker.phone)):
            if raw := data.pop(key, None):
                crm.save_contact(db, ids[row["username"]], campaign_id, check(raw), ContactProvenance.AGENCY, "Agency upload")
        if data:
            crm.save_source(db, ids[row["username"]], "csv", data)


def campaign_understanding(state: WorkflowState) -> dict:
    agent = CampaignUnderstandingAgent()
    with step(state["execution_id"], agent.name, "campaign_understanding", 1) as s:
        with session_scope() as db:
            campaign = db.get(Campaign, state["campaign_id"])
            name, brief, form = campaign.name, campaign.brief, campaign.form_filters
        result = agent.run(name, brief, form)
        with session_scope() as db:
            db.get(Campaign, state["campaign_id"]).requirements = result.value.model_dump()
        s.engine, s.message = (
            result.engine,
            result.note or (f"Missing: {', '.join(result.value.missing_required)}" if result.value.missing_required else "Brief converted to search criteria"),
        )
        s.progress(succeeded=1)
    return {"campaign_requirements": result.value.model_dump()}


def route_understanding(state: WorkflowState) -> str:
    return "clarification" if requirements(state).missing_required else "influencer_discovery"


def clarification(state: WorkflowState) -> dict:
    """Pause until the team answers. The API saves the answers on the campaign before it resumes the run."""
    req = requirements(state)
    interrupt({"kind": "clarification", "questions": req.questions, "missing": req.missing_required})
    return {"approval_status": {"clarification": "answered"}}


def influencer_discovery(state: WorkflowState) -> dict:
    agent, req = InfluencerDiscoveryAgent(), requirements(state)
    with step(state["execution_id"], agent.name, "influencer_discovery") as s:
        with session_scope() as db:
            execution = db.get(Execution, state["execution_id"])
            target = execution.input.get("target", 200)
            known = set(
                db.scalars(select(Influencer.username).join(CI).where(CI.campaign_id == state["campaign_id"], CI.execution_id.is_distinct_from(state["execution_id"])))
            )
        found = agent.run(req, providers_for_run(), target, known)
        with session_scope() as db:
            by_source: dict[str, list[str]] = {}
            for username, provider in found.found.items():
                by_source.setdefault(provider, []).append(username)
            for provider, names in by_source.items():
                crm.ensure_influencers(db, names, provider)
        s.engine = found.engine
        s.message = "; ".join([f"{len(found.found)} profiles found on {found.pages} pages", f"{found.duplicates} already known", *found.notes])
        s.progress(succeeded=len(found.found), failed=len(found.errors), retries=found.retries, errors=found.errors)
    results = {"found": len(found.found), "already_known": found.duplicates, "sources": {k: len(v) for k, v in by_source.items()}, "notes": found.notes}
    return {"influencer_records": list(found.found), "discovery_results": results, "errors": found.errors, "execution_summary": {"discovery": results}}


# ---------------------------------------------------------------- shared pipeline


def duplicate_detection(state: WorkflowState) -> dict:
    """Link each person to the campaign once, before any provider is asked about them. Leaves out people who opted out."""
    execution_id, names = state["execution_id"], state.get("influencer_records") or []
    origin = "discovery" if state["workflow_type"] == WorkflowType.DISCOVERY else "upload"
    with step(execution_id, "Duplicate Detection", "duplicate_detection", len(names)) as s, session_scope() as db:
        execution = db.get(Execution, execution_id)
        blocked = suppressed_among(db, names)
        wanted = [n for n in names if n not in blocked]
        ids = crm.ensure_influencers(db, wanted, origin)
        if execution.input.get("retry_ids"):
            db.execute(
                update(CI)
                .where(CI.id.in_(execution.input["retry_ids"]), CI.stage == Stage.FAILED)
                .values(execution_id=execution_id, stage=Stage.IMPORTED, error=None, failed_stage=None)
            )
        crm.link_to_campaign(db, state["campaign_id"], ids.values(), execution_id, origin)
        mine = db.scalar(select(func.count()).select_from(CI).where(CI.execution_id == execution_id))
        execution.total_records = mine
        already = len(wanted) - mine
        s.message = f"{mine} new to this campaign, {already} already in it, {len(blocked)} opted out"
        s.progress(succeeded=len(names))
    summary = {**(state.get("execution_summary") or {}), "accepted": mine, "already_in_campaign": already, "suppressed": len(blocked)}
    return {"execution_summary": summary}


def _batches(state: WorkflowState, node: str, ids: list[int], log_id: int, after: str) -> list[Send] | str:
    if not ids:
        return after
    size = get_settings().batch_size
    base = {k: state.get(k) for k in ("execution_id", "campaign_id", "campaign_requirements")}
    return [Send(node, BatchInput(**base, ids=ids[i : i + size], log_id=log_id)) for i in range(0, len(ids), size)]


def _fan_out(stage: str, agent: str, batch_node: str, after: str, pending):
    """Conditional edge that opens a log entry and starts one parallel task per batch."""

    def route(state: WorkflowState):
        with session_scope() as db:
            ids = list(db.scalars(pending(state["execution_id"]).order_by(CI.id)))
        return _batches(state, batch_node, ids, start_step(state["execution_id"], agent, stage, len(ids)), after)

    return route


def _finish(stage: str):
    """Closes the log entry once every batch of the stage is done."""

    def node(state: WorkflowState) -> dict:
        with session_scope() as db:
            log_id = db.scalar(
                select(AgentExecutionLog.id)
                .where(AgentExecutionLog.execution_id == state["execution_id"], AgentExecutionLog.stage == stage, AgentExecutionLog.status == "running")
                .order_by(AgentExecutionLog.id.desc())
            )
        if log_id:
            finish_step(log_id, engine=llm.engine_name() if stage != "profile_enrichment" else None)
        return {}

    return node


def _record_failure(ci_id: int, stage: str, exc: Exception) -> dict:
    code = getattr(exc, "code", type(exc).__name__)
    with session_scope() as db:
        ci = db.get(CI, ci_id)
        ci.stage, ci.failed_stage, ci.error = Stage.FAILED, stage, f"{code}: {str(exc)[:400]}"
        return {"id": ci_id, "username": ci.influencer.username, "stage": stage, "code": code, "error": str(exc)[:300]}


def _run_batch(batch: BatchInput, stage: str, work) -> tuple[list[int], list[dict]]:
    """Run `work` for each record. One bad record never affects the others: each has its own transaction."""
    done, errors = [], []
    for ci_id in batch["ids"]:
        check_cancelled(batch["execution_id"])
        retries, error = 0, None
        try:
            retries = work(ci_id) or 0
            done.append(ci_id)
        except Exception as exc:
            if not isinstance(exc, IntegrationError):
                log.exception("%s failed for record %s", stage, ci_id)
            error = _record_failure(ci_id, stage, exc)
            errors.append(error)
        progress(batch["execution_id"], batch["log_id"], succeeded=not error, failed=bool(error), retries=retries, errors=[error] if error else None)
    return done, errors


to_enrich = _fan_out(
    "profile_enrichment",
    ProfileEnrichmentAgent.name,
    "enrich_batch",
    "enrichment_done",
    lambda e: select(CI.id).where(CI.execution_id == e, CI.stage.in_([Stage.IMPORTED, Stage.DISCOVERED])),
)


def enrich_batch(batch: BatchInput) -> dict:
    agent, providers, checker = ProfileEnrichmentAgent(), providers_for_run(), ContactVerificationAgent()

    def work(ci_id: int) -> int:
        with session_scope() as db:
            person = db.get(CI, ci_id).influencer
            username, fetched = person.username, person.data_retrieved_at
        age = (utcnow() - fetched).total_seconds() / 3600 if fetched else None
        merged = None
        if age is None or age >= get_settings().profile_cache_hours:
            try:
                merged, _ = agent.run(username, providers)
            except (ProfileNotFound, NotConfigured) as exc:
                # Not an error: nobody may legitimately know this profile. The fields stay empty and the person stays in the run.
                with session_scope() as db:
                    ci = db.get(CI, ci_id)
                    ci.stage, ci.error = Stage.ENRICHED, f"No profile data: {exc}"
                    ci.influencer.verification_status = "unavailable"
                    ci.influencer.is_simulated = ci.influencer.is_simulated or any(p.simulated and p.knows(username) for p in providers)
                return 0
        with session_scope() as db:
            ci = db.get(CI, ci_id)
            person = db.scalar(select(Influencer).where(Influencer.id == ci.influencer_id).with_for_update())
            if merged:
                crm.save_profile(db, person, merged, agent.verification_status(merged))
                for key, check in (("business_email", checker.email), ("business_phone", checker.phone)):
                    if raw := merged.values.get(key):
                        crm.save_contact(db, person.id, ci.campaign_id, check(raw), ContactProvenance.PUBLIC, f"Profile via {merged.sources[key]}")
            ci.stage, ci.error = Stage.ENRICHED, None
        return merged.retries if merged else 0

    done, errors = _run_batch(batch, "profile_enrichment", work)
    return {"enriched_profiles": done, "errors": errors}


to_evaluate = _fan_out(
    "influencer_evaluation",
    InfluencerEvaluationAgent.name,
    "evaluate_batch",
    "evaluation_done",
    lambda e: select(CI.id).where(CI.execution_id == e, CI.stage == Stage.ENRICHED),
)


def evaluate_batch(batch: BatchInput) -> dict:
    agent, req, scores = InfluencerEvaluationAgent(), requirements(batch), {}
    with session_scope() as db:
        weights = ScoringWeights(**(db.get(Campaign, batch["campaign_id"]).scoring_weights or {}))

    def work(ci_id: int) -> None:
        with session_scope() as db:
            profile = crm.profile_dict(db.get(CI, ci_id).influencer)
        result = agent.run(profile, req, weights)
        with session_scope() as db:
            save_evaluation(db.get(CI, ci_id), result)
        scores[str(ci_id)] = result.overall_score

    _, errors = _run_batch(batch, "influencer_evaluation", work)
    return {"evaluation_scores": scores, "errors": errors}


def save_evaluation(ci: CI, result) -> None:
    ci.overall_score, ci.confidence = result.overall_score, result.confidence
    ci.scores = {k: v.model_dump() for k, v in result.components.items()}
    ci.recommendation, ci.reason, ci.analysis_engine = result.recommendation, result.reason, result.engine
    ci.missing_fields = result.missing_fields
    ci.flags = result.flags + [f"Outside the brief: {f}" for f in result.filter_failures]
    if ci.stage == Stage.ENRICHED:
        ci.stage = Stage.EVALUATED


def ranking(state: WorkflowState) -> dict:
    """Rank everyone, then propose a shortlist (discovery) or accept the uploaded list as it is (existing database)."""
    execution_id, discovery = state["execution_id"], state["workflow_type"] == WorkflowType.DISCOVERY
    with step(execution_id, "Ranking and Shortlist", "ranking") as s, session_scope() as db:
        size = db.get(Execution, execution_id).input.get("shortlist_size", 25)
        people = list(db.scalars(select(CI).where(CI.execution_id == execution_id, CI.stage == Stage.EVALUATED)))
        people.sort(key=lambda c: (c.recommendation == "Outside Requirements", c.overall_score is None, -(c.overall_score or 0), -(c.confidence or 0), c.id))
        good = 0
        for position, ci in enumerate(people, start=1):
            ci.rank = position
            if discovery:
                ci.suggested = ci.recommendation in GOOD and good < size
                good += ci.suggested
            else:
                ci.suggested, ci.shortlisted, ci.stage = True, True, Stage.SHORTLISTED
        s.message = f"{good} of {len(people)} proposed for the shortlist" if discovery else f"{len(people)} ranked"
        s.progress(succeeded=len(people))
        chosen = [c.id for c in people if c.suggested]
        if discovery and people:
            _request_approval(db, execution_id, "shortlist", {"proposed": len(chosen), "candidates": len(people)})
    return {"approved_shortlist": [] if discovery else chosen, "next_action": "review" if people else "empty"}


def route_ranking(state: WorkflowState) -> str:
    if state["next_action"] == "empty":
        return "final_report"
    return "shortlist_approval" if state["workflow_type"] == WorkflowType.DISCOVERY else "start_messages"


def _request_approval(db, execution_id: str, kind: str, detail: dict) -> None:
    exists = db.scalar(select(Approval.id).where(Approval.execution_id == execution_id, Approval.approval_type == kind))
    if not exists:
        db.add(Approval(execution_id=execution_id, approval_type=kind, detail=detail))


def _decide(db, execution_id: str, kind: str, user_id: int | None, detail: dict) -> None:
    db.execute(
        update(Approval)
        .where(Approval.execution_id == execution_id, Approval.approval_type == kind, Approval.status == "pending")
        .values(status="approved", decided_by=user_id, decided_at=utcnow(), detail=detail)
    )


def shortlist_approval(state: WorkflowState) -> dict:
    decision = interrupt({"kind": "shortlist"})
    with session_scope() as db:
        people = list(db.scalars(select(CI).where(CI.execution_id == state["execution_id"], CI.stage == Stage.EVALUATED)))
        wanted = set(decision["approved_ids"])
        chosen = []
        for ci in people:
            ci.shortlisted = ci.id in wanted
            ci.stage = Stage.SHORTLISTED if ci.shortlisted else Stage.NOT_SELECTED
            if ci.shortlisted:
                chosen.append(ci.id)
        _decide(db, state["execution_id"], "shortlist", decision.get("user_id"), {"approved": len(chosen), "candidates": len(people)})
    return {"approved_shortlist": chosen, "approval_status": {"shortlist": "approved"}, "next_action": "message" if chosen else "empty"}


def route_shortlist(state: WorkflowState) -> str:
    return "start_messages" if state["next_action"] == "message" else "final_report"


to_message = _fan_out(
    "message_generation",
    MessageGenerationAgent.name,
    "message_batch",
    "messages_done",
    lambda e: select(CI.id).where(CI.execution_id == e, CI.stage == Stage.SHORTLISTED),
)


def message_batch(batch: BatchInput) -> dict:
    agent, req, counts = MessageGenerationAgent(), requirements(batch), {}
    with session_scope() as db:
        campaign = db.get(Campaign, batch["campaign_id"])
        settings, voice = message_settings(campaign), campaign.client.brand_voice

    def work(ci_id: int) -> None:
        with session_scope() as db:
            profile = crm.profile_dict(db.get(CI, ci_id).influencer)
        drafts = agent.run(profile, req, settings, voice)
        with session_scope() as db:
            ci = db.get(CI, ci_id)
            if not db.scalar(select(OutreachMessage.id).where(OutreachMessage.campaign_influencer_id == ci_id).limit(1)):
                add_drafts(db, ci_id, drafts, settings)
            ci.stage = Stage.MESSAGE_READY
        counts[str(ci_id)] = len(drafts)

    _, errors = _run_batch(batch, "message_generation", work)
    return {"generated_messages": counts, "errors": errors}


def message_settings(campaign: Campaign) -> MessageSettings:
    values = {k: v for k, v in (campaign.message_settings or {}).items() if v not in (None, "")}
    # The demo label on a client's name is for our own screens, not for the influencer.
    values.setdefault("brand_name", campaign.client.name.replace("(demo)", "").strip())
    return MessageSettings(**values)


def add_drafts(db, ci_id: int, drafts, settings: MessageSettings) -> None:
    for n, draft in enumerate(drafts, start=1):
        message = OutreachMessage(
            campaign_influencer_id=ci_id,
            variant=n,
            selected=n == 1,
            body=draft.body,
            tone=settings.tone,
            language=settings.language,
            engine=draft.engine,
            warnings=draft.warnings,
        )
        event(message, "generated", draft.engine)
        db.add(message)


def request_message_approval(state: WorkflowState) -> dict:
    with session_scope() as db:
        waiting = db.scalar(select(func.count()).select_from(CI).where(CI.execution_id == state["execution_id"], CI.stage == Stage.MESSAGE_READY))
        if waiting:
            _request_approval(db, state["execution_id"], "messages", {"messages": waiting})
    return {"next_action": "review" if waiting else "empty"}


def route_messages(state: WorkflowState) -> str:
    return "message_approval" if state["next_action"] == "review" else "final_report"


def message_approval(state: WorkflowState) -> dict:
    """People approve or reject single messages in the dashboard. Resuming means 'send what is approved'."""
    decision = interrupt({"kind": "messages"})
    with session_scope() as db:
        counts = dict(
            db.execute(
                select(OutreachMessage.status, func.count())
                .join(CI)
                .where(CI.execution_id == state["execution_id"], OutreachMessage.selected)
                .group_by(OutreachMessage.status)
            ).all()
        )
        _decide(db, state["execution_id"], "messages", decision.get("user_id"), counts)
    return {"approval_status": {"messages": "approved"}}


def outreach_execution(state: WorkflowState) -> dict:
    agent, statuses = OutreachExecutionAgent(), {}
    with session_scope() as db:
        ids = list(
            db.scalars(
                select(OutreachMessage.id)
                .join(CI)
                .where(CI.execution_id == state["execution_id"], OutreachMessage.selected, OutreachMessage.status.in_([MessageStatus.APPROVED, MessageStatus.SENDING]))
                .order_by(OutreachMessage.id)
            )
        )
    with step(state["execution_id"], agent.name, "outreach_execution", len(ids)) as s:
        for message_id in ids:
            check_cancelled(state["execution_id"])
            try:
                status = agent.dispatch(message_id)
            except MessageRuleError as exc:
                status = MessageStatus.FAILED
                log.info("Message %s not sent: %s", message_id, exc)
            statuses[str(message_id)] = str(status)
            failed = status == MessageStatus.FAILED
            s.progress(succeeded=not failed, failed=failed, errors=[{"message_id": message_id, "error": "Sending failed; see the message"}] if failed else None)
        tally = {v: list(statuses.values()).count(v) for v in set(statuses.values())}
        s.message = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in tally.items()) or "Nothing was approved"
    return {"outreach_status": statuses}


def await_responses(state: WorkflowState) -> dict:
    """Replies can take days. The run sleeps in PostgreSQL until replies arrive or the team closes it."""
    decision = interrupt({"kind": "responses"})
    with session_scope() as db:
        waiting = response_service.unprocessed(db, state["execution_id"])
    return {"responses": waiting, "next_action": "process" if waiting else decision.get("action", "wait")}


def route_responses(state: WorkflowState) -> str:
    return {"process": "response_classification", "close": "final_report"}.get(state["next_action"], "await_responses")


def response_classification(state: WorkflowState) -> dict:
    agent, contacts, engine = ResponseAnalysisAgent(), [], None
    ids = state["responses"]
    with step(state["execution_id"], agent.name, "response_classification", len(ids)) as s:
        for response_id in ids:
            with session_scope() as db:
                result = response_service.analyse(db, db.get(InfluencerResponse, response_id), agent)
            engine = result.engine
            contacts.append({"response_id": response_id, "phones": [encrypt(p) for p in result.phone_numbers], "emails": [encrypt(e) for e in result.emails]})
            s.progress(succeeded=1)
        s.engine, s.message = engine, f"{len(ids)} replies classified"
    return {"extracted_contacts": contacts}


def contact_validation(state: WorkflowState) -> dict:
    agent, saved = ContactVerificationAgent(), 0
    found = [c for c in state.get("extracted_contacts") or [] if c["phones"] or c["emails"]]
    with step(state["execution_id"], agent.name, "contact_validation", len(found)) as s:
        for item in found:
            with session_scope() as db:
                saved += response_service.save_contacts(
                    db, db.get(InfluencerResponse, item["response_id"]), [decrypt(p) for p in item["phones"]], [decrypt(e) for e in item["emails"]], agent
                )
            s.progress(succeeded=1)
        s.message = f"{saved} contact details stored"
    return {"extracted_contacts": []}


def crm_update(state: WorkflowState) -> dict:
    with step(state["execution_id"], CRM, "crm_update", len(state["responses"])) as s:
        for response_id in state["responses"]:
            with session_scope() as db:
                response = db.get(InfluencerResponse, response_id)
                if response.processed_at is None:
                    response_service.apply_outcome(db, response)
            s.progress(succeeded=1)
        with session_scope() as db:
            mark_follow_ups_due(db)
            summary = {**(state.get("execution_summary") or {}), "funnel": metrics.funnel(db, [state["campaign_id"]], state["execution_id"])}
            db.get(Execution, state["execution_id"]).summary = summary
        s.message = f"{len(state['responses'])} influencer records updated"
    return {"execution_summary": summary, "responses": []}


def final_report(state: WorkflowState) -> dict:
    with step(state["execution_id"], CRM, "final_report", 1) as s, session_scope() as db:
        mark_follow_ups_due(db)
        numbers = metrics.funnel(db, [state["campaign_id"]], state["execution_id"])
        summary = {**(state.get("execution_summary") or {}), "funnel": numbers, "errors": len(state.get("errors") or [])}
        db.get(Execution, state["execution_id"]).summary = summary
        s.message = f"{numbers['analysed']} analysed, {numbers['messages_sent']} contacted, {numbers['responses']} replied"
        s.progress(succeeded=1)
    return {"execution_summary": summary}


enrichment_done, evaluation_done, messages_done = _finish("profile_enrichment"), _finish("influencer_evaluation"), _finish("message_generation")


def start_messages(_: WorkflowState) -> dict:
    """Junction: both workflows meet here before messages are written."""
    return {}
