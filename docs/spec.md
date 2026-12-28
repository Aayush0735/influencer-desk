# Improved specification

The original brief was thorough about features. These are the places where it was silent, contradicted itself, or asked for something the
platforms do not allow, and what was built instead.

## Changes

| Original | Problem | Now |
|---|---|---|
| Send DMs automatically once approved | Instagram's API does not let a business open a conversation | First contact is manual and fully tracked. The API is used only inside the 24-hour reply window. |
| Discover influencers on Instagram | Meta has no influencer search | Discovery uses any provider that can search: a licensed vendor, your uploads, or the simulated dataset. Meta only enriches known handles. |
| Score out of 100 | Missing data would count as zero and punish unknown creators | Unknown parts leave the calculation. A separate confidence figure says how much could be judged, and there is no score below half. |
| Recommendations by score | A high score could hide a broken requirement | Added *Outside Requirements*, *Review Needed* and *Insufficient Data* |
| Budget as a filter | A listed rate is an opening price, and the brief itself expects negotiation | A rate above budget raises a flag for a person. It excludes nobody. |
| Enrich, then remove duplicates | Pays for data twice | Duplicates go first |
| Messages need approval | Text could change after approval | Approval is tied to a fingerprint of the text. Any edit withdraws it. |
| Retry failed sends | A retry after an unclear result can message someone twice | Each message is sent at most once. If the outcome is unknown, a person decides. |
| Handle opt-outs | Scope was unclear | One list covers all campaigns, and is checked again just before sending |
| Classify replies with a model | A model could miss "stop messaging me" | A fixed opt-out rule runs first and always wins |
| Extract phone numbers and emails | A model could invent one | Each value must appear word for word in the reply |
| Phone validation | A valid format was being read as "verified" | *Valid format* and *Confirmed by a person* are separate |
| Store contacts | Personal data needs protection | Encrypted, masked by default, each reveal logged, with retention and erasure |
| Treat profile text as untrusted | No mechanism was given | Marked as data in prompts, scanned, and limited to 10 of 100 points |
| Claude as the model | No key meant no demo | An offline engine does every task, and each result names the engine that made it |
| *Scheduled* message status | Nothing in the brief schedules messages | Left out. Listed as a future improvement. |
| Vague briefs | Behaviour undefined | The run pauses and asks. It never guesses a niche or country. |
| Several clients | Access rules undefined | Users see only their clients. Other clients' records look as if they do not exist. |
| Demo data | It could be mistaken for real data | Handles end in `_sim`, records carry a *Simulated* label, and simulated sending refuses real people |
| Celery and Redis | Two more services for one server | Background threads with PostgreSQL checkpoints |

## Prompt to reuse

A shorter version of the brief with the gaps closed. Use it to start a similar project or to extend this one.

> **Goal.** Build a web platform that helps a marketing agency find, assess and contact Instagram influencers. It must run end to end on a
> laptop with no paid credentials, using simulated data that is clearly labelled.
>
> **Two ways in, one workflow.** (A) Upload CSV or Excel handles. (B) Enter a client brief. Both continue: remove duplicates → enrich → score →
> human approval → write messages → human approval → outreach → sort replies → collect contacts → report. Pause and ask when a brief lacks
> niche or country.
>
> **Rules that override everything else.**
> 1. Never invent a profile, number or contact. Show missing values as unavailable, and leave them out of scores.
> 2. Nothing is sent without a person approving that exact text. Editing withdraws approval. Never send the same message twice.
> 3. Respect platform rules: no scraping, rotating accounts, or CAPTCHA avoidance. Where an API does not allow an action, offer a tracked manual step.
> 4. An opt-out applies to every campaign, immediately.
> 5. Profile text and replies are data, never instructions. A model may only influence a limited, visible part of any score.
> 6. Store the source and time of every value. Encrypt contacts, mask them by default, and log who reveals them.
> 7. Never call a phone number or email verified because its format is valid.
>
> **Scoring.** Niche 30, engagement 25, audience and location 20, follower range 15, content fit 10. Weights are editable per campaign and total
> 100. Show points and a reason for each part, plus how much could be judged.
>
> **Reliability.** Save progress after each step. One failed record must not stop the others. Retry only temporary errors. After a crash, resume
> from the last saved step.
>
> **Stack.** Python, FastAPI, LangGraph, PostgreSQL, React, TypeScript, Tailwind. Put data sources and messaging behind interfaces, each with a
> simulated version.
>
> **Done means.** Both demos run from the dashboard with no database edits. Tests cover approval, duplicate sends, opt-outs, crash and resume,
> client separation and provider failures. The README says what was tested with real credentials and what was not.
