"""Agent 7: classifies replies and pulls out contact details the influencer wrote themselves."""

import re

import phonenumbers
from langchain_core.prompts import ChatPromptTemplate

from app.models.enums import ResponseCategory as C
from app.schemas.agents import ResponseAnalysis, ResponseExtraction
from app.services import llm
from app.utils.untrusted import GUARD, looks_like_injection, wrap

PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You classify replies from influencers to an agency's collaboration message. Pick the first category that applies, in this "
            "order: Opted Out (asks not to be contacted), Not Interested, Negotiating Pricing (discusses fees), Shared Phone Number, "
            "Shared Email, Requesting More Information, Follow-up Required (asks to talk later), Interested. Use Follow-up Required when "
            "the meaning is unclear.\n"
            "Copy phone numbers and emails exactly as written, including incomplete ones. Never complete or correct them. Set "
            "requires_human_review when a person should read the reply: pricing, unclear meaning, incomplete contact details, complaints "
            "or anything legal.\n" + GUARD,
        ),
        ("human", "Reply:\n{text}"),
    ]
)

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+\s?@\s?[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*")
PARTIAL_PHONE = re.compile(r"(?:number|phone|mobile|whatsapp|call(?: me)?|contact|cell)\D{0,20}?(\+?\d[\d\s\-().]{3,}\d)", re.I)
OPT_OUT = re.compile(
    r"\b(stop (?:messaging|contacting|texting|sending)|unsubscribe|remove me|do(?:n'?t| not) (?:contact|message|text|dm) me|"
    r"never (?:contact|message)|opt(?:ing)?[ -]?out|leave me alone|report(?:ing)? (?:you|this) (?:as|for) spam|no more messages|"
    r"(?:mujhe )?message mat (?:karo|karein|kijiye))\b|^\s*stop\W*$",
    re.I,
)
NO = re.compile(
    r"\b(not interested|no thank(?:s| you)|not (?:a|the right) fit|i(?:'ll| will)? pass\b|have to decline|decline|can(?:'?t|not) (?:take|do) (?:this|it)|"
    r"not (?:looking|taking)|interest(?:ed)? nahi)\b|रुचि नहीं",
    re.I,
)
PRICE = re.compile(
    r"\b(my rates?|rate card|charges?|budget|per (?:reel|post|story)|fees?|pricing|quote|negotia\w+|commercials)\b|[₹$€£]\s?\d|\b\d[\d,]*\s?(?:inr|rs|usd|rupees)\b", re.I
)
INFO = re.compile(
    r"\b(more (?:details?|info(?:rmation)?)|tell me more|share (?:the |more )?(?:details?|brief)|what (?:is|would|exactly)|which (?:brand|product)|deliverables?|"
    r"timeline|how (?:does|would|long)|paid or barter|know more)\b",
    re.I,
)
LATER = re.compile(r"\b(next (?:week|month)|later|busy|travelling|traveling|get back to you|after (?:the|my)|remind me|not right now|in a few days)\b", re.I)
YES = re.compile(
    r"\b(interested|yes|sure|love to|sounds (?:good|great|lovely|interesting)|happy to|keen|let'?s (?:do|talk|discuss|connect)|count me in|haan|excited)\b|रुचि है|हाँ", re.I
)


def find_emails(text: str) -> list[str]:
    return list(dict.fromkeys(re.sub(r"\s", "", m).rstrip(".-") for m in EMAIL.findall(text)))


def find_phones(text: str, region: str | None) -> list[str]:
    found = [m.raw_string for m in phonenumbers.PhoneNumberMatcher(text, region, leniency=phonenumbers.Leniency.POSSIBLE) if len(re.sub(r"\D", "", m.raw_string)) >= 8]
    for match in PARTIAL_PHONE.finditer(text):
        raw = match.group(1).strip()
        digits = re.sub(r"\D", "", raw)
        if len(digits) >= 5 and not any(digits in re.sub(r"\D", "", f) for f in found):
            found.append(raw)
    return list(dict.fromkeys(f.strip() for f in found))


def rules(text: str, region: str | None) -> ResponseExtraction:
    emails, phones = find_emails(text), find_phones(text, region)
    price = PRICE.search(text) and re.search(r"\d|rate|charge|fee|budget|negotia|commercial", text, re.I)
    if OPT_OUT.search(text):
        category, summary = C.OPTED_OUT, "Asked not to be contacted again."
    elif NO.search(text):
        category, summary = C.NOT_INTERESTED, "Declined the collaboration."
    elif price:
        category, summary = C.NEGOTIATING, "Raised fees or budget."
    elif phones:
        category, summary = C.SHARED_PHONE, "Shared a phone number" + (" and an email address." if emails else ".")
    elif emails:
        category, summary = C.SHARED_EMAIL, "Shared an email address."
    elif INFO.search(text):
        category, summary = C.MORE_INFO, "Asked for more details."
    elif LATER.search(text):
        category, summary = C.FOLLOW_UP, "Asked to talk at another time."
    elif YES.search(text):
        category, summary = C.INTERESTED, "Interested in the collaboration."
    else:
        category, summary = C.FOLLOW_UP, "The meaning is unclear and needs a person to read it."
    unclear = "unclear" in summary
    return ResponseExtraction(
        response_category=category, phone_numbers=phones, emails=emails, summary=summary, requires_human_review=unclear or category == C.NEGOTIATING
    )


class ResponseAnalysisAgent:
    name = "Response Analysis Agent"

    def run(self, text: str, region: str | None = None) -> ResponseAnalysis:
        result = llm.run(ResponseExtraction, PROMPT, {"text": wrap(text)}, lambda: rules(text, region))
        value = result.value
        # Keep only details that really appear in the message, so nothing can be made up.
        digits, compact = re.sub(r"\D", "", text), re.sub(r"\s", "", text).lower()
        phones = [p for p in value.phone_numbers if (d := re.sub(r"\D", "", p)) and d in digits]
        emails = [re.sub(r"\s", "", e) for e in value.emails if re.sub(r"\s", "", e).lower() in compact]
        dropped = len(phones) + len(emails) < len(value.phone_numbers) + len(value.emails)
        category, review = value.response_category, value.requires_human_review or dropped
        if OPT_OUT.search(text):
            category = C.OPTED_OUT  # an explicit opt-out always wins, whatever the model says
        elif category == C.NO_RESPONSE or (category == C.SHARED_PHONE and not phones) or (category == C.SHARED_EMAIL and not emails):
            category, review = C.FOLLOW_UP, True
        if looks_like_injection(text):
            review = True
        return ResponseAnalysis(
            response_category=category,
            phone_numbers=phones,
            emails=emails,
            requires_human_review=review,
            summary=value.summary[:500],
            engine=result.engine,
            note=result.note,
        )
