# Architecture

## The system

```mermaid
flowchart LR
  user([Agency team]) --> web[React dashboard]
  web -->|REST, bearer token| api[FastAPI]
  meta_in([Instagram webhook]) --> api
  api --> runner[Workflow runner<br/>background threads]
  runner --> graph1[LangGraph StateGraph]
  graph1 --> agents[Nine agents]
  agents --> llm{{Claude, or offline rules}}
  agents --> data[Data providers<br/>upload, simulated, Meta, vendor]
  agents --> out[Outreach providers<br/>simulated, Meta, manual]
  api --> db[(PostgreSQL)]
  graph1 -->|checkpoint after each step| db
  agents --> db
```

The API answers at once and work continues in the background. The dashboard asks for progress every second while something runs. Everything
that matters is in PostgreSQL, so the API process holds no state that a restart could lose.

## The agents

```mermaid
flowchart TD
  o[1 Orchestrator<br/>LangGraph graph]
  o --> cu[2 Campaign Understanding<br/>brief to criteria]
  o --> di[3 Influencer Discovery<br/>search, remove duplicates]
  o --> en[Profile Enrichment<br/>fill gaps, keep sources]
  o --> ev[4 Influencer Evaluation<br/>score and flags]
  o --> me[5 Outreach Message<br/>drafts]
  o --> ex[6 Outreach Execution<br/>send or hand over]
  o --> re[7 Response Analysis<br/>category and contacts]
  o --> co[8 Contact Verification<br/>format checks]
  o --> cr[9 CRM and Reporting<br/>records and reports]
  h([Person]) -.answers, approvals, replies.-> o
```

| Agent | Code | Uses a model for |
|---|---|---|
| 1 Orchestrator | `workflows/graph.py`, `nodes.py`, `runner.py` | Nothing. Routing is ordinary code. |
| 2 Campaign Understanding | `agents/campaign_understanding.py` | Reading the brief |
| 3 Influencer Discovery | `agents/discovery.py`, `agents/enrichment.py` | Naming a niche when no source supplies one |
| 4 Influencer Evaluation | `agents/evaluation.py` | At most 10 of the 100 points, and brand-safety flags |
| 5 Outreach Message | `agents/messaging.py` | Drafting |
| 6 Outreach Execution | `services/messages.py` | Nothing |
| 7 Response Analysis | `agents/response_analysis.py` | Category and summary |
| 8 Contact Verification | `agents/contact_verification.py` | Nothing |
| 9 CRM and Reporting | `services/crm.py`, `services/reports.py` | Nothing |

**Agents do not call each other.** Each reads the shared state, does its job, writes records to the database and returns a small update. The graph
decides what runs next. This keeps the order visible in one file and lets any step be repeated.

## How LangGraph controls the run

- **Routing.** Conditional edges choose the path: which workflow, whether the brief is complete, whether anyone is left.
- **Parallel work.** Enrichment, scoring and writing split people into batches of 10 (`BATCH_SIZE`) with `Send`, up to 8 at a time (`AGENT_CONCURRENCY`).
- **Waiting for people.** `interrupt()` stops the run at four points. The thread is released, so a run can wait for weeks at no cost. The dashboard's
  answer continues it with `Command(resume=…)`.
- **Resuming.** `PostgresSaver` stores a checkpoint after every step, with the run's id as the thread id. **Resume** continues from the last one. Nodes
  skip people they already finished, so a repeated step does not repeat work.
- **One winner per click.** Starting or answering a run is a conditional database update. Two people clicking at once cannot run it twice.

## Shared state

[`WorkflowState`](../backend/app/workflows/state.py) holds ids, counts and decisions. Full records stay in their tables.

| Field | Holds |
|---|---|
| `execution_id`, `campaign_id`, `workflow_type` | Which run this is |
| `campaign_requirements` | Structured criteria from the brief |
| `influencer_records`, `discovery_results`, `enriched_profiles` | Who is in the run |
| `evaluation_scores`, `approved_shortlist` | Scores and the person's choice |
| `generated_messages`, `approval_status`, `outreach_status` | Message progress |
| `responses`, `extracted_contacts` | The current round of replies. Contacts are encrypted here too. |
| `errors`, `execution_summary`, `next_action` | Problems, totals and the next route |

Parallel batches write to the same fields. Reducers merge lists without duplicates and combine dictionaries by id.

## How data is collected

Each provider implements four calls: `search_influencers`, `get_profile`, `get_available_metrics`, `get_contact_information`. `DATA_PROVIDERS` sets the
order. The first provider that knows a value wins and later ones fill gaps. Every value keeps its source, and every record its retrieval time. What no
provider supplies stays empty and appears as *Unavailable*.

A profile that no source knows remains in the run as *Insufficient Data*. Data younger than 24 hours is reused (`PROFILE_CACHE_HOURS`).

## How scores are calculated

| Part | Default weight | Full points when |
|---|---:|---|
| Niche relevance | 30 | The creator's main niche is one you asked for. A related niche earns 45%. |
| Engagement quality | 25 | The rate is 1.6 times the target. Meeting the target earns 75%. |
| Audience and location | 20 | 80% or more of the audience is in the target country. Capped at 75% when only the creator's own location is known. |
| Follower range | 15 | Inside the range. Points fall with distance outside it. |
| Content and brand fit | 10 | Bio and captions show clear, relevant quality. The only part a model can influence. |

The engagement target is the brief's minimum. Without one, it is an internal rule of thumb by audience size: 4.0% up to 10,000 followers, 2.8% up to
50,000, 2.3% up to 100,000, 1.8% up to 500,000, and 1.3% above. These are starting values, not published research; edit `TIERS` in `evaluation.py`.

**Score = points earned ÷ points that could be judged × 100.** Confidence is the share that could be judged. Below 50% there is no score, because a
high number based on one fact would mislead.

| Recommendation | When, checked in this order |
|---|---|
| Insufficient Data | Less than half of the points could be judged |
| Outside Requirements | Breaks a stated limit, such as followers, engagement, country or language |
| Not Recommended | Below 50 |
| Review Needed | Something looks odd: engagement far from normal, follow-for-follow patterns, a brand concern, a rate above budget, or text that tries to instruct AI tools |
| Highly Recommended, Recommended, Consider | 80 and above, 65 and above, 50 and above |

Changing weights rescores existing people at once, without new data requests.

## How approvals work

1. **Shortlist** (briefs only). The best matches are preselected. A person changes the selection and approves it.
2. **Messages.** Approving stores a SHA-256 fingerprint of the exact text. Sending compares it again, so changed text cannot go out, whatever changed it.

Approvals record who decided and when. No endpoint sends an unapproved message.

## How failures are handled

| Failure | What happens |
|---|---|
| Timeout, network error, server error | Up to 4 attempts with growing, slightly random waits |
| Rate limit | Same, and waits as long as the service asks, up to a minute. Requests are also spaced out in advance. |
| Expired token, missing permission | Fails at once with a message that names the problem |
| Profile not available | The person stays in the run with missing data |
| One record fails | It is marked failed and the rest continue. **Retry failed records** starts a run for just those. |
| Claude fails, refuses or returns invalid data | The offline rules do that item, and the result says so |
| Unclear result while sending | Never sent again automatically. A person checks first. |
| Server crash | The run shows as *Interrupted* and can be resumed |

## Security and privacy

- Passwords are hashed with bcrypt. Tokens expire after 8 hours. Repeated failed sign-ins are slowed down.
- Users see only their own clients. Other records return "not found".
- Contacts are encrypted (Fernet) with a keyed hash to spot duplicates. They are masked by default, and each reveal is logged.
- Profile text and replies go to the model inside marked blocks, as data. Offline checks also flag text that looks like instructions.
- The model has no tools. It cannot send, approve or change anything.
- Exported cells that start with `=`, `+`, `-` or `@` are neutralised, so a bio cannot run a spreadsheet formula.
- The server refuses to start with placeholder secrets.

Back up `PII_ENCRYPTION_KEY` with the database. Without it, stored contacts cannot be read.

## Database

```mermaid
erDiagram
  clients ||--o{ campaigns : has
  clients ||--o{ client_members : "seen by"
  users ||--o{ client_members : "works for"
  campaigns ||--o{ workflow_executions : runs
  campaigns ||--o{ campaign_influencers : includes
  influencers ||--o{ campaign_influencers : "joins"
  influencers ||--o{ influencer_metrics : "measured over time"
  influencers ||--o{ influencer_sources : "came from"
  influencers ||--o{ contact_details : has
  campaign_influencers ||--o{ outreach_messages : receives
  campaign_influencers ||--o{ influencer_responses : sends
  outreach_messages ||--o{ outreach_events : history
  workflow_executions ||--o{ agent_execution_logs : records
  workflow_executions ||--o{ approvals : "waits for"
```

Also: `uploads`, `suppression_list` and `audit_logs`. LangGraph keeps its checkpoints in its own tables.
