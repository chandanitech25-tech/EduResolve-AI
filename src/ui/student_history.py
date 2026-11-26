"""Student Portal — My Query History (scoped solely to the logged-in student)."""

from __future__ import annotations

import streamlit as st

from src.analytics_service import AnalyticsService
from src.authorization import AuthenticatedUser
from src.config import CATEGORIES
from src.ui.styles import badge_html, render_page_header


def render_student_history_page(
    *,
    actor: AuthenticatedUser,
    analytics_service: AnalyticsService,
) -> None:
    render_page_header(
        kicker="Student Workspace",
        title="My Query History",
        subtitle=(
            "Review your previous support questions, AI-generated answers, categories, "
            "and ticket outcomes."
        ),
    )

    df = analytics_service.get_student_queries_df(actor)
    if df.empty:
        st.info(
            "You do not have any query history yet. Use **AI Support Assistant** to submit a question."
        )
        return

    c1, c2 = st.columns([2.0, 1.0])
    with c1:
        search = st.text_input(
            "Search My Queries",
            placeholder="Search by keyword or ticket ID...",
        )
    with c2:
        cat_filter = st.selectbox("Category", ["All", *CATEGORIES])

    filtered = df.copy()
    if cat_filter != "All":
        filtered = filtered[filtered["category"] == cat_filter]
    if search.strip():
        needle = search.strip().lower()
        mask = (
            filtered["query_text"].str.lower().str.contains(needle, na=False)
            | filtered["ai_response"].str.lower().str.contains(needle, na=False)
            | filtered["ticket_id"].str.lower().str.contains(needle, na=False)
        )
        filtered = filtered[mask]

    if filtered.empty:
        st.info("No queries match your selected filters.")
        return

    st.markdown(f"Showing **{len(filtered)}** query record(s)")
    for _, row in filtered.iterrows():
        outcome = (
            f"Escalated ({row['ticket_id']} · {row['ticket_status']})"
            if row["escalated"] and row["ticket_id"]
            else "AI Resolved"
        )
        cat_pill = badge_html(str(row["category"]), "navy")
        outcome_pill = badge_html(outcome, "amber" if row["escalated"] else "green")
        conf_pill = badge_html(f"Confidence: {int(round(float(row['confidence']) * 100))}%", "blue")

        with st.expander(
            f"[{row['created_at']} UTC] {str(row['query_text'])[:90]}",
            expanded=False,
        ):
            st.markdown(f"{cat_pill}{outcome_pill}{conf_pill}", unsafe_allow_html=True)
            st.markdown(f"**My Question:** {row['query_text']}")
            st.markdown(f"**Response:** {row['ai_response']}")
            if row["ticket_student_update"]:
                st.success(f"**Support Team Update:** {row['ticket_student_update']}")
