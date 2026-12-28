"""Agent 2: finds candidate usernames through the configured providers."""

import logging
from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

from app.integrations.errors import IntegrationError, NotConfigured, NotSupported
from app.providers.base import InfluencerDataProvider, SearchCriteria
from app.providers.registry import limiter_for
from app.schemas.agents import CampaignRequirements
from app.services import llm
from app.utils.retry import with_retry
from app.utils.taxonomy import NICHES

log = logging.getLogger(__name__)
PAGE = 50
MAX_AI_SEARCHES = 4


@dataclass
class DiscoveryResult:
    found: dict[str, str] = field(default_factory=dict)  # username -> provider that found it
    duplicates: int = 0
    retries: int = 0
    pages: int = 0
    notes: list[str] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    engine: str = llm.RULES_ENGINE


class InfluencerDiscoveryAgent:
    name = "Influencer Discovery Agent"

    def run(self, req: CampaignRequirements, providers: list[InfluencerDataProvider], target: int = 200, exclude: set[str] | None = None) -> DiscoveryResult:
        """`exclude` makes discovery incremental: known usernames are counted but not returned again."""
        out, exclude = DiscoveryResult(), exclude or set()
        words = [w for n in req.niche for w in NICHES.get(n, [n.lower()])[:3]] + req.keywords
        criteria = SearchCriteria(niches=req.niche, keywords=words, country=req.country, city=req.city, min_followers=req.min_followers, max_followers=req.max_followers)
        usable = [p for p in providers if self._search(p, criteria, target, exclude, out)]
        if not usable:
            out.notes.append("No configured provider can search. Upload a list of handles, or connect a licensed data vendor.")
        elif llm.get_settings().use_claude and len(out.found) < target:
            self._broaden(req, criteria, usable, target, exclude, out)
        return out

    def _search(self, provider, criteria, target, exclude, out) -> bool:
        """Page through one provider. Returns False when it cannot search at all."""
        cursor = None

        def count_retry():
            out.retries += 1

        while len(out.found) < target:

            def page(cursor=cursor):
                limiter_for(provider.name).acquire()
                return provider.search_influencers(criteria, cursor, PAGE)

            try:
                result = with_retry(page, count_retry)
            except (NotSupported, NotConfigured) as exc:
                out.notes.append(f"{provider.label}: {exc}")
                return False
            except IntegrationError as exc:  # keep what earlier pages returned
                out.errors.append({"provider": provider.name, "code": exc.code, "error": str(exc)})
                return True
            out.pages += 1
            for username in result.usernames:
                if username in exclude or username in out.found:
                    out.duplicates += 1
                elif len(out.found) < target:
                    out.found[username] = provider.name
            cursor = result.next_cursor
            if not cursor:
                break
        return True

    def _broaden(self, req, base, providers, target, exclude, out) -> None:
        """Let Claude try a few extra keyword searches through a tool. Location and follower limits stay fixed."""

        @tool
        def search_influencers(keywords: list[str]) -> str:
            """Search the agency's data providers for creators whose profile mentions any of these keywords."""
            before = len(out.found)
            criteria = base.model_copy(update={"niches": [], "keywords": [k[:40] for k in keywords[:8]]})
            for p in providers:
                self._search(p, criteria, target, exclude, out)
            return f"{len(out.found) - before} new profiles found, {len(out.found)} in total."

        messages = [
            SystemMessage(
                "You help an agency find more creators for a campaign. Use the search_influencers tool with short, "
                f"specific keywords closely tied to the campaign. Make at most {MAX_AI_SEARCHES} searches, and stop "
                "when a search finds nothing new."
            ),
            HumanMessage(
                f"Niches: {', '.join(req.niche)}. Topics: {', '.join(req.keywords) or 'none given'}. "
                f"Objective: {req.objective or 'not given'}. {len(out.found)} profiles found so far."
            ),
        ]
        try:
            model, used = llm.chat_model().bind_tools([search_influencers]), 0
            while used < MAX_AI_SEARCHES:
                reply = model.invoke(messages)
                messages.append(reply)
                if (reply.response_metadata or {}).get("stop_reason") != "tool_use" or not reply.tool_calls:
                    break
                for call in reply.tool_calls:
                    used += 1
                    text = search_influencers.invoke(call["args"]) if used <= MAX_AI_SEARCHES else "Search limit reached."
                    messages.append(ToolMessage(text, tool_call_id=call["id"]))
            out.engine = llm.engine_name()
        except Exception as exc:  # the extra searches are optional
            log.warning("AI search expansion skipped: %s", exc)
            out.notes.append(f"Extra AI searches were skipped ({type(exc).__name__}).")
