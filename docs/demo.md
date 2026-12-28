# Public demo

The [public site](https://influencer-desk-sooty.vercel.app) shows the architecture at `/` and a working dashboard at `/demo`. Visitors need no account, and nothing is sent to anyone.

## What is real

| Part | Public demo | Full version |
|---|---|---|
| Dashboard | The same React pages | The same React pages |
| Agent logic | The same Python agents, in one stateless Vercel function ([`backend/app/demo.py`](../backend/app/demo.py)) | The same Python agents, run by LangGraph |
| Workflow, approvals and records | In the visitor's browser ([`workflow.ts`](../frontend/src/demo/workflow.ts), [`server.ts`](../frontend/src/demo/server.ts)) | LangGraph checkpoints and PostgreSQL |
| Reading and writing text | Offline rules engine | Claude, with the rules engine as backup |
| Influencers | 60 fictional profiles, or a small file of your own | Uploads, Meta or a data vendor |
| Sending | Simulated. A handle that is not in the fictional set is never sent to. | By hand first, then Meta's API for replies |

The full version needs a server that stays on, PostgreSQL and private keys, so it is not on Vercel. `docker compose up` runs it.

`api/index.py` clears the Claude key and allows only the simulated services before anything else loads, so the demo cannot spend money or
message a person, even if keys are added to the Vercel project by mistake. A file a visitor uploads is sent to the function to be read, is
not stored there, and stays in that visitor's browser until they press **Reset**.

## Show it in two minutes

1. On the architecture page, press **Play the run**, then click a step to see what it does and what happens when it fails.
2. Under **Give an agent something to read**, press **Opts out**, then type a reply of your own.
3. Open the live demo and press **Start from a brief**. About 35 creators are found, scored and ranked in a few seconds.
4. Press **Approve and write messages**. Edit one draft to show that editing withdraws its approval.
5. Press **Approve all**, **Send**, then **Start outreach**.
6. In **Replies and contacts**, press **Load sample replies**, then **Close run and report**.
7. Open **Agent runs** to show what each agent did and how long it took.

To show recovery, reload the page while a run is working. It is marked as interrupted, and **Resume** continues from the last saved step.

## Run it on your computer

After the normal setup, in two terminals:

```sh
backend/.venv/Scripts/python -m uvicorn api.index:app --port 8010   # macOS and Linux: backend/.venv/bin/python
```

```sh
npm --prefix frontend run dev:demo
```

Open <http://localhost:5174>.

## Deploy it

[`vercel.json`](../vercel.json) holds the build settings, and no environment variables are needed. The site was first deployed by uploading the
committed files, so a push does not update it yet. In the Vercel project, press **Connect Git** and choose this repository; from then on every
push to `main` deploys again. To deploy without connecting it, pack the committed files and drop the archive on the project's page in Vercel:

```sh
git archive --format=zip -o influencer-desk.zip HEAD
```
