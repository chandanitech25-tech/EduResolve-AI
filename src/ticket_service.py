"""Automated ticket generation, priority assignment, and status lifecycle."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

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
    """Handles unique ticket ID generation, escalation creation, and updates."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def generate_unique_ticket_id(self) -> str:
        """Generate a collision-free human-readable ticket ID (e.g. EDU-2611-A4F9)."""
        date_part = datetime.now(timezone.utc).strftime("%y%m%d")
        for _ in range(25):
            suffix = secrets.token_hex(2).upper()
            candidate = f"EDU-{date_part}-{suffix}"
            if not self.db.ticket_exists(candidate):
                return candidate
        # Guaranteed fallback with 4 random bytes
        return f"EDU-{date_part}-{secrets.token_hex(4).upper()}"

    def escalate_query(
        self,
        *,
        query_id: int,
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

    def update_status(
        self,
        ticket_id: str,
        new_status: str,
        resolution_notes: str | None = None,
    ) -> bool:
        """Validate and apply a ticket status update."""
        if new_status not in TICKET_STATUSES:
            raise ValueError(f"Unsupported status '{new_status}'. Choose from {TICKET_STATUSES}.")
        return self.db.update_ticket_status(ticket_id, new_status, resolution_notes)
