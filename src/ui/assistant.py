"""AI Support Assistant page: natural language query submission & grounded resolution."""

from __future__ import annotations

import streamlit as st

from src.authorization import AuthenticatedUser
from src.config import AppConfig
from src.support_service import ProcessedQueryOutcome, SupportPipeline
from src.ui.styles import (
    badge_html,
    priority_variant,
    render_page_header,
)

SAMPLE_QUERIES: dict[str, str] = {
    "Academic DPP": "Where can I download the lecture PDF notes and DPP for today's Physics class?",
    "Video Buffering": "My recorded lecture video keeps buffering and lagging at 1080p on Wi-Fi.",
    "Payment Escalation": "Rs 4999 was debited from my UPI account 2 hours ago, but the batch is still not activated.",
    "Device Reset": "I lost my old phone and see maximum device limit reached on my laptop. How do I reset devices?",
    "Out-of-Scope": "Can you book an offline hostel room for me near the Kota bus stand?",
}


def render_assistant_page(
    *,
    actor: AuthenticatedUser,
    pipeline: SupportPipeline,
    config: AppConfig,
) -> None:
    render_page_header(
        kicker="Automated Student Desk",
        title="AI Support Assistant",
        subtitle=(
            "Submit a student query for automatic classification, Knowledge Base retrieval, "
            "grounded resolution, and intelligent ticket escalation."
        ),
    )

    if config.ai_configured:
        st.success(
            f"**Live AI Mode** — Connected to Google Gemini (`{config.gemini_model}`) "
            "with Knowledge Base grounding and anti-hallucination guardrails."
        )
    else:
        st.warning(
            "**Demo Mode (Rule-Based Fallback)** — `GEMINI_API_KEY` is not configured in `.env`. "
            "Queries are classified and answered deterministically using our TF-IDF Knowledge Base retriever "
            "with full ticket automation."
        )

    if "assistant_query_input" not in st.session_state:
        st.session_state["assistant_query_input"] = ""

    st.markdown("##### Quick-Fill Sample Queries")
    items = list(SAMPLE_QUERIES.items())
    for row_start in range(0, len(items), 3):
        row_items = items[row_start : row_start + 3]
        btn_cols = st.columns(3)
        for col, (label, sample_text) in zip(btn_cols, row_items):
            with col:
                if st.button(label, use_container_width=True, key=f"sample_{label}"):
                    st.session_state["assistant_query_input"] = sample_text

    with st.form("student_support_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        with col1:
            st.text_input(
                "Authenticated Student",
                value=actor.full_name,
                disabled=True,
                help="Populated automatically from your signed-in account.",
            )
        with col2:
            st.text_input(
                "Account Email",
                value=actor.email,
                disabled=True,
                help="Populated automatically from your signed-in account.",
            )

        query_text = st.text_area(
            "Student Query",
            key="assistant_query_input",
            height=120,
            placeholder="Describe the academic, technical, payment, account, or course issue...",
        )

        force_escalation = st.checkbox(
            "Also escalate to a human support specialist (create support ticket)",
            value=False,
        )

        submitted = st.form_submit_button(
            "Analyze & Resolve Query",
            type="primary",
            use_container_width=False,
        )

    if submitted:
        if not query_text.strip():
            st.error("Please enter a student support query before submitting.")
        else:
            with st.spinner("Retrieving verified FAQs and generating grounded response..."):
                try:
                    outcome = pipeline.handle_query(
                        actor=actor,
                        query_text=query_text,
                        force_escalation=force_escalation,
                    )
                    st.session_state["last_query_outcome"] = outcome
                except Exception as exc:
                    st.error(f"Unable to process query: {exc}")

    outcome: ProcessedQueryOutcome | None = st.session_state.get("last_query_outcome")
    if outcome is not None:
        _render_outcome(outcome)


def _render_outcome(outcome: ProcessedQueryOutcome) -> None:
    gen = outcome.generation

    if gen.fallback_notice:
        st.info(gen.fallback_notice)

    with st.container(border=True):
        mode_badge = (
            badge_html("Live AI Mode (Gemini)", "purple")
            if gen.engine_mode == "gemini"
            else badge_html("Demo Mode (Rule-Based)", "amber")
        )
        cat_badge = badge_html(f"Category: {gen.category}", "navy")
        conf_pct = int(round(gen.confidence * 100))
        conf_badge = badge_html(f"Confidence: {conf_pct}%", "blue")

        if outcome.ticket:
            status_badge = badge_html("Auto-Escalated", "red")
        else:
            status_badge = badge_html("AI Resolved", "green")

        st.markdown(
            f"{cat_badge}{status_badge}{mode_badge}{conf_badge}",
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height: 0.45rem;'></div>", unsafe_allow_html=True)

        st.markdown("#### Support Response")
        st.markdown(gen.answer)

        if outcome.ticket:
            t = outcome.ticket
            prio_badge = badge_html(f"Priority: {t['priority']}", priority_variant(t["priority"]))
            st.warning(
                f"**Support Ticket Created:** `{t['ticket_id']}` (Status: `{t['status']}`) — "
                f"{gen.escalation_reason}"
            )
            st.markdown(f"Assigned {prio_badge}", unsafe_allow_html=True)
        else:
            st.success(
                f"Query #{outcome.query_id} resolved automatically via verified Knowledge Base sources."
            )

    st.markdown("#### Knowledge Base Sources Used")
    if not outcome.retrieved_faqs:
        st.info(
            "No Knowledge Base FAQ met the relevance threshold. "
            "Response was blocked from guessing and escalated to human support."
        )
    else:
        cited_ids = set(gen.cited_faq_ids)
        for item in outcome.retrieved_faqs:
            is_cited = item.faq.id in cited_ids
            tag_label = "Cited in Answer" if is_cited else "Retrieved Context"
            score_pct = int(round(item.score * 100))
            with st.expander(
                f"[{item.faq.id}] {item.faq.title} — {item.faq.category} | Relevance: {score_pct}% ({tag_label})",
                expanded=is_cited,
            ):
                st.markdown(f"**Question:** {item.faq.question}")
                st.markdown(f"**Verified Answer:** {item.faq.answer}")
                if item.matched_terms:
                    st.caption(f"Matched index terms: {', '.join(item.matched_terms)}")
