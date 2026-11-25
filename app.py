"""EduResolve AI — Intelligent Student Support & Query Automation System."""

from __future__ import annotations

import streamlit as st

from src.ai_engine import SupportAIEngine
from src.config import load_config
from src.database import DatabaseManager
from src.knowledge_base import KnowledgeBase
from src.support_service import SupportPipeline
from src.ticket_service import TicketService
from src.ui.analytics import render_analytics_page
from src.ui.assistant import render_assistant_page
from src.ui.knowledge_base_page import render_knowledge_base_page
from src.ui.overview import render_overview_page
from src.ui.styles import inject_global_styles
from src.ui.tickets import render_tickets_page

PAGES = (
    "Overview",
    "AI Support Assistant",
    "Support Tickets",
    "Knowledge Base",
    "Analytics",
)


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

    kb = KnowledgeBase.from_json(config.faq_path)
    ai_engine = SupportAIEngine(config=config)
    ticket_service = TicketService(db=db)
    pipeline = SupportPipeline(
        kb=kb,
        ai_engine=ai_engine,
        db=db,
        ticket_service=ticket_service,
    )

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

        selected_page = st.radio(
            "Navigation",
            PAGES,
            label_visibility="collapsed",
        )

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
            <div style="margin-top:1.5rem; font-size:0.74rem; color:#94A3B8; line-height:1.4;">
                Independent EdTech portfolio project.<br/>
                Not an official PhysicsWallah product.
            </div>
            """,
            unsafe_allow_html=True,
        )

    if selected_page == "Overview":
        render_overview_page(db=db, kb=kb, config=config)
    elif selected_page == "AI Support Assistant":
        render_assistant_page(pipeline=pipeline, config=config)
    elif selected_page == "Support Tickets":
        render_tickets_page(db=db, ticket_service=ticket_service)
    elif selected_page == "Knowledge Base":
        render_knowledge_base_page(kb=kb)
    elif selected_page == "Analytics":
        render_analytics_page(db=db)


if __name__ == "__main__":
    main()
