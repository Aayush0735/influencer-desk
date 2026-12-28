"""The central StateGraph. Both workflows share one graph and take different routes through it."""

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy
from sqlalchemy.exc import OperationalError

from app.workflows import nodes as n
from app.workflows.state import WorkflowState

# Record-level and provider-level retries happen inside the nodes. This one covers a lost database connection.
DB_RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, backoff_factor=2.0, retry_on=OperationalError)


def build_graph(checkpointer):
    g = StateGraph(WorkflowState)
    for name in (
        "input_validation",
        "campaign_understanding",
        "clarification",
        "influencer_discovery",
        "duplicate_detection",
        "enrich_batch",
        "enrichment_done",
        "evaluate_batch",
        "evaluation_done",
        "ranking",
        "shortlist_approval",
        "start_messages",
        "message_batch",
        "messages_done",
        "request_message_approval",
        "message_approval",
        "outreach_execution",
        "await_responses",
        "response_classification",
        "contact_validation",
        "crm_update",
        "final_report",
    ):
        g.add_node(name, getattr(n, name), retry_policy=DB_RETRY)

    g.add_conditional_edges(START, n.route_start, ["input_validation", "campaign_understanding"])
    g.add_edge("input_validation", "duplicate_detection")
    g.add_conditional_edges("campaign_understanding", n.route_understanding, ["clarification", "influencer_discovery"])
    g.add_edge("clarification", "campaign_understanding")
    g.add_edge("influencer_discovery", "duplicate_detection")

    g.add_conditional_edges("duplicate_detection", n.to_enrich, ["enrich_batch", "enrichment_done"])
    g.add_edge("enrich_batch", "enrichment_done")
    g.add_conditional_edges("enrichment_done", n.to_evaluate, ["evaluate_batch", "evaluation_done"])
    g.add_edge("evaluate_batch", "evaluation_done")
    g.add_edge("evaluation_done", "ranking")
    g.add_conditional_edges("ranking", n.route_ranking, ["shortlist_approval", "start_messages", "final_report"])
    g.add_conditional_edges("shortlist_approval", n.route_shortlist, ["start_messages", "final_report"])

    g.add_conditional_edges("start_messages", n.to_message, ["message_batch", "messages_done"])
    g.add_edge("message_batch", "messages_done")
    g.add_edge("messages_done", "request_message_approval")
    g.add_conditional_edges("request_message_approval", n.route_messages, ["message_approval", "final_report"])
    g.add_edge("message_approval", "outreach_execution")

    g.add_edge("outreach_execution", "await_responses")
    g.add_conditional_edges("await_responses", n.route_responses, ["response_classification", "final_report", "await_responses"])
    g.add_edge("response_classification", "contact_validation")
    g.add_edge("contact_validation", "crm_update")
    g.add_edge("crm_update", "await_responses")
    g.add_edge("final_report", END)
    return g.compile(checkpointer=checkpointer)
