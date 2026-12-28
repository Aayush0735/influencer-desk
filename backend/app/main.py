import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import admin, auth, campaigns, executions, influencers, insights, messages, responses, samples, uploads, webhooks
from app.api.deps import DB
from app.config import get_settings
from app.integrations.outreach import build_outreach_providers
from app.providers.registry import build_providers
from app.workflows.runner import WorkflowRunner

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings().check()
    build_outreach_providers()  # fail at startup, not mid-campaign, when a provider name is wrong
    build_providers()
    app.state.runner = WorkflowRunner()
    if cut_off := app.state.runner.recover():
        log.warning("%s workflow runs were cut off and can be resumed", cut_off)
    yield
    app.state.runner.close()


app = FastAPI(title="Influencer Intelligence & Outreach Platform", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=get_settings().cors_list, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"], expose_headers=["Content-Disposition"]
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong on the server. The error was logged."}, status_code=500)


api = APIRouter(prefix="/api")
for module in (auth, campaigns, uploads, executions, influencers, messages, responses, insights, admin, samples, webhooks):
    api.include_router(module.router)


@api.get("/health", tags=["health"])
def health(db: DB) -> dict:
    db.execute(text("select 1"))
    return {"status": "ok"}


app.include_router(api)
