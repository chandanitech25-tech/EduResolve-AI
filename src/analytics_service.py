"""RBAC-enforced analytics, query history, and CSV export service."""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.authorization import AuthenticatedUser, require_authenticated, require_employee
from src.database import DatabaseManager


class AnalyticsService:
    """Provides role-scoped metrics, query history, and authorized CSV exports."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def get_student_metrics(self, actor: AuthenticatedUser | None) -> dict[str, Any]:
        """Return metrics strictly for the logged-in student."""
        user = require_authenticated(actor)
        return self.db.get_metrics(user_id=user.user_id)

    def get_student_queries_df(
        self,
        actor: AuthenticatedUser | None,
        limit: int | None = None,
    ) -> pd.DataFrame:
        """Return query history belonging solely to the logged-in student."""
        user = require_authenticated(actor)
        return self.db.get_queries_df(limit=limit, user_id=user.user_id)

    def get_org_metrics(self, actor: AuthenticatedUser | None) -> dict[str, Any]:
        """Return organization-wide KPIs (Support Employee only)."""
        require_employee(actor)
        return self.db.get_metrics()

    def get_org_queries_df(
        self,
        actor: AuthenticatedUser | None,
        limit: int | None = None,
    ) -> pd.DataFrame:
        """Return organization-wide query history (Support Employee only)."""
        require_employee(actor)
        return self.db.get_queries_df(limit=limit)

    def get_org_tickets_df(self, actor: AuthenticatedUser | None) -> pd.DataFrame:
        """Return organization-wide tickets DataFrame (Support Employee only)."""
        require_employee(actor)
        return self.db.get_tickets_df()

    def export_org_queries_csv(
        self,
        actor: AuthenticatedUser | None,
        filtered_df: pd.DataFrame,
    ) -> bytes:
        """Export organization query history CSV (Support Employee only)."""
        require_employee(actor)
        export_cols = [
            "query_id",
            "created_at",
            "student_name",
            "student_email",
            "category",
            "query_text",
            "ai_response",
            "confidence",
            "resolved_by_ai",
            "escalated",
            "escalation_reason",
            "engine_mode",
            "is_synthetic",
            "ticket_id",
            "ticket_status",
            "ticket_priority",
        ]
        cols = [c for c in export_cols if c in filtered_df.columns]
        return filtered_df[cols].to_csv(index=False).encode("utf-8")
