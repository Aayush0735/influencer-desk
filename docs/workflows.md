# Workflows

Both workflows share one graph ([graph.py](../backend/app/workflows/graph.py)). Yellow steps wait for a person.

```mermaid
flowchart TD
  start((Start)) -->|uploaded list| validate[Check the file]
  start -->|client brief| brief[Read the brief]
  brief -->|details missing| clarify[/Answer questions/]
  clarify --> brief
  brief -->|complete| search[Search for influencers]
  validate --> dedupe[Remove duplicates]
  search --> dedupe
  dedupe -->|batches in parallel| enrich[Enrich profiles]
  enrich -->|batches in parallel| score[Score]
  score --> rank[Rank]
  rank -->|brief| shortlist[/Approve shortlist/]
  rank -->|uploaded list| write[Write messages]
  rank -->|nobody left| report[Final report]
  shortlist --> write
  shortlist -->|nobody chosen| report
  write --> approve[/Approve messages/]
  approve --> send[Send or hand over]
  send --> wait[/Wait for replies/]
  wait -->|new replies| classify[Sort replies]
  classify --> contacts[Check contact details]
  contacts --> crm[Update records]
  crm --> wait
  wait -->|run closed| report
  report --> finish((End))
  classDef person fill:#fdf2d6,stroke:#b98900,color:#17211e
  class clarify,shortlist,approve,wait person
```

An uploaded list skips shortlist approval, because the agency has already chosen those people. Message approval is never skipped.

## Run statuses

| Status | Meaning | What to do |
|---|---|---|
| `queued`, `running` | Agents are working | Watch **Agent runs** |
| `waiting_clarification` | The brief lacks a niche or country | Answer the questions |
| `waiting_shortlist_approval` | Ranked, nobody contacted | Choose people in **Influencers** |
| `waiting_message_approval` | Drafts are ready | Approve in **Outreach**, then send |
| `waiting_responses` | Outreach done | Import replies, or close the run |
| `interrupted` | The server stopped during the run | **Resume** |
| `failed` | An error the run could not get past | Read the error, fix the cause, **Resume** |
| `completed`, `cancelled` | Finished | Late replies are still processed after completion |

## Message statuses

```mermaid
stateDiagram-v2
  [*] --> pending_approval
  pending_approval --> approved: approve
  pending_approval --> rejected: reject
  approved --> pending_approval: edit
  approved --> sending: send
  approved --> manual_required: no API route allowed
  sending --> sent
  sending --> failed
  failed --> sending: try again
  manual_required --> sent: sent by hand
  sent --> replied: reply received
  sent --> follow_up_required: date reached
  replied --> opted_out: asked to stop
```

## Sending, step by step

1. The fingerprint of the text must match the one that was approved.
2. The do-not-contact list is checked again.
3. Each messaging provider is asked whether it may contact this person now. If none may, the message becomes `manual_required`.
4. The status `sending` is saved **before** the provider is called.
5. The result is saved. A provider that clearly refused because of a rate limit is tried again. After a timeout or a crash the message is marked
   failed with a warning to check Instagram first, and is never sent again automatically.

## Replies

Replies arrive by CSV or Excel import, by hand, from the sample button, or from the Instagram webhook. A reply that was already imported is
ignored. Rows that match nobody who was contacted are listed with the reason.

| Category | Counts as positive |
|---|---|
| Interested, Shared Phone Number, Shared Email, Requesting More Information, Negotiating Pricing | Yes |
| Follow-up Required, Not Interested, Opted Out | No |

*No Response* is calculated from people who were contacted and have not replied. A person can change any category, and the change is logged.
