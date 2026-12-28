# Influencer Desk

An influencer research and outreach platform for marketing agencies. Nine agents, coordinated by one LangGraph workflow, take either
a list of Instagram handles or a client brief, and turn it into scored influencers, personalised messages, sorted replies and reports.
A person approves the shortlist and every message.

**[See the architecture and try the live demo](https://influencer-desk-sooty.vercel.app)** (fictional data, no sign-in, nothing is sent)

**It runs with no API keys.** Without credentials it uses a simulated dataset and an offline rules engine, and labels both on screen.

| | |
|---|---|
| Backend | Python 3.11+, FastAPI, LangGraph, LangChain, Pydantic, SQLAlchemy, Alembic, PostgreSQL |
| Dashboard | React 19, TypeScript, Tailwind CSS, TanStack Query, Vite |
| Language model | Claude (`claude-opus-5-6` by default, set by `ANTHROPIC_MODEL`), or the offline rules engine |

More detail: [public demo](docs/demo.md) · [improved specification](docs/spec.md) · [architecture](docs/architecture.md) · [workflows](docs/workflows.md) · [integrations](docs/integrations.md)

## Install

### Windows, without Docker

You need Python 3.12, Node.js 20+ and PostgreSQL 14+ (only its programs; an existing PostgreSQL server is not touched).

```powershell
.\scripts\setup.ps1
```

```powershell
.\scripts\dev.ps1
```

Open <http://localhost:5173>. If PowerShell blocks the scripts, start them with `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`.

Setup creates a private database in `.pgdata` on port 5544, generates secrets in `backend/.env`, installs dependencies, runs the migrations
and creates demo users. It is safe to run again.

### Docker

```sh
sh scripts/new-env.sh        # Windows: .\scripts\new-env.ps1
docker compose up --build
```

Open <http://localhost:8080>.

### macOS or Linux, without Docker

```sh
sh scripts/new-env.sh        # then point DATABASE_URL in backend/.env at your PostgreSQL
cd backend && python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt -c requirements.lock
alembic upgrade head && python -m app.seed
uvicorn app.main:app --port 8000
# in a second terminal
cd frontend && npm install && npm run dev
```

### Sign in

| Account | Can do |
|---|---|
| `manager@agency.example.com` | Run campaigns. Use this one for the demos. |
| `admin@agency.example.com` | Also manage people, erase data, read the audit log |
| `viewer@agency.example.com` | Read only, with contact details masked |

All three use the `SEED_PASSWORD` from `backend/.env`. Demo users cannot be created when `ENVIRONMENT=production`; use
`python -m app.create_admin` there.

## Demo A: a list you already have

1. **Campaigns → New campaign.** Name it, choose *Summer fashion, India* under *Use a sample brief*, then **Save, then upload a list**.
2. Click **Use the sample list of 30 simulated handles**. Check the preview and the validation result, then **Process 30 influencers**.
   To see duplicates and invalid rows caught, upload `sample_data/sample_influencers_messy.xlsx` instead.
3. In **Outreach**, read the drafts. Edit one, reject one, then **Approve all**, **Send**, and **Start outreach**.
   One send fails on purpose. **Try again** succeeds.
4. In **Replies and contacts**, click **Load sample replies**. Replies are sorted, and phone numbers and emails are extracted and checked.
5. Click **Close run and report**, then open **Reports** and download Excel or CSV.

## Demo B: start from a brief

1. **New campaign**, choose the *Vague brief* sample, then **Save and find influencers**. The run stops and asks for the missing details.
   Any other sample brief skips this step.
2. Answer the questions. Influencers are found, enriched, scored and ranked.
3. In **Influencers**, look at scores and flags, change the selection, then **Approve and write messages**.
4. Continue from step 3 of Demo A.

Watch **Agent runs** at any point. You can also stop the server while a run waits, start it again, and carry on.

## Use real services

Add credentials to `backend/.env` and restart. [docs/integrations.md](docs/integrations.md) has the details.

| To get | Set | You need |
|---|---|---|
| Claude for reading and writing | `ANTHROPIC_API_KEY` | A Claude Console account with credit. The default model requires 30-day data retention. |
| Public data for known Business and Creator accounts | `DATA_PROVIDERS=csv,meta` and `META_ACCESS_TOKEN`, `META_IG_USER_ID` | A Meta app with reviewed permissions |
| Real influencer search | `DATA_PROVIDERS=csv,third_party` and `THIRD_PARTY_*` | A contract with a data vendor |
| Replies through the API | `OUTREACH_PROVIDERS=meta` and `META_MESSAGING_*` | A Meta app with reviewed messaging permissions |

**First contact with a real person is always manual.** Instagram's API only lets a business answer someone who wrote first, within 24 hours.
The app prepares and tracks each message; someone sends it from the brand's own account and clicks *I sent it myself*.

## Tests

```powershell
cd backend; .venv\Scripts\python -m pytest
```

```powershell
cd frontend; npm run typecheck; npm run lint; npm run build
```

The backend tests use the real `influencer_test` database and erase it on each run. They refuse any database whose name does not end in `_test`.

## What has been tested

| Tested | Not tested |
|---|---|
| First-time setup on Windows, and both demos in the browser on desktop and phone sizes | Claude with a live key. The request format is checked against a local stand-in server. |
| All three roles | Meta Business Discovery, messaging and webhooks with a live app. Built from Meta's documentation and tested against fake responses. |
| Crash, restart and resume, duplicate sends, failed providers, opt-outs | Any third-party data vendor |
| 500 uploaded influencers end to end with the offline engine: about 23 seconds, plus time for approval | Running the Docker images. Only the compose file is validated. macOS and Linux setup is also untested. |

## Known limitations

- **One API process.** Workflow threads live inside it, so do not start several `uvicorn` workers. State is in PostgreSQL, so a restart loses nothing.
- **Search is only as good as its source.** Without a vendor, search covers uploaded and simulated profiles. Meta has no influencer search.
- **Offline rules are simple.** They know a fixed list of niches, places and phrases, mainly in English. Claude handles free text better.
- **Engagement benchmarks are rules of thumb**, not published research. A minimum in the brief replaces them.
- **"Valid format" is not "verified".** Nobody is called or emailed. A person confirms a contact after reaching it.
- **No scheduled sending and no automatic follow-ups.** Follow-up dates are reminders.
- **Retention runs on request.** An administrator starts it in Settings; schedule `POST /api/retention/purge` for automatic runs.
- **No single sign-on, password reset by email or two-factor sign-in.**

## Future improvements

1. A worker queue, so several API servers can share the load
2. Scheduled follow-ups with approval, and email as a second channel for people who shared an address
3. The Message Batches API for large lists, at lower cost
4. Learning from outcomes: compare scores with replies and suggest better weights
5. Campaign results: posts, reach and cost per creator
6. Single sign-on and a scheduled retention job

## Project layout

```
backend/app/agents        the agents' reasoning
backend/app/workflows     LangGraph graph, state, nodes and runner
backend/app/providers     influencer data sources behind one interface
backend/app/integrations  messaging providers and API error handling
backend/app/services      language model access, messages, CRM, reports, retention
backend/app/api           REST API (interactive docs at http://127.0.0.1:8000/docs)
backend/migrations        database schema
frontend/src              dashboard
sample_data               simulated profiles, lists, replies and briefs
scripts                   setup and start scripts
```
