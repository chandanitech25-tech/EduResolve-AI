"""EduResolve AI — Multi-User Intelligent Student Support & Query Automation Platform."""

from __future__ import annotations

import html
import streamlit as st

from src.ai_engine import SupportAIEngine
from src.analytics_service import AnalyticsService
from src.auth import AuthService
from src.authorization import AuthenticatedUser
from src.config import load_config
from src.database import DatabaseManager
from src.knowledge_base import KnowledgeBase
from src.support_service import SupportPipeline
from src.ticket_service import TicketService
from src.ui.analytics import render_analytics_page
from src.ui.assistant import render_assistant_page
from src.ui.employee_history import render_employee_history_page
from src.ui.knowledge_base_page import render_knowledge_base_page
from src.ui.login import render_login_page
from src.ui.overview import render_overview_page
from src.ui.student_dashboard import render_student_dashboard_page
from src.ui.student_history import render_student_history_page
from src.ui.student_tickets import render_student_tickets_page
from src.ui.styles import inject_global_styles
from src.ui.tickets import render_tickets_page

STUDENT_PAGES = (
    "My Dashboard",
    "AI Support Assistant",
    "My Support Tickets",
    "My Query History",
    "Knowledge Base",
)

EMPLOYEE_PAGES = (
    "Overview Dashboard",
    "Support Tickets",
    "Knowledge Base",
    "Analytics & Reports",
    "Query History",
)


def _logout_and_clear_session() -> None:
    """Clear authenticated identity and transient user workspace state."""
    for key in list(st.session_state.keys()):
        if key in {
            "auth_user",
            "last_query_outcome",
            "assistant_query_input",
            "student_nav",
            "employee_nav",
        }:
            st.session_state.pop(key, None)
    st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="EduResolve AI | Student Support Automation",
        page_icon=":mortar_board:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_global_styles()

    config = load_config()
    db = DatabaseManager(config.db_path)
    db.seed_demo_data_if_empty()

    auth_service = AuthService(db=db)
    auth_service.ensure_configured_demo_users(config)
    if config.student_demo.email:
        db.backfill_synthetic_ownership(config.student_demo.email)

    kb = KnowledgeBase.from_json(config.faq_path)
    ai_engine = SupportAIEngine(config=config)
    ticket_service = TicketService(db=db)
    analytics_service = AnalyticsService(db=db)
    pipeline = SupportPipeline(
        kb=kb,
        ai_engine=ai_engine,
        db=db,
        ticket_service=ticket_service,
    )

    actor: AuthenticatedUser | None = st.session_state.get("auth_user")
    if actor is None:
        render_login_page(auth_service=auth_service, config=config)
        return

    with st.sidebar:
        st.markdown(
            """
            <div class="edu-sidebar-brand">
                <div class="edu-sidebar-title">EduResolve AI</div>
                <div class="edu-sidebar-tag">Intelligent Student Support</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        role_display = "Student" if actor.role == "student" else "Support Employee"
        st.markdown(
            f"""
            <div class="edu-user-card">
                <div class="edu-user-name">{html.escape(actor.full_name)}</div>
                <div class="edu-user-email">{html.escape(actor.email)}</div>
                <span class="edu-role-pill">{role_display}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if actor.role == "student":
            selected_page = st.radio(
                "Student Navigation",
                STUDENT_PAGES,
                label_visibility="collapsed",
                key="student_nav",
            )
        else:
            selected_page = st.radio(
                "Employee Navigation",
                EMPLOYEE_PAGES,
                label_visibility="collapsed",
                key="employee_nav",
            )

        st.markdown("<div style='height: 0.4rem;'></div>", unsafe_allow_html=True)
        if st.button("Logout", use_container_width=True, key="sidebar_logout_btn"):
            _logout_and_clear_session()

        if config.ai_configured:
            st.markdown(
                f"""
                <div class="edu-status-box">
                    <div><span class="edu-dot-green"></span><strong>Live AI Mode</strong></div>
                    <div style="margin-top:4px; color:#CBD5E1;">Model: <code>{config.gemini_model}</code></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                """
                <div class="edu-status-box">
                    <div><span class="edu-dot-amber"></span><strong>Demo Mode Active</strong></div>
                    <div style="margin-top:4px; color:#CBD5E1;">
                        Rule-based FAQ engine running. Add <code>GEMINI_API_KEY</code> to <code>.env</code> for live Gemini AI.
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown(
            """
            <div style="margin-top:1.25rem; font-size:0.74rem; color:#94A3B8; line-height:1.4;">
                Independent EdTech portfolio project.<br/>
                Not an official PhysicsWallah product.
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Role-based page dispatch (backend services also enforce authorization)
    if actor.role == "student":
        if selected_page == "My Dashboard":
            render_student_dashboard_page(actor=actor, analytics_service=analytics_service)
        elif selected_page == "AI Support Assistant":
            render_assistant_page(actor=actor, pipeline=pipeline, config=config)
        elif selected_page == "My Support Tickets":
            render_student_tickets_page(actor=actor, ticket_service=ticket_service)
        elif selected_page == "My Query History":
            render_student_history_page(actor=actor, analytics_service=analytics_service)
        elif selected_page == "Knowledge Base":
            render_knowledge_base_page(kb=kb)
    else:
        if selected_page == "Overview Dashboard":
            render_overview_page(
                actor=actor,
                analytics_service=analytics_service,
                kb=kb,
                config=config,
            )
        elif selected_page == "Support Tickets":
            render_tickets_page(
                actor=actor,
                analytics_service=analytics_service,
                ticket_service=ticket_service,
            )
        elif selected_page == "Knowledge Base":
            render_knowledge_base_page(kb=kb)
        elif selected_page == "Analytics & Reports":
            render_analytics_page(actor=actor, analytics_service=analytics_service)
        elif selected_page == "Query History":
            render_employee_history_page(actor=actor, analytics_service=analytics_service)


if __name__ == "__main__":
    main()
