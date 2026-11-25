"""Configuration and constants for EduResolve AI."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# Load local .env if present (never raises if missing)
load_dotenv(dotenv_path=ENV_PATH, override=False)

CATEGORIES: tuple[str, ...] = (
    "Academic",
    "Technical",
    "Payment",
    "Account",
    "Course",
    "Other",
)

TICKET_STATUSES: tuple[str, ...] = ("Open", "In Progress", "Resolved")
TICKET_PRIORITIES: tuple[str, ...] = ("Low", "Medium", "High", "Urgent")

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_DB_PATH = BASE_DIR / "data" / "eduresolve.db"
DEFAULT_FAQ_PATH = BASE_DIR / "data" / "faqs.json"

# Retrieval and grounding thresholds
KB_TOP_K = 3
KB_MIN_RELEVANCE_SCORE = 0.16
AI_MIN_CONFIDENCE = 0.62


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration loaded from environment variables."""

    gemini_api_key: str
    gemini_model: str
    db_path: Path
    faq_path: Path
    demo_mode_forced: bool

    @property
    def ai_configured(self) -> bool:
        return bool(self.gemini_api_key.strip()) and not self.demo_mode_forced


def load_config(db_path: Path | None = None, faq_path: Path | None = None) -> AppConfig:
    """Load runtime configuration cleanly from .env and environment variables."""
    file_env = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    load_dotenv(dotenv_path=ENV_PATH, override=False)

    # Prefer non-empty .env value so saving a key into .env works immediately on reload
    raw_key = (file_env.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY", "")).strip()
    if raw_key in {"your_gemini_api_key_here", "YOUR_API_KEY", "replace-me"}:
        raw_key = ""

    model = (
        file_env.get("GEMINI_MODEL") or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    ).strip() or DEFAULT_GEMINI_MODEL
    # Prevent accidental use of deprecated legacy models
    if any(model.startswith(prefix) for prefix in ("gemini-1.", "gemini-2.0", "gemini-2.5")):
        model = DEFAULT_GEMINI_MODEL

    env_db = (file_env.get("EDURESOLVE_DB_PATH") or os.getenv("EDURESOLVE_DB_PATH", "")).strip()
    resolved_db = db_path or (Path(env_db) if env_db else DEFAULT_DB_PATH)
    resolved_faq = faq_path or DEFAULT_FAQ_PATH
    demo_flag = (
        file_env.get("EDURESOLVE_FORCE_DEMO_MODE")
        or os.getenv("EDURESOLVE_FORCE_DEMO_MODE", "")
    ).strip().lower()
    demo_forced = demo_flag in {"1", "true", "yes"}

    return AppConfig(
        gemini_api_key=raw_key,
        gemini_model=model,
        db_path=resolved_db,
        faq_path=resolved_faq,
        demo_mode_forced=demo_forced,
    )
