"""End-to-end UI integration tests using Streamlit AppTest for both RBAC portals."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from src.ai_engine import StructuredSupportOutput


def _patch_app_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    db_path = tmp_path / "apptest.db"
    monkeypatch.setenv("EDURESOLVE_DB_PATH", str(db_path))
    monkeypatch.setenv("EDURESOLVE_FORCE_DEMO_MODE", "true")
    monkeypatch.setenv("STUDENT_DEMO_NAME", "Aarav Sharma")
    monkeypatch.setenv("STUDENT_DEMO_EMAIL", "student.demo@eduresolve.edu")
    monkeypatch.setenv("STUDENT_DEMO_PASSWORD", "StudentTest!123")
    monkeypatch.setenv("EMPLOYEE_DEMO_NAME", "Anjali Verma")
    monkeypatch.setenv("EMPLOYEE_DEMO_EMAIL", "support.demo@eduresolve.edu")
    monkeypatch.setenv("EMPLOYEE_DEMO_PASSWORD", "EmployeeTest!123")
    return db_path


def test_ui_login_validation_and_full_student_employee_workflow(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_app_env(monkeypatch, tmp_path)
    # Ensure .env values don't override our test env vars in load_config
    import src.config as cfg_mod

    monkeypatch.setattr(cfg_mod, "ENV_PATH", tmp_path / "nonexistent.env")

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(app_path, default_timeout=15)
    at.run()
    assert not at.exception
    assert any("Sign In to Your Workspace" in sub.value for sub in at.subheader)

    # 1. Invalid login attempt shows error and stays on login screen
    at.text_input(key="login_email").set_value("student.demo@eduresolve.edu")
    at.text_input(key="login_password").set_value("WrongPass")
    at.button[0].click()
    at.run()
    assert not at.exception
    assert any("Invalid email address or password" in err.value for err in at.error)

    # 2. Mismatched role selector (student trying Support Employee login tab) is rejected
    at.radio(key="login_portal_choice").set_value("Support Employee").run()
    at.text_input(key="login_email").set_value("student.demo@eduresolve.edu")
    at.text_input(key="login_password").set_value("StudentTest!123")
    at.button[0].click().run()
    assert not at.exception
    assert any("registered as a Student" in err.value for err in at.error)

    # 3. Valid Student login -> lands on Student Portal (My Dashboard)
    at.radio(key="login_portal_choice").set_value("Student").run()
    at.text_input(key="login_email").set_value("student.demo@eduresolve.edu")
    at.text_input(key="login_password").set_value("StudentTest!123")
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["auth_user"].role == "student"
    student_nav = at.sidebar.radio(key="student_nav")
    assert "Overview Dashboard" not in student_nav.options
    assert "Analytics & Reports" not in student_nav.options

    # 4. Student navigates to AI Support Assistant & submits Academic query + Payment complaint
    at.sidebar.radio(key="student_nav").set_value("AI Support Assistant")
    at.run()
    assert not at.exception

    # Academic query -> auto-resolved
    at.text_area(key="assistant_query_input").set_value(
        "Where can I download lecture notes and DPP PDFs?"
    )
    at.button(key="FormSubmitter:student_support_form-Analyze & Resolve Query").click()
    at.run()
    assert not at.exception
    assert any("resolved automatically" in s.value for s in at.success)

    # Duplicate payment complaint -> auto-escalates and creates ticket
    at.text_area(key="assistant_query_input").set_value(
        "I was charged twice on my card for the same batch order today."
    )
    at.button(key="FormSubmitter:student_support_form-Analyze & Resolve Query").click()
    at.run()
    assert not at.exception
    outcome = at.session_state["last_query_outcome"]
    assert outcome.ticket is not None
    created_tid = outcome.ticket["ticket_id"]
    assert outcome.ticket["priority"] == "Urgent"

    # 5. Student checks My Support Tickets, My Query History, and Knowledge Base
    at.sidebar.radio(key="student_nav").set_value("My Support Tickets")
    at.run()
    assert not at.exception
    assert any(created_tid in exp.label for exp in at.expander)
    # Other student's ticket TKT-240103 must NOT appear
    assert not any("TKT-240103" in exp.label for exp in at.expander)

    at.sidebar.radio(key="student_nav").set_value("My Query History")
    at.run()
    assert not at.exception

    at.sidebar.radio(key="student_nav").set_value("Knowledge Base")
    at.run()
    assert not at.exception

    # 6. Student logs out -> session cleared cleanly
    at.sidebar.button(key="sidebar_logout_btn").click()
    at.run()
    assert not at.exception
    assert "auth_user" not in at.session_state

    # 7. Support Employee logs in -> lands on Employee Portal
    at.radio(key="login_portal_choice").set_value("Support Employee").run()
    at.text_input(key="login_email").set_value("support.demo@eduresolve.edu")
    at.text_input(key="login_password").set_value("EmployeeTest!123")
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["auth_user"].role == "employee"

    # Check Overview Dashboard, Analytics & Reports, Query History
    at.sidebar.radio(key="employee_nav").set_value("Analytics & Reports")
    at.run()
    assert not at.exception

    at.sidebar.radio(key="employee_nav").set_value("Query History")
    at.run()
    assert not at.exception

    # 8. Employee navigates to Support Tickets, moves ticket to In Progress then Resolved
    at.sidebar.radio(key="employee_nav").set_value("Support Tickets")
    at.run()
    assert not at.exception
    assert any(created_tid in exp.label for exp in at.expander)

    at.selectbox(key=f"status_sel_{created_tid}").set_value("Resolved")
    at.text_input(key=f"internal_notes_{created_tid}").set_value(
        "SECRET_INTERNAL_ARN_991827"
    )
    at.text_area(key=f"student_update_{created_tid}").set_value(
        "Duplicate charge confirmed and refund has been initiated."
    )
    at.button(key=f"FormSubmitter:update_ticket_{created_tid}-Save Ticket Update").click()
    at.run()
    assert not at.exception

    # 9. Employee logs out, Student logs back in & sees Resolved + student message, NOT internal note
    at.sidebar.button(key="sidebar_logout_btn").click()
    at.run()
    at.radio(key="login_portal_choice").set_value("Student")
    at.text_input(key="login_email").set_value("student.demo@eduresolve.edu")
    at.text_input(key="login_password").set_value("StudentTest!123")
    at.button[0].click()
    at.run()

    at.sidebar.radio(key="student_nav").set_value("My Support Tickets")
    at.run()
    assert not at.exception
    assert any(created_tid in exp.label and "Resolved" in exp.label for exp in at.expander)
    assert any("refund has been initiated" in s.value for s in at.success)
    all_text = " ".join(
        [m.value for m in at.markdown]
        + [s.value for s in at.success]
        + [c.value for c in at.caption]
    )
    assert "SECRET_INTERNAL_ARN_991827" not in all_text
