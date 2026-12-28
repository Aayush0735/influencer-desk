"""Vercel entry point for the public demo. See backend/app/demo.py."""

import os
import sys
from pathlib import Path

# Set before the app is imported, so the demo can never use a key, a database or a real messaging account.
os.environ.update(AI_MODE="rules", ANTHROPIC_API_KEY="", DATA_PROVIDERS="mock", OUTREACH_PROVIDERS="simulated", RETRY_BASE_SECONDS="0.05")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.demo import app  # noqa: E402

__all__ = ["app"]
