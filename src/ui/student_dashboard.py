"""Student Portal Dashboard: personalized metrics and recent support activity."""

from __future__ import annotations

import streamlit as st

from src.analytics_service import AnalyticsService
from src.authorization import AuthenticatedUser
from src.ui.styles import badge_html, render_metric_card, render_page_header


def render_student_dashboard_page(
    *,
    actor: AuthenticatedUser,
    analytics_service: AnalyticsService,
) -> None:
    render_page_header(
        kicker="Student Workspace",
        title=f"Welcome back, {actor.full_name}",
        subtitle=(
            "Track your submitted questions, AI-resolved answers, and personal support ticket status."
        ),
    )

    with st.container(border=True):
        batch_label = actor.department_or_batch or "Enrolled Student"
        st.markdown(
            f"{badge_html('Student Account', 'purple')}{badge_html(batch_label, 'navy')}",
            unsafe_allow_html=True,
        )
        st.markdown(
            f"**Signed in as:** {actor.full_name} (`{actor.email}`)"
        )

    metrics = analytics_service.get_student_metrics(actor)

    c1, c2, c3, c4, c5 = st.columns(5, gap="small")
    with c1:
        render_metric_card("My Total Queries", str(metrics["total_queries"]), "Submitted requests")
    with c2:
        render_metric_card("AI Resolved", str(metrics["ai_resolved"]), f"{metrics['resolution_rate']}% self-serve")
    with c3:
        render_metric_card("My Open Tickets", str(metrics["open_tickets"]), "Awaiting review")
    with c4:
        render_metric_card("In Progress", str(metrics["in_progress_tickets"]), "Active handling")
    with c5:
        render_metric_card("Resolved Tickets", str(metrics["resolved_tickets"]), "Closed cases")

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)

    with st.container(border=True):
        st.subheader("My Recent Support Activity")
        df = analytics_service.get_student_queries_df(actor, limit=10)
        if df.empty:
            st.info(
                "You have not submitted any support queries yet. Open **AI Support Assistant** "
                "in the sidebar to ask your first question."
            )
        else:
            recent = df.copy()
            recent["Outcome"] = recent.apply(
                lambda r: f"Escalated ({r['ticket_id']} · {r['ticket_status']})"
                if r["escalated"] and r["ticket_id"]
                else "AI Resolved",
                axis=1,
            )
            recent["Confidence"] = recent["confidence"].apply(lambda v: f"{int(round(v * 100))}%")
            display_df = recent[
                ["created_at", "category", "query_text", "Outcome", "Confidence"]
            ].rename(
                columns={
                    "created_at": "Timestamp (UTC)",
                    "category": "Category",
                    "query_text": "My Question",
                }
            )
            st.dataframe(
                display_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "My Question": st.column_config.TextColumn("My Question", width="large"),
                },
            )
