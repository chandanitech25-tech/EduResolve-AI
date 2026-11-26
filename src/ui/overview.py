"""Employee Overview Dashboard: operational KPIs, charts, and recent activity."""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics_service import AnalyticsService
from src.authorization import AuthenticatedUser
from src.config import AppConfig
from src.knowledge_base import KnowledgeBase
from src.ui.styles import (
    NAVY_900,
    PURPLE_600,
    render_metric_card,
    render_page_header,
)


def render_overview_page(
    *,
    actor: AuthenticatedUser,
    analytics_service: AnalyticsService,
    kb: KnowledgeBase,
    config: AppConfig,
) -> None:
    render_page_header(
        kicker="Support Operations Command Center",
        title="EduResolve AI Overview",
        subtitle=(
            "Real-time visibility into automated student support resolution, FAQ grounding, "
            "and escalated ticket workflows."
        ),
    )

    metrics = analytics_service.get_org_metrics(actor)
    if metrics["synthetic_queries"] > 0:
        st.info(
            f"**Dataset Note:** Dashboard metrics currently combine **{metrics['synthetic_queries']} "
            f"synthetic demo queries** (seeded baseline data) and **{metrics['live_queries']} live "
            "queries** submitted in this workspace."
        )

    r1c1, r1c2, r1c3, r1c4 = st.columns(4, gap="medium")
    with r1c1:
        render_metric_card(
            "Total Student Queries",
            str(metrics["total_queries"]),
            f"{len(kb.faqs)} verified KB articles",
        )
    with r1c2:
        render_metric_card(
            "AI-Resolved Queries",
            str(metrics["ai_resolved"]),
            f"Avg confidence: {metrics['avg_confidence']}%",
        )
    with r1c3:
        render_metric_card(
            "Escalated Tickets",
            str(metrics["escalated_queries"]),
            f"{metrics['total_tickets']} total tickets logged",
        )
    with r1c4:
        render_metric_card(
            "AI Resolution Rate",
            f"{metrics['resolution_rate']}%",
            "Automated self-serve rate",
        )

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    r2c1, r2c2, r2c3, r2c4 = st.columns(4, gap="medium")
    with r2c1:
        render_metric_card("Open Tickets", str(metrics["open_tickets"]), "Awaiting triage")
    with r2c2:
        render_metric_card("In Progress", str(metrics["in_progress_tickets"]), "Active handling")
    with r2c3:
        closed = metrics["resolved_tickets"]
        ticket_word = "ticket" if closed == 1 else "tickets"
        render_metric_card("Resolved Tickets", str(closed), f"{closed} {ticket_word} closed")
    with r2c4:
        render_metric_card(
            "Urgent Pending",
            str(metrics["urgent_pending_tickets"]),
            "High-priority SLA queue",
        )

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)

    queries_df = analytics_service.get_org_queries_df(actor)
    tickets_df = analytics_service.get_org_tickets_df(actor)

    left, right = st.columns([1.45, 1.0], gap="medium")

    with left:
        with st.container(border=True):
            st.subheader("Query Outcomes by Category")
            if queries_df.empty:
                st.info("No student queries logged yet.")
            else:
                grouped = (
                    queries_df.groupby("category", as_index=False)
                    .agg(
                        ai_resolved=("resolved_by_ai", "sum"),
                        escalated=("escalated", "sum"),
                    )
                    .sort_values(by=["ai_resolved", "escalated"], ascending=False)
                )
                fig = go.Figure(
                    data=[
                        go.Bar(
                            name="AI Resolved",
                            x=grouped["category"],
                            y=grouped["ai_resolved"],
                            marker_color=PURPLE_600,
                        ),
                        go.Bar(
                            name="Escalated",
                            x=grouped["category"],
                            y=grouped["escalated"],
                            marker_color=NAVY_900,
                        ),
                    ]
                )
                fig.update_layout(
                    barmode="stack",
                    height=320,
                    margin=dict(l=16, r=16, t=16, b=16),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    xaxis_title="",
                    yaxis_title="Queries",
                    font=dict(color=NAVY_900),
                )
                fig.update_yaxes(gridcolor="#E2E8F0", zeroline=False)
                st.plotly_chart(fig, use_container_width=True)

    with right:
        with st.container(border=True):
            st.subheader("Ticket Status Distribution")
            if tickets_df.empty:
                st.info("No support tickets generated yet.")
            else:
                status_counts = (
                    tickets_df["status"]
                    .value_counts()
                    .rename_axis("status")
                    .reset_index(name="count")
                )
                color_map = {
                    "Open": "#0F172A",
                    "In Progress": "#7C3AED",
                    "Resolved": "#10B981",
                }
                fig_pie = px.pie(
                    status_counts,
                    names="status",
                    values="count",
                    hole=0.58,
                    color="status",
                    color_discrete_map=color_map,
                )
                fig_pie.update_layout(
                    height=320,
                    margin=dict(l=12, r=12, t=16, b=16),
                    paper_bgcolor="rgba(0,0,0,0)",
                    legend=dict(orientation="h", yanchor="bottom", y=-0.12, xanchor="center", x=0.5),
                    font=dict(color=NAVY_900),
                )
                st.plotly_chart(fig_pie, use_container_width=True)

    with st.container(border=True):
        st.subheader("Recent Student Support Activity")
        if queries_df.empty:
            st.info("Query history is empty.")
        else:
            recent = queries_df.head(8).copy()
            recent["Outcome"] = recent.apply(
                lambda r: f"Escalated ({r['ticket_id']})" if r["escalated"] else "AI Resolved",
                axis=1,
            )
            recent["Origin"] = recent["is_synthetic"].apply(
                lambda s: "Synthetic Demo" if s else "Live"
            )
            recent["Confidence"] = recent["confidence"].apply(lambda x: f"{int(round(x * 100))}%")
            display_df = recent[
                ["created_at", "student_name", "category", "query_text", "Outcome", "Origin", "Confidence"]
            ].rename(
                columns={
                    "created_at": "Timestamp (UTC)",
                    "student_name": "Student",
                    "category": "Category",
                    "query_text": "Student Query",
                }
            )
            st.dataframe(
                display_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Student Query": st.column_config.TextColumn("Student Query", width="large"),
                },
            )

    mode_label = (
        f"Live AI Mode ({config.gemini_model})"
        if config.ai_configured
        else "Demo Mode (Rule-Based Fallback — configure GEMINI_API_KEY in .env for Live AI Mode)"
    )
    st.caption(
        f"Engine Status: {mode_label} | Independent portfolio project, not an official PhysicsWallah product."
    )
