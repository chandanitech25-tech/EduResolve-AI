"""Knowledge Base page: browse, filter, and test retrieval over student FAQs."""

from __future__ import annotations

import streamlit as st

from src.config import CATEGORIES
from src.knowledge_base import KnowledgeBase
from src.ui.styles import badge_html, render_page_header


def render_knowledge_base_page(*, kb: KnowledgeBase) -> None:
    render_page_header(
        kicker="Grounded Policy Repository",
        title="Knowledge Base",
        subtitle=(
            f"Browse {len(kb.faqs)} verified synthetic student support FAQs and test live "
            "TF-IDF retrieval scoring."
        ),
    )

    tab_browse, tab_test = st.tabs(["Browse FAQ Articles", "Test Retrieval Engine"])

    with tab_browse:
        c1, c2 = st.columns([2.2, 1.0])
        with c1:
            search_text = st.text_input(
                "Search Knowledge Base",
                placeholder="Search keywords (e.g., DPP, buffering, refund, OTP, certificate)...",
            )
        with c2:
            category = st.selectbox("Filter by Category", ["All", *CATEGORIES])

        filtered = kb.filter_faqs(category=category, search_text=search_text)
        st.markdown(f"Displaying **{len(filtered)}** of **{len(kb.faqs)}** verified articles")

        if not filtered:
            st.info("No FAQ articles match your search criteria.")
        else:
            for faq in filtered:
                cat_pill = badge_html(faq.category, "purple")
                action_pill = (
                    badge_html("Requires Human Review", "amber")
                    if faq.requires_human_action
                    else badge_html("Self-Serve / AI Resolvable", "green")
                )
                with st.expander(f"[{faq.id}] {faq.title} — {faq.category}"):
                    st.markdown(f"{cat_pill}{action_pill}", unsafe_allow_html=True)
                    st.markdown(f"**Student Question:** {faq.question}")
                    st.markdown(f"**Verified Answer:** {faq.answer}")
                    st.caption(f"Index Tags: {', '.join(faq.tags)}")

    with tab_test:
        st.markdown(
            "Enter any student phrasing to inspect which Knowledge Base articles are retrieved "
            "and their cosine + tag relevance scores before LLM generation."
        )
        probe = st.text_input(
            "Test Retrieval Query",
            placeholder="e.g., money got cut from my bank account twice",
        )
        if probe.strip():
            matches = kb.retrieve(probe, top_k=5)
            if not matches:
                st.warning("No matching FAQs found above zero similarity. Query would auto-escalate.")
            else:
                for item in matches:
                    pct = int(round(item.score * 100))
                    st.markdown(
                        f"- **[{item.faq.id}] {item.faq.title}** (`{item.faq.category}`) — "
                        f"Score: **{pct}%** · Matched terms: `{', '.join(item.matched_terms)}`"
                    )
