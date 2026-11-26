"""Automated tests for authentication, bcrypt hashing, RBAC, isolation, and E2E workflow."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import EMPLOYEE_PAGES, STUDENT_PAGES
from src.ai_engine import StructuredSupportOutput, SupportAIEngine
from src.analytics_service import AnalyticsService
from src.auth import AuthService, hash_password, verify_password
from src.authorization import AuthenticatedUser, AuthorizationError
from src.config import AppConfig, DEFAULT_FAQ_PATH, DemoAccountConfig
from src.database import DatabaseManager
from src.knowledge_base import KnowledgeBase
from src.support_service import SupportPipeline
from src.ticket_service import TicketService


class _FakeInteractions:
    def __init__(self, responses: list[StructuredSupportOutput]) -> None:
        self._responses = list(responses)

    def create(self, **kwargs):  # type: ignore[no-untyped-def]
        payload = self._responses.pop(0)
        return SimpleNamespace(output_text=payload.model_dump_json())


class _FakeClient:
    def __init__(self, responses: list[StructuredSupportOutput]) -> None:
        self.interactions = _FakeInteractions(responses)


def _setup_env(tmp_path: Path, responses: list[StructuredSupportOutput] | None = None):
    db_path = tmp_path / "rbac.db"
    db = DatabaseManager(db_path)
    auth = AuthService(db)

    student_a_id = db.upsert_user(
        full_name="Student One",
        email="student1@eduresolve.test",
        password_hash=hash_password("StudentPass#1"),
        role="student",
        department_or_batch="JEE 2026",
    )
    student_b_id = db.upsert_user(
        full_name="Student Two",
        email="student2@eduresolve.test",
        password_hash=hash_password("StudentPass#2"),
        role="student",
        department_or_batch="NEET 2026",
    )
    emp_id = db.upsert_user(
        full_name="Support Lead",
        email="employee@eduresolve.test",
        password_hash=hash_password("EmployeePass#1"),
        role="employee",
        department_or_batch="Operations",
    )

    cfg = AppConfig(
        gemini_api_key="fake-key" if responses is not None else "",
        gemini_model="gemini-3.5-flash-lite",
        db_path=db_path,
        faq_path=DEFAULT_FAQ_PATH,
        demo_mode_forced=False,
        student_demo=DemoAccountConfig("Student One", "student1@eduresolve.test", "StudentPass#1", "student", "JEE"),
        employee_demo=DemoAccountConfig("Support Lead", "employee@eduresolve.test", "EmployeePass#1", "employee", "Ops"),
    )
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    ticket_service = TicketService(db)
    analytics_service = AnalyticsService(db)
    ai_engine = SupportAIEngine(
        config=cfg,
        client=_FakeClient(responses) if responses is not None else None,
    )
    pipeline = SupportPipeline(
        kb=kb,
        ai_engine=ai_engine,
        db=db,
        ticket_service=ticket_service,
    )
    return {
        "db": db,
        "auth": auth,
        "ticket_service": ticket_service,
        "analytics_service": analytics_service,
        "pipeline": pipeline,
        "student_a_id": student_a_id,
        "student_b_id": student_b_id,
        "emp_id": emp_id,
    }


def test_bcrypt_hashing_and_login_validation(tmp_path: Path) -> None:
    env = _setup_env(tmp_path)
    auth: AuthService = env["auth"]

    stored = env["db"].get_user_by_email("student1@eduresolve.test")
    assert stored is not None
    assert stored["password_hash"] != "StudentPass#1"
    assert verify_password("StudentPass#1", stored["password_hash"]) is True
    assert verify_password("WrongPass", stored["password_hash"]) is False

    # Valid student login
    ok_student = auth.authenticate(
        email="student1@eduresolve.test",
        password="StudentPass#1",
        expected_role="student",
    )
    assert ok_student.success is True
    assert ok_student.user is not None
    assert ok_student.user.role == "student"

    # Invalid password
    bad_pw = auth.authenticate(
        email="student1@eduresolve.test",
        password="WrongPassword",
        expected_role="student",
    )
    assert bad_pw.success is False
    assert "Invalid email address or password" in bad_pw.error_message

    # Untrusted UI role selector cannot escalate a student into employee
    escalated_attempt = auth.authenticate(
        email="student1@eduresolve.test",
        password="StudentPass#1",
        expected_role="employee",
    )
    assert escalated_attempt.success is False
    assert "registered as a Student" in escalated_attempt.error_message


def test_role_navigation_constants_separation() -> None:
    assert "Overview Dashboard" not in STUDENT_PAGES
    assert "Analytics & Reports" not in STUDENT_PAGES
    assert "My Support Tickets" in STUDENT_PAGES
    assert "Overview Dashboard" in EMPLOYEE_PAGES
    assert "Analytics & Reports" in EMPLOYEE_PAGES


def test_backend_authorization_blocks_student_from_employee_operations(tmp_path: Path) -> None:
    env = _setup_env(tmp_path)
    auth: AuthService = env["auth"]
    ticket_service: TicketService = env["ticket_service"]
    analytics: AnalyticsService = env["analytics_service"]
    pipeline: SupportPipeline = env["pipeline"]

    student_a = auth.authenticate(email="student1@eduresolve.test", password="StudentPass#1").user
    student_b = auth.authenticate(email="student2@eduresolve.test", password="StudentPass#2").user
    assert student_a is not None and student_b is not None

    # Student B submits a payment ticket
    outcome_b = pipeline.handle_query(
        actor=student_b,
        query_text="I was charged twice for my batch order",
    )
    assert outcome_b.ticket is not None
    ticket_b_id = outcome_b.ticket["ticket_id"]

    # Unauthenticated access rejected
    with pytest.raises(AuthorizationError):
        ticket_service.list_tickets_for_user(None)
    with pytest.raises(AuthorizationError):
        analytics.get_org_metrics(None)

    # Student A cannot read Student B's ticket, history, or org analytics/exports
    assert ticket_service.list_tickets_for_user(student_a) == []
    with pytest.raises(AuthorizationError):
        ticket_service.get_ticket_for_user(student_a, ticket_b_id)
    with pytest.raises(AuthorizationError):
        ticket_service.get_ticket_history_for_user(student_a, ticket_b_id)
    with pytest.raises(AuthorizationError):
        ticket_service.update_ticket(
            student_a,
            ticket_id=ticket_b_id,
            new_status="Resolved",
            student_update="Hacked",
        )
    with pytest.raises(AuthorizationError):
        ticket_service.export_tickets_csv(student_a)
    with pytest.raises(AuthorizationError):
        analytics.get_org_metrics(student_a)
    with pytest.raises(AuthorizationError):
        analytics.get_org_queries_df(student_a)
    with pytest.raises(AuthorizationError):
        analytics.export_org_queries_csv(student_a, analytics.get_student_queries_df(student_a))


def test_complete_end_to_end_student_ai_employee_student_workflow(tmp_path: Path) -> None:
    responses = [
        StructuredSupportOutput(
            category="Academic",
            answer="Open My Batches > Notes or DPP tab to download lecture PDFs.",
            is_answer_supported=True,
            needs_escalation=False,
            escalation_reason="",
            confidence=0.95,
            cited_faq_ids=["FAQ-001"],
        ),
        StructuredSupportOutput(
            category="Payment",
            answer="Duplicate charges are reviewed by Finance. Creating a support ticket now.",
            is_answer_supported=True,
            needs_escalation=True,
            escalation_reason="Duplicate payment requires Finance verification",
            confidence=0.91,
            cited_faq_ids=["FAQ-012"],
        ),
    ]
    env = _setup_env(tmp_path, responses=responses)
    auth: AuthService = env["auth"]
    pipeline: SupportPipeline = env["pipeline"]
    ticket_service: TicketService = env["ticket_service"]
    analytics: AnalyticsService = env["analytics_service"]

    # Step 1: Student logs in
    student = auth.authenticate(
        email="student1@eduresolve.test",
        password="StudentPass#1",
        expected_role="student",
    ).user
    assert student is not None

    # Step 2-3: Student submits academic query -> Gemini resolves automatically
    res_academic = pipeline.handle_query(
        actor=student,
        query_text="Where can I download lecture notes and DPP PDFs?",
    )
    assert res_academic.generation.engine_mode == "gemini"
    assert res_academic.generation.is_supported is True
    assert res_academic.ticket is None

    # Step 4-5: Student submits duplicate payment complaint -> ticket generated
    res_payment = pipeline.handle_query(
        actor=student,
        query_text="I was charged twice on my card for the same batch order.",
    )
    assert res_payment.ticket is not None
    tid = res_payment.ticket["ticket_id"]
    assert res_payment.ticket["priority"] == "Urgent"
    assert res_payment.ticket["status"] == "Open"

    # Step 6: Ticket appears in student's My Support Tickets
    my_tickets = ticket_service.list_tickets_for_user(student)
    assert len(my_tickets) == 1
    assert my_tickets[0]["ticket_id"] == tid

    # Step 7-8: Student logs out (session cleared) and Support Employee logs in
    employee = auth.authenticate(
        email="employee@eduresolve.test",
        password="EmployeePass#1",
        expected_role="employee",
    ).user
    assert employee is not None

    # Step 9-10: Employee locates ticket and moves Open -> In Progress
    emp_tickets = ticket_service.list_tickets_for_user(employee, search=tid)
    assert len(emp_tickets) == 1
    assert ticket_service.update_ticket(
        employee,
        ticket_id=tid,
        new_status="In Progress",
        internal_notes="Verified Razorpay gateway dual authorization.",
        student_update="Our billing team has located the duplicate debit and initiated verification.",
    )

    # Step 11: Employee marks ticket as Resolved with student-visible resolution message
    assert ticket_service.update_ticket(
        employee,
        ticket_id=tid,
        new_status="Resolved",
        internal_notes="Refund ARN #991827 processed.",
        student_update="Your duplicate payment refund has been processed and will reflect in 5-7 business days.",
    )

    # Employee CSV export works
    csv_bytes = ticket_service.export_tickets_csv(employee)
    assert tid.encode("utf-8") in csv_bytes

    # Step 12: Student logs in again -> sees Resolved status & student_update, NOT internal_notes
    student_relogin = auth.authenticate(
        email="student1@eduresolve.test",
        password="StudentPass#1",
        expected_role="student",
    ).user
    assert student_relogin is not None
    tracked = ticket_service.get_ticket_for_user(student_relogin, tid)
    assert tracked is not None
    assert tracked["status"] == "Resolved"
    assert "5-7 business days" in tracked["student_update"]
    assert tracked["internal_notes"] == ""  # Redacted from student!

    # History preserves full audit trail for employee while redacting internal_note for student
    emp_hist = ticket_service.get_ticket_history_for_user(employee, tid)
    stu_hist = ticket_service.get_ticket_history_for_user(student_relogin, tid)
    assert len(emp_hist) == 3  # Open -> In Progress -> Resolved
    assert emp_hist[-1]["changed_by_name"] == "Support Lead"
    assert "ARN #991827" in emp_hist[-1]["internal_note"]
    assert stu_hist[-1]["internal_note"] == ""

    # Student metrics reflect their 2 queries & 1 resolved ticket
    s_metrics = analytics.get_student_metrics(student_relogin)
    assert s_metrics["total_queries"] == 2
    assert s_metrics["ai_resolved"] == 1
    assert s_metrics["resolved_tickets"] == 1


def test_migration_preserves_existing_database_backup(tmp_path: Path) -> None:
    src_backup = Path("data/eduresolve.db.backup")
    if not src_backup.exists():
        pytest.skip("Backup database not present")
    migrated_path = tmp_path / "migrated.db"
    shutil.copy2(src_backup, migrated_path)

    db = DatabaseManager(migrated_path)
    auth = AuthService(db)
    db.upsert_user(
        full_name="Aarav Sharma",
        email="student.demo@eduresolve.edu",
        password_hash=hash_password("DemoPass#123"),
        role="student",
        is_synthetic=True,
    )
    db.backfill_synthetic_ownership("student.demo@eduresolve.edu")

    metrics = db.get_metrics()
    assert metrics["total_queries"] >= 12
    assert metrics["total_tickets"] >= 5
    student = auth.authenticate(email="student.demo@eduresolve.edu", password="DemoPass#123").user
    assert isinstance(student, AuthenticatedUser)
    student_queries = db.get_queries_df(user_id=student.user_id)
    assert not student_queries.empty
