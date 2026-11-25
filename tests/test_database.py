"""Tests for SQLite DatabaseManager persistence, filtering, metrics, and seeding."""

from __future__ import annotations

from pathlib import Path

from src.database import DatabaseManager


def test_database_logging_metrics_and_filtering(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test_edu.db")

    q_resolved = db.log_query(
        student_name="Asha",
        student_email="asha@demo.edu",
        query_text="How to download notes?",
        category="Academic",
        ai_response="Click the Notes tab.",
        sources=[{"id": "FAQ-001", "score": 0.9}],
        confidence=0.91,
        resolved_by_ai=True,
        escalated=False,
    )
    q_esc = db.log_query(
        student_name="Rohan",
        student_email="rohan@demo.edu",
        query_text="Refund request for batch",
        category="Payment",
        ai_response="Escalated to billing.",
        sources=[{"id": "FAQ-013", "score": 0.85}],
        confidence=0.84,
        resolved_by_ai=False,
        escalated=True,
        escalation_reason="Refund requires verification",
    )
    db.create_ticket(
        ticket_id="EDU-TEST-0001",
        query_id=q_esc,
        student_name="Rohan",
        student_email="rohan@demo.edu",
        subject="Refund request for batch",
        description="Refund request for batch",
        category="Payment",
        priority="High",
        status="Open",
        escalation_reason="Refund requires verification",
    )

    assert q_resolved > 0
    metrics = db.get_metrics()
    assert metrics["total_queries"] == 2
    assert metrics["ai_resolved"] == 1
    assert metrics["escalated_queries"] == 1
    assert metrics["resolution_rate"] == 50.0
    assert metrics["open_tickets"] == 1

    filtered = db.list_tickets(status="Open", category="Payment", search="Rohan")
    assert len(filtered) == 1
    assert filtered[0]["ticket_id"] == "EDU-TEST-0001"

    df = db.get_queries_df()
    assert len(df) == 2
    assert set(df["category"]) == {"Academic", "Payment"}


def test_seed_demo_data_is_idempotent(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "seed.db")
    assert db.seed_demo_data_if_empty() is True
    metrics = db.get_metrics()
    first_count = metrics["total_queries"]
    assert first_count >= 10
    assert metrics["synthetic_queries"] == first_count
    assert metrics["live_queries"] == 0

    df = db.get_queries_df()
    assert set(df["engine_mode"]) == {"synthetic_demo"}
    assert (df["is_synthetic"] == 1).all()

    assert db.seed_demo_data_if_empty() is False
    assert db.get_metrics()["total_queries"] == first_count
