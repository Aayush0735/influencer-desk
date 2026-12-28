"""Structured LLM calls through LangChain, with an offline rules engine as the fallback.

Every result says which engine produced it, so the dashboard never presents rule-based output as AI output.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Generic, TypeVar

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from app.config import get_settings

if TYPE_CHECKING:
    from langchain_anthropic import ChatAnthropic

log = logging.getLogger(__name__)
S = TypeVar("S", bound=BaseModel)
RULES_ENGINE = "rules-v1"


class LLMUnavailable(Exception):
    """Claude gave no usable answer. Callers continue with the rules engine."""


@dataclass
class EngineResult(Generic[S]):
    value: S
    engine: str
    note: str | None = None


@lru_cache
def chat_model() -> "ChatAnthropic":
    from langchain_anthropic import ChatAnthropic  # slow to load, and not needed by the rules engine

    s = get_settings()
    return ChatAnthropic(
        model=s.anthropic_model,
        api_key=s.anthropic_api_key,
        max_tokens=s.llm_max_tokens,
        timeout=s.llm_timeout_seconds,
        max_retries=s.max_retries,
        thinking={"type": "adaptive"},
        effort=s.llm_effort,
        # If a safety classifier declines, the API retries on another Claude model before we fall back to rules.
        betas=["server-side-fallback-2026-07-01"],
        model_kwargs={"fallbacks": "default"},
    )


def ask_claude(schema: type[S], prompt: ChatPromptTemplate, values: dict) -> S:
    # json_schema mode: current models reject the forced tool call that LangChain's default method sends.
    chain = prompt | chat_model().with_structured_output(schema, method="json_schema", include_raw=True)
    try:
        out = chain.invoke(values)
    except Exception as exc:  # network, auth, quota: the SDK has already retried what can be retried
        raise LLMUnavailable(f"{type(exc).__name__}: {str(exc)[:200]}") from exc
    stop = (out["raw"].response_metadata or {}).get("stop_reason")
    if stop not in (None, "end_turn", "stop_sequence"):
        raise LLMUnavailable(f"Response stopped early: {stop}")
    if out.get("parsing_error") or out.get("parsed") is None:
        raise LLMUnavailable("Response did not match the schema")
    return out["parsed"]


def run(schema: type[S], prompt: ChatPromptTemplate, values: dict, rules: Callable[[], S]) -> EngineResult[S]:
    s = get_settings()
    if not s.use_claude:
        return EngineResult(rules(), RULES_ENGINE)
    try:
        return EngineResult(ask_claude(schema, prompt, values), s.anthropic_model)
    except LLMUnavailable as exc:
        log.warning("Claude unavailable, using rules: %s", exc)
        return EngineResult(rules(), RULES_ENGINE, note=f"Claude was unavailable ({exc}). Used the rules engine.")


def engine_name() -> str:
    s = get_settings()
    return s.anthropic_model if s.use_claude else RULES_ENGINE
