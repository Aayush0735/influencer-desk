"""Shared state of the workflow graph.

It is checkpointed to PostgreSQL after every step, so it holds ids and small results. Full records live in the application
tables, and contact values are encrypted before they enter the state.
"""

from typing import Annotated, TypedDict


def union(left: list | None, right: list | None) -> list:
    """Append without duplicates, so a repeated step cannot double its results."""
    out = list(left or [])
    out.extend(x for x in right or [] if x not in out)
    return out


def merge(left: dict | None, right: dict | None) -> dict:
    return {**(left or {}), **(right or {})}


class WorkflowState(TypedDict, total=False):
    execution_id: str
    campaign_id: int
    workflow_type: str
    campaign_requirements: dict
    influencer_records: list[str]  # usernames accepted into this run
    discovery_results: dict
    enriched_profiles: Annotated[list[int], union]  # campaign_influencer ids
    evaluation_scores: Annotated[dict, merge]  # campaign_influencer id -> score
    approved_shortlist: list[int]
    generated_messages: Annotated[dict, merge]  # campaign_influencer id -> number of drafts
    approval_status: Annotated[dict, merge]  # approval type -> pending | approved
    outreach_status: Annotated[dict, merge]  # message id -> status
    responses: list[int]  # response ids in the current round
    extracted_contacts: list[dict]
    errors: Annotated[list[dict], union]
    execution_summary: dict
    next_action: str


class BatchInput(TypedDict):
    execution_id: str
    campaign_id: int
    campaign_requirements: dict
    ids: list[int]
    log_id: int
