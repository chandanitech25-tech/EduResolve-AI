"""Tests for automated ticket ID generation, priority rules, and status lifecycle."""

from __future__ import annotations

from pathlib import Path
import pytest

from src.database import DatabaseManager
from src.ticket_service import TicketService, determine_priority


def test_determine_priority_rules() -> None:
    assert determine_priority("Payment", "I was charged twice on my card") == "Urgent"
    assert determine_priority("Payment", "Money debited but batch not activated") == "High"
    assert determine_priority("Account", "Cannot change my email address") == "Medium"
    assert determine_priority("Other", "What are your support hours?") == "Low"


def test_ticket_generation_uniqueness_and_status_updates(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "tickets.db")
    service = TicketService(db)

    q1 = db.log_query(
        student_name="Test Student",
        student_email="test@student.demo",
        query_text="Double payment charged on order",
        category="Payment",
        ai_response="Escalated to finance",
        sources=[],
        confidence=0.85,
        resolved_by_ai=False,
        escalated=True,
        escalation_reason="Duplicate charge",
    )
    q2 = db.log_query(
        student_name="Test Student 2",
        student_email="test2@student.demo",
        query_text="Account suspended",
        category="Account",
        ai_response="Escalated to security",
        sources=[],
        confidence=0.80,
        resolved_by_ai=False,
        escalated=True,
        escalation_reason="Security review",
    )

    t1 = service.escalate_query(
        query_id=q1,
        student_name="Test Student",
        student_email="test@student.demo",
        query_text="Double payment charged on order",
        category="Payment",
        escalation_reason="Duplicate charge",
    )
    t2 = service.escalate_query(
        query_id=q2,
        student_name="Test Student 2",
        student_email="test2@student.demo",
        query_text="Account suspended",
        category="Account",
        escalation_reason="Security review",
    )

    assert t1["ticket_id"] != t2["ticket_id"]
    assert t1["ticket_id"].startswith("EDU-")
    assert t1["priority"] == "Urgent"
    assert t1["status"] == "Open"

    assert service.update_status(t1["ticket_id"], "In Progress", "Checked gateway log")
    fetched = db.get_ticket(t1["ticket_id"])
    assert fetched is not None
    assert fetched["status"] == "In Progress"
    assert fetched["resolution_notes"] == "Checked gateway log"

    assert service.update_status(t1["ticket_id"], "Resolved", "Refund processed")
    fetched_resolved = db.get_ticket(t1["ticket_id"])
    assert fetched_resolved is not None
    assert fetched_resolved["status"] == "Resolved"

    with pytest.raises(ValueError):
        service.update_status(t1["ticket_id"], "InvalidStatus")
