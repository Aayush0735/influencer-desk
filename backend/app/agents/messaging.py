"""Agent 5: drafts personalised outreach. Drafts are never sent without a person's approval."""

import re

from langchain_core.prompts import ChatPromptTemplate

from app.schemas.agents import CampaignRequirements, Draft, MessageDrafts, MessageSettings
from app.services import llm
from app.utils.untrusted import GUARD, looks_like_injection, wrap

MAX_BYTES = 1000  # Instagram's limit for one text message
WORDS = {"short": "35 to 55", "medium": "60 to 90", "long": "100 to 130"}
PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You write first-contact Instagram messages for a marketing agency. Write {count} clearly different versions in {language}, "
            "each {words} words, in a {tone} tone.\n"
            "Every version should mention something specific from the creator's own content, say who is writing and for which brand, "
            "describe the collaboration in plain words, and end with one clear request: ask whether they are interested and, if so, to "
            "share their preferred contact details. Make it easy to decline.\n"
            "State only facts given here. Do not promise fees, results or exclusivity, do not claim a past relationship, and do not quote "
            "follower or engagement figures. Leave no placeholders. Plain text only.\n" + GUARD,
        ),
        (
            "human",
            "Brand: {brand}\nSender: {sender}\nCollaboration: {collab}\nObjective: {objective}\nCampaign details: {details}\n"
            "Brand voice: {voice}\n\nCreator's name: {name}\nCreator's niche: {niche}\nCreator's profile text:\n{text}",
        ),
    ]
)
JOB = {
    "Fashion": {"hi": "फ़ैशन", "en": "fashion"},
    "Beauty": {"hi": "ब्यूटी", "en": "beauty"},
    "Lifestyle": {"hi": "लाइफ़स्टाइल", "en": "lifestyle"},
    "Travel": {"hi": "ट्रैवल", "en": "travel"},
    "Food": {"hi": "फ़ूड", "en": "food"},
    "Fitness": {"hi": "फ़िटनेस", "en": "fitness"},
}


def first_name(full_name: str | None) -> str | None:
    clean = re.sub(r"\(.*?\)", "", full_name or "").strip()
    word = clean.split()[0] if clean else ""
    return word if re.fullmatch(r"[^\W\d_]{2,20}", word) else None


def problems(body: str, settings: MessageSettings) -> list[str]:
    """Checks on every draft and every human edit. An empty list means it is ready for approval."""
    out = []
    if not body.strip():
        out.append("The message is empty")
    if len(body.encode("utf-8")) > MAX_BYTES:
        out.append(f"Longer than Instagram's {MAX_BYTES}-byte limit")
    if re.search(r"\[[^\]]{2,40}\]|\{[^}]{1,40}\}|<[A-Za-z ]{2,30}>", body):
        out.append("Contains an unfilled placeholder")
    if settings.brand_name and settings.brand_name.lower() not in body.lower():
        out.append("Does not mention the brand")
    for url in re.findall(r"https?://\S+|\bwww\.\S+", body):
        if url not in settings.campaign_details:
            out.append("Contains a link that is not in the campaign details")
            break
    if re.search(r"\b(guarantee[ds]?|100%|risk[- ]free)\b", body, re.I):
        out.append("Contains a promise the brand may not be able to keep")
    return out


class MessageGenerationAgent:
    name = "Outreach Message Agent"

    def run(self, profile: dict, req: CampaignRequirements, settings: MessageSettings, brand_voice: str | None = None) -> list[Draft]:
        warnings = []
        text = "\n".join([profile.get("bio") or "", *(profile.get("captions") or [])]).strip()
        if not text and not profile.get("niche"):
            warnings.append("Little profile data was available, so personalisation is limited")
        result = llm.run(
            MessageDrafts,
            PROMPT,
            {
                "count": settings.variations,
                "language": settings.language,
                "words": WORDS[settings.length],
                "tone": settings.tone,
                "brand": settings.brand_name or "not named",
                "sender": settings.sender_name or "the partnerships team",
                "collab": settings.collaboration_type,
                "objective": req.objective or "not specified",
                "details": settings.campaign_details or "none",
                "voice": brand_voice or "not specified",
                "name": first_name(profile.get("full_name")) or "unknown, so greet without a name",
                "niche": ", ".join(profile.get("niche") or []) or "unknown",
                "text": wrap(text),
            },
            lambda: MessageDrafts(messages=self._templates(profile, settings)),
        )
        if result.engine == llm.RULES_ENGINE and settings.language not in ("English", "Hindi", "Hinglish"):
            warnings.append(f"The offline engine cannot write {settings.language}, so this draft is in English")
        if result.note:
            warnings.append(result.note)
        bodies = list(dict.fromkeys(m.strip() for m in result.value.messages if m.strip()))[: settings.variations]
        return [Draft(body=b, engine=result.engine, warnings=warnings + problems(b, settings)) for b in bodies]

    @staticmethod
    def _templates(p: dict, s: MessageSettings) -> list[str]:
        name, brand = first_name(p.get("full_name")), s.brand_name or "our client"
        captions = [c for c in p.get("captions") or [] if not looks_like_injection(c)]
        niche = (p.get("niche") or [None])[0]
        sender, collab = s.sender_name or "The partnerships team", s.collaboration_type.lower()
        details = f" {s.campaign_details.strip().rstrip('.')}." if s.campaign_details.strip() else ""
        cap = (captions[0][:110] if captions else None, captions[1][:110] if len(captions) > 1 else None)
        if s.language in ("Hindi", "Hinglish"):
            return MessageGenerationAgent._hindi(name, brand, niche, cap, sender, s)[: s.variations]
        topic = JOB.get(niche, {}).get("en") or (niche or "").lower()
        about = f"your {topic} content" if topic else "your profile"
        art = "an" if collab[:1] in "aeiou" else "a"
        if s.tone == "formal":
            hello = f"Hello {name}," if name else "Hello,"
            hooks = [
                f'I am writing after seeing your post "{cap[0]}".' if cap[0] else f"I am writing after viewing {about}.",
                f'Your post "{cap[1]}" stood out to our team.' if cap[1] else f"{about.capitalize()} stood out to our team.",
                f"Our team has been reviewing {topic or 'creator'} profiles and {about} was a strong match.",
            ]
            pitch = [
                f"I represent {brand}, and we are planning {art} {collab} that we believe would suit your work.{details}",
                f"We are working with {brand} on {art} {collab} and would like to explore including you.{details}",
                f"{brand} is preparing {art} {collab}, and we would value your perspective as a creator.{details}",
            ]
            ask = [
                "If this is of interest, could you share your preferred contact details so that we can send the full brief?",
                "Would you be open to a short conversation? If so, please reply with the best email address or number to reach you.",
                "If you would like to know more, please let us know how you prefer to be contacted.",
            ]
            more = " We are happy to answer questions about deliverables, timing and terms before you decide."
            close = f"If it is not a fit, there is no need to reply.\n\nKind regards,\n{sender}"
        else:
            hello = f"Hi {name}!" if name else "Hi!"
            hooks = [
                f'We just came across your post "{cap[0]}" and it stayed with us.' if cap[0] else f"We just came across {about} and it stayed with us.",
                f'Your post "{cap[1]}" caught our attention.' if cap[1] else f"{about.capitalize()} caught our eye.",
                f"We've been looking for {topic or 'creative'} voices that feel genuine, and {about} does.",
            ]
            pitch = [
                f"We're working with {brand} on {art} {collab} and think you could be a lovely fit.{details}",
                f"{brand} is putting together {art} {collab}, and we'd love to have you in it.{details}",
                f"We'd like to tell you about {art} {collab} with {brand}.{details}",
            ]
            ask = [
                "Interested? Send us your preferred contact details and we'll share the full brief.",
                "Would you be up for a quick chat? If yes, just reply with the best email or number for you.",
                "Want to hear more? Tell us how you'd like to be contacted.",
            ]
            more = " We can walk you through deliverables, timing and terms first, so you can decide with the full picture."
            close = f"And if it's not for you, no worries at all.\n\n{sender}"
        out = []
        for i in range(s.variations):
            if s.length == "short":
                out.append(f"{hello} {hooks[i]} {pitch[i]} {ask[i]}\n\n{sender}")
            else:
                out.append(f"{hello}\n\n{hooks[i]}\n\n{pitch[i]}{more if s.length == 'long' else ''}\n\n{ask[i]} {close}")
        return out

    @staticmethod
    def _hindi(name, brand, niche, cap, sender, s) -> list[str]:
        if s.language == "Hinglish":
            hello, topic = (f"Hi {name}!" if name else "Hi!"), (niche or "").lower()
            hooks = [f'Aapki post "{c}" humein bahut pasand aayi.' if c else f"Aapka {topic} content humein bahut pasand aaya." for c in cap] + [
                f"Hum genuine {topic} creators dhoond rahe the, aur aapka profile bilkul sahi laga."
            ]
            pitch = f"Hum {brand} ke saath ek {s.collaboration_type.lower()} plan kar rahe hain aur humein lagta hai aap iske liye achhe fit honge."
            ask = "Agar aap interested hain, toh apni preferred contact details share karein, hum poora brief bhej denge. Interest na ho toh bhi koi baat nahi."
        else:
            hello, topic = (f"नमस्ते {name}," if name else "नमस्ते,"), JOB.get(niche, {}).get("hi", "")
            hooks = [f'आपकी पोस्ट "{c}" हमें बहुत पसंद आई।' if c else f"आपका {topic} कंटेंट हमें बहुत पसंद आया।" for c in cap] + [
                f"हम सच्चे {topic} क्रिएटर्स की तलाश में थे और आपकी प्रोफ़ाइल हमें उपयुक्त लगी।"
            ]
            pitch = f"हम {brand} के साथ एक सहयोग की योजना बना रहे हैं और हमें लगता है कि आप इसके लिए उपयुक्त रहेंगे।"
            ask = "यदि आपकी रुचि हो, तो कृपया अपना पसंदीदा संपर्क विवरण साझा करें। रुचि न हो तो भी कोई बात नहीं।"
        return [" ".join(f"{hello}\n\n{h}\n\n{pitch}\n\n{ask}\n\n{sender}".split("  ")) for h in hooks]
