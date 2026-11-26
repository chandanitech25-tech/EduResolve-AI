"""Configuration and constants for EduResolve AI."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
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

USER_ROLES: tuple[str, ...] = ("student", "employee")
TICKET_STATUSES: tuple[str, ...] = ("Open", "In Progress", "Resolved")
TICKET_PRIORITIES: tuple[str, ...] = ("Low", "Medium", "High", "Urgent")

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_DB_PATH = BASE_DIR / "data" / "eduresolve.db"
DEFAULT_FAQ_PATH = BASE_DIR / "data" / "faqs.json"

# Retrieval and grounding thresholds
KB_TOP_K = 3
KB_MIN_RELEVANCE_SCORE = 0.16
AI_MIN_CONFIDENCE = 0.62

PLACEHOLDER_VALUES: frozenset[str] = frozenset(
    {
        "your_gemini_api_key_here",
        "YOUR_API_KEY",
        "replace-me",
        "replace_with_strong_student_demo_password",
        "replace_with_strong_employee_demo_password",
    }
)


def _read_streamlit_secret(key: str) -> str:
    """Safely read a secret from Streamlit st.secrets when running inside Streamlit."""
    if "streamlit" not in sys.modules:
        return ""
    try:
        import streamlit as st

        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        return ""
    return ""


def _resolve_setting(file_env: dict[str, str | None], key: str, default: str = "") -> str:
    """Resolve config value from .env -> os.environ -> st.secrets -> default."""
    raw = (file_env.get(key) or os.getenv(key) or _read_streamlit_secret(key) or default).strip()
    return "" if raw in PLACEHOLDER_VALUES else raw


@dataclass(frozen=True)
class DemoAccountConfig:
    """Credential configuration for a seeded synthetic demo account."""

    full_name: str
    email: str
    password: str
    role: str
    department_or_batch: str

    @property
    def is_configured(self) -> bool:
        return bool(self.email and self.password)


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration loaded from .env, env vars, or Streamlit Secrets."""

    gemini_api_key: str
    gemini_model: str
    db_path: Path
    faq_path: Path
    demo_mode_forced: bool
    student_demo: DemoAccountConfig = field(
        default_factory=lambda: DemoAccountConfig("Demo Student", "", "", "student", "")
    )
    employee_demo: DemoAccountConfig = field(
        default_factory=lambda: DemoAccountConfig("Demo Employee", "", "", "employee", "")
    )

    @property
    def ai_configured(self) -> bool:
        return bool(self.gemini_api_key.strip()) and not self.demo_mode_forced


def load_config(db_path: Path | None = None, faq_path: Path | None = None) -> AppConfig:
    """Load runtime configuration cleanly from .env, environment variables, and st.secrets."""
    file_env = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    load_dotenv(dotenv_path=ENV_PATH, override=False)

    raw_key = _resolve_setting(file_env, "GEMINI_API_KEY")
    model = _resolve_setting(file_env, "GEMINI_MODEL", DEFAULT_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL
    if any(model.startswith(prefix) for prefix in ("gemini-1.", "gemini-2.0", "gemini-2.5")):
        model = DEFAULT_GEMINI_MODEL

    env_db = _resolve_setting(file_env, "EDURESOLVE_DB_PATH")
    resolved_db = db_path or (Path(env_db) if env_db else DEFAULT_DB_PATH)
    resolved_faq = faq_path or DEFAULT_FAQ_PATH
    demo_forced = _resolve_setting(file_env, "EDURESOLVE_FORCE_DEMO_MODE").lower() in {
        "1",
        "true",
        "yes",
    }

    student_demo = DemoAccountConfig(
        full_name=_resolve_setting(file_env, "STUDENT_DEMO_NAME", "Aarav Sharma") or "Aarav Sharma",
        email=_resolve_setting(file_env, "STUDENT_DEMO_EMAIL").lower(),
        password=_resolve_setting(file_env, "STUDENT_DEMO_PASSWORD"),
        role="student",
        department_or_batch="Lakshya JEE 2026",
    )
    employee_demo = DemoAccountConfig(
        full_name=_resolve_setting(file_env, "EMPLOYEE_DEMO_NAME", "Anjali Verma") or "Anjali Verma",
        email=_resolve_setting(file_env, "EMPLOYEE_DEMO_EMAIL").lower(),
        password=_resolve_setting(file_env, "EMPLOYEE_DEMO_PASSWORD"),
        role="employee",
        department_or_batch="Student Support Operations",
    )

    return AppConfig(
        gemini_api_key=raw_key,
        gemini_model=model,
        db_path=resolved_db,
        faq_path=resolved_faq,
        demo_mode_forced=demo_forced,
        student_demo=student_demo,
        employee_demo=employee_demo,
    )
