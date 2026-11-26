"""Employee Analytics & Reports page: interactive Plotly charts and trends."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics_service import AnalyticsService
from src.authorization import AuthenticatedUser
from src.ui.styles import (
    NAVY_900,
    PURPLE_600,
    render_metric_card,
    render_page_header,
)


def render_analytics_page(
    *,
    actor: AuthenticatedUser,
    analytics_service: AnalyticsService,
) -> None:
    render_page_header(
        kicker="Support Intelligence & Reporting",
        title="Analytics & Reports",
        subtitle=(
            "Analyze AI automation performance, category trends, escalation volume, "
            "and ticket priority distributions."
        ),
    )

    metrics = analytics_service.get_org_metrics(actor)
    if metrics["synthetic_queries"] > 0:
        st.info(
            f"**Analytics Data Provenance:** Currently includes **{metrics['synthetic_queries']} "
            f"synthetic demo queries** (seeded baseline) and **{metrics['live_queries']} live queries**. "
            "Use the Data Scope toggle below to inspect All, Live Only, or Synthetic Demo Only charts."
        )

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_metric_card("Total Queries", str(metrics["total_queries"]), "Stored in SQLite")
    with c2:
        render_metric_card("AI Resolved", str(metrics["ai_resolved"]), "Automated replies")
    with c3:
        render_metric_card("Escalated", str(metrics["escalated_queries"]), "Ticketed cases")
    with c4:
        render_metric_card(
            "Resolution Rate",
            f"{metrics['resolution_rate']}%",
            f"Avg conf: {metrics['avg_confidence']}%",
        )

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)

    queries_df = analytics_service.get_org_queries_df(actor)
    tickets_df = analytics_service.get_org_tickets_df(actor)

    if queries_df.empty:
        st.info("No query data available yet.")
        return

    scope = st.radio(
        "Analytics Data Scope",
        ("All Records", "Live Queries Only", "Synthetic Demo Only"),
        horizontal=True,
        key="analytics_scope",
    )

    scoped_queries = queries_df.copy()
    scoped_tickets = tickets_df.copy()
    if scope == "Live Queries Only":
        scoped_queries = scoped_queries[scoped_queries["is_synthetic"] == 0]
        if not scoped_tickets.empty:
            scoped_tickets = scoped_tickets[scoped_tickets["is_synthetic"] == 0]
    elif scope == "Synthetic Demo Only":
        scoped_queries = scoped_queries[scoped_queries["is_synthetic"] == 1]
        if not scoped_tickets.empty:
            scoped_tickets = scoped_tickets[scoped_tickets["is_synthetic"] == 1]

    if scoped_queries.empty:
        st.info("No records match the selected Analytics Data Scope.")
        return

    col_left, col_right = st.columns(2, gap="medium")

    with col_left:
        with st.container(border=True):
            st.subheader("Query Category Distribution")
            cat_counts = (
                scoped_queries["category"]
                .value_counts()
                .rename_axis("Category")
                .reset_index(name="Queries")
            )
            fig_cat = px.bar(
                cat_counts,
                x="Category",
                y="Queries",
                color="Category",
                color_discrete_sequence=["#0F172A", "#6D28D9", "#7C3AED", "#3B82F6", "#64748B", "#A78BFA"],
            )
            fig_cat.update_layout(
                height=320,
                showlegend=False,
                margin=dict(l=12, r=12, t=16, b=16),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color=NAVY_900),
            )
            fig_cat.update_yaxes(gridcolor="#E2E8F0", zeroline=False)
            st.plotly_chart(fig_cat, use_container_width=True)

    with col_right:
        with st.container(border=True):
            st.subheader("Daily Query & Escalation Trends")
            trend_df = scoped_queries.copy()
            trend_df["date"] = pd.to_datetime(trend_df["created_at"]).dt.strftime("%Y-%m-%d")
            daily = (
                trend_df.groupby("date", as_index=False)
                .agg(
                    ai_resolved=("resolved_by_ai", "sum"),
                    escalated=("escalated", "sum"),
                )
                .sort_values("date")
            )
            fig_trend = go.Figure(
                data=[
                    go.Scatter(
                        name="AI Resolved",
                        x=daily["date"],
                        y=daily["ai_resolved"],
                        mode="lines+markers",
                        line=dict(color=PURPLE_600, width=3),
                    ),
                    go.Scatter(
                        name="Escalated",
                        x=daily["date"],
                        y=daily["escalated"],
                        mode="lines+markers",
                        line=dict(color=NAVY_900, width=3),
                    ),
                ]
            )
            fig_trend.update_layout(
                height=320,
                margin=dict(l=12, r=12, t=16, b=16),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                font=dict(color=NAVY_900),
            )
            fig_trend.update_yaxes(gridcolor="#E2E8F0", zeroline=False)
            st.plotly_chart(fig_trend, use_container_width=True)

    if not scoped_tickets.empty:
        t_left, t_right = st.columns(2, gap="medium")
        with t_left:
            with st.container(border=True):
                st.subheader("Ticket Priority Distribution")
                prio_counts = (
                    scoped_tickets["priority"]
                    .value_counts()
                    .rename_axis("Priority")
                    .reset_index(name="Count")
                )
                fig_prio = px.bar(
                    prio_counts,
                    x="Priority",
                    y="Count",
                    color="Priority",
                    color_discrete_map={
                        "Urgent": "#EF4444",
                        "High": "#F59E0B",
                        "Medium": "#7C3AED",
                        "Low": "#0F172A",
                    },
                )
                fig_prio.update_layout(
                    height=290,
                    showlegend=False,
                    margin=dict(l=12, r=12, t=12, b=12),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color=NAVY_900),
                )
                fig_prio.update_yaxes(gridcolor="#E2E8F0", zeroline=False)
                st.plotly_chart(fig_prio, use_container_width=True)

        with t_right:
            with st.container(border=True):
                st.subheader("Ticket Status Breakdown")
                prio_status = (
                    scoped_tickets.groupby(["priority", "status"], as_index=False)
                    .size()
                    .rename(columns={"size": "Count"})
                )
                fig_status = px.bar(
                    prio_status,
                    x="priority",
                    y="Count",
                    color="status",
                    barmode="group",
                    color_discrete_map={"Open": "#0F172A", "In Progress": "#7C3AED", "Resolved": "#10B981"},
                )
                fig_status.update_layout(
                    height=290,
                    margin=dict(l=12, r=12, t=12, b=12),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    xaxis_title="Priority",
                    font=dict(color=NAVY_900),
                )
                fig_status.update_yaxes(gridcolor="#E2E8F0", zeroline=False)
                st.plotly_chart(fig_status, use_container_width=True)
