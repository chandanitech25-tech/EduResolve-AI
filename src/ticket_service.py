"""Automated ticket generation, RBAC-enforced access, and status lifecycle."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from src.authorization import (
    AuthenticatedUser,
    require_authenticated,
    require_employee,
    require_ticket_access,
    sanitize_history_for_actor,
    sanitize_ticket_for_actor,
)
from src.config import TICKET_PRIORITIES, TICKET_STATUSES
from src.database import DatabaseManager

URGENT_TERMS: tuple[str, ...] = (
    "double payment",
    "charged twice",
    "duplicate",
    "exam today",
    "urgent",
    "fraud",
    "unauthorized",
)

HIGH_TERMS: tuple[str, ...] = (
    "debited",
    "deducted",
    "refund",
    "suspended",
    "blocked",
    "not activated",
    "crash",
    "black screen",
    "cannot login",
)


def determine_priority(category: str, query_text: str, escalation_reason: str = "") -> str:
    """Assign ticket priority based on urgency signals and query category."""
    combined = f"{query_text} {escalation_reason}".lower()

    if any(term in combined for term in URGENT_TERMS):
        return "Urgent"
    if any(term in combined for term in HIGH_TERMS) or category == "Payment":
        return "High"
    if category in {"Account", "Technical", "Course"}:
        return "Medium"
    return "Low"


class TicketService:
    """Handles unique ticket ID generation, RBAC-scoped reads, and status updates."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def generate_unique_ticket_id(self) -> str:
        """Generate a collision-free human-readable ticket ID (e.g. EDU-261126-A4F9)."""
        date_part = datetime.now(timezone.utc).strftime("%y%m%d")
        for _ in range(25):
            suffix = secrets.token_hex(2).upper()
            candidate = f"EDU-{date_part}-{suffix}"
            if not self.db.ticket_exists(candidate):
                return candidate
        return f"EDU-{date_part}-{secrets.token_hex(4).upper()}"

    def escalate_query(
        self,
        *,
        query_id: int,
        user_id: int | None = None,
        student_name: str,
        student_email: str,
        query_text: str,
        category: str,
        escalation_reason: str,
        priority_override: str | None = None,
    ) -> dict[str, str]:
        """Create and persist a support ticket for an unresolved or escalated query."""
        ticket_id = self.generate_unique_ticket_id()
        priority = (
            priority_override
            if priority_override in TICKET_PRIORITIES
            else determine_priority(category, query_text, escalation_reason)
        )
        clean_subject = query_text.strip().replace("\n", " ")
        if len(clean_subject) > 78:
            clean_subject = clean_subject[:75].rstrip() + "..."

        self.db.create_ticket(
            ticket_id=ticket_id,
            query_id=query_id,
            user_id=user_id,
            student_name=student_name,
            student_email=student_email,
            subject=clean_subject,
            description=query_text,
            category=category,
            priority=priority,
            status="Open",
            escalation_reason=escalation_reason or "Escalated for human support review",
        )
        return {
            "ticket_id": ticket_id,
            "priority": priority,
            "status": "Open",
            "category": category,
        }

    def list_tickets_for_user(
        self,
        actor: AuthenticatedUser | None,
        *,
        status: str = "All",
        category: str = "All",
        priority: str = "All",
        search: str = "",
    ) -> list[dict[str, Any]]:
        """List tickets strictly scoped to the authenticated user's role & ownership."""
        user = require_authenticated(actor)
        if user.role == "employee":
            return self.db.list_tickets(
                status=status,
                category=category,
                priority=priority,
                search=search,
            )
        rows = self.db.list_tickets(
            status=status,
            category=category,
            priority=priority,
            search=search,
            user_id=user.user_id,
        )
        return [sanitize_ticket_for_actor(user, row) for row in rows]

    def get_ticket_for_user(
        self,
        actor: AuthenticatedUser | None,
        ticket_id: str,
    ) -> dict[str, Any] | None:
        """Fetch a single ticket if authorized; raises AuthorizationError on cross-student access."""
        user = require_authenticated(actor)
        ticket = self.db.get_ticket(ticket_id)
        if ticket is None:
            return None
        require_ticket_access(user, ticket)
        return sanitize_ticket_for_actor(user, ticket)

    def get_ticket_history_for_user(
        self,
        actor: AuthenticatedUser | None,
        ticket_id: str,
    ) -> list[dict[str, Any]]:
        """Fetch status history for a ticket if authorized, redacting internal notes for students."""
        user = require_authenticated(actor)
        ticket = self.db.get_ticket(ticket_id)
        if ticket is None:
            return []
        require_ticket_access(user, ticket)
        history = self.db.get_ticket_history(ticket_id)
        return sanitize_history_for_actor(user, history)

    def update_ticket(
        self,
        actor: AuthenticatedUser | None,
        *,
        ticket_id: str,
        new_status: str,
        internal_notes: str | None = None,
        student_update: str | None = None,
    ) -> bool:
        """Employee-only ticket update with audit trail recording."""
        employee = require_employee(actor)
        if new_status not in TICKET_STATUSES:
            raise ValueError(f"Unsupported status '{new_status}'. Choose from {TICKET_STATUSES}.")
        return self.db.update_ticket_status(
            ticket_id,
            new_status,
            internal_notes=internal_notes,
            student_update=student_update,
            changed_by_user_id=employee.user_id,
            changed_by_name=employee.full_name,
            changed_by_role=employee.role,
        )

    def update_status(
        self,
        ticket_id: str,
        new_status: str,
        resolution_notes: str | None = None,
        *,
        actor: AuthenticatedUser | None = None,
        student_update: str | None = None,
    ) -> bool:
        """Backward-compatible wrapper requiring employee authorization when actor is supplied."""
        if actor is not None:
            return self.update_ticket(
                actor,
                ticket_id=ticket_id,
                new_status=new_status,
                internal_notes=resolution_notes,
                student_update=student_update,
            )
        if new_status not in TICKET_STATUSES:
            raise ValueError(f"Unsupported status '{new_status}'. Choose from {TICKET_STATUSES}.")
        return self.db.update_ticket_status(
            ticket_id,
            new_status,
            resolution_notes,
            student_update=student_update,
        )

    def export_tickets_csv(
        self,
        actor: AuthenticatedUser | None,
        *,
        status: str = "All",
        category: str = "All",
        priority: str = "All",
        search: str = "",
    ) -> bytes:
        """Export authorized ticket records as CSV (Support Employee only)."""
        employee = require_employee(actor)
        rows = self.list_tickets_for_user(
            employee,
            status=status,
            category=category,
            priority=priority,
            search=search,
        )
        return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")
