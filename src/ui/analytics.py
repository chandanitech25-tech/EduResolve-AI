"""Analytics page: interactive Plotly charts, query history, and CSV export."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.config import CATEGORIES
from src.database import DatabaseManager
from src.ui.styles import (
    NAVY_900,
    PURPLE_600,
    render_metric_card,
    render_page_header,
)


def render_analytics_page(*, db: DatabaseManager) -> None:
    render_page_header(
        kicker="Support Intelligence & Reporting",
        title="Analytics & Query History",
        subtitle=(
            "Analyze AI automation performance, category trends, ticket priorities, "
            "and export full student query logs."
        ),
    )

    metrics = db.get_metrics()
    if metrics["synthetic_queries"] > 0:
        st.info(
            f"**Analytics Data Provenance:** Currently includes **{metrics['synthetic_queries']} "
            f"synthetic demo queries** (seeded baseline) and **{metrics['live_queries']} live queries**. "
            "Use the Data Origin filter below to isolate Live vs Synthetic Demo records."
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

    st.markdown("<div style='height: 1.2rem;'></div>", unsafe_allow_html=True)

    queries_df = db.get_queries_df()
    tickets_df = db.get_tickets_df()

    if queries_df.empty:
        st.info("No query data available yet. Submit queries in AI Support Assistant to see analytics.")
        return

    col_left, col_right = st.columns(2, gap="medium")

    with col_left:
        with st.container(border=True):
            st.subheader("Category Distribution")
            cat_counts = (
                queries_df["category"]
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
            st.subheader("Daily Query Volume & Outcomes")
            trend_df = queries_df.copy()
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

    if not tickets_df.empty:
        with st.container(border=True):
            st.subheader("Escalated Tickets by Priority & Status")
            prio_status = (
                tickets_df.groupby(["priority", "status"], as_index=False)
                .size()
                .rename(columns={"size": "Count"})
            )
            fig_prio = px.bar(
                prio_status,
                x="priority",
                y="Count",
                color="status",
                barmode="group",
                color_discrete_map={"Open": "#0F172A", "In Progress": "#7C3AED", "Resolved": "#10B981"},
            )
            fig_prio.update_layout(
                height=290,
                margin=dict(l=12, r=12, t=12, b=12),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis_title="Priority",
                font=dict(color=NAVY_900),
            )
            fig_prio.update_yaxes(gridcolor="#E2E8F0", zeroline=False)
            st.plotly_chart(fig_prio, use_container_width=True)

    with st.container(border=True):
        st.subheader("Query History & CSV Export")

        f1, f2, f3, f4 = st.columns([1.8, 1.0, 1.0, 1.0])
        with f1:
            q_search = st.text_input(
                "Filter History",
                placeholder="Search student name, query text, or ticket ID...",
            )
        with f2:
            q_cat = st.selectbox("Category Filter", ["All", *CATEGORIES], key="analytics_cat")
        with f3:
            q_outcome = st.selectbox("Outcome Filter", ["All", "AI Resolved", "Escalated"])
        with f4:
            q_origin = st.selectbox("Data Origin", ["All", "Live Only", "Synthetic Demo Only"])

        filtered_df = queries_df.copy()
        if q_cat != "All":
            filtered_df = filtered_df[filtered_df["category"] == q_cat]
        if q_outcome == "AI Resolved":
            filtered_df = filtered_df[filtered_df["resolved_by_ai"] == 1]
        elif q_outcome == "Escalated":
            filtered_df = filtered_df[filtered_df["escalated"] == 1]
        if q_origin == "Live Only":
            filtered_df = filtered_df[filtered_df["is_synthetic"] == 0]
        elif q_origin == "Synthetic Demo Only":
            filtered_df = filtered_df[filtered_df["is_synthetic"] == 1]
        if q_search.strip():
            needle = q_search.strip().lower()
            mask = (
                filtered_df["student_name"].str.lower().str.contains(needle, na=False)
                | filtered_df["query_text"].str.lower().str.contains(needle, na=False)
                | filtered_df["ticket_id"].str.lower().str.contains(needle, na=False)
            )
            filtered_df = filtered_df[mask]

        export_cols = [
            "query_id",
            "created_at",
            "student_name",
            "student_email",
            "category",
            "query_text",
            "ai_response",
            "confidence",
            "resolved_by_ai",
            "escalated",
            "escalation_reason",
            "engine_mode",
            "is_synthetic",
            "ticket_id",
            "ticket_status",
            "ticket_priority",
        ]
        csv_data = filtered_df[export_cols].to_csv(index=False).encode("utf-8")

        st.download_button(
            label="Export Filtered Query History (CSV)",
            data=csv_data,
            file_name="eduresolve_query_history.csv",
            mime="text/csv",
            type="primary",
        )

        engine_labels = {
            "gemini": "Live Gemini AI",
            "demo": "Rule-Based Demo",
            "synthetic_demo": "Synthetic Demo",
        }
        table_df = filtered_df[
            ["query_id", "created_at", "student_name", "category", "query_text", "confidence", "escalated", "ticket_id", "engine_mode", "is_synthetic"]
        ].copy()
        table_df["confidence"] = table_df["confidence"].apply(lambda v: f"{int(round(v * 100))}%")
        table_df["status"] = table_df.apply(
            lambda r: f"Escalated ({r['ticket_id']})" if r["escalated"] else "AI Resolved",
            axis=1,
        )
        table_df["engine_mode"] = table_df["engine_mode"].map(
            lambda m: engine_labels.get(m, str(m))
        )
        table_df["origin"] = table_df["is_synthetic"].apply(
            lambda s: "Synthetic Demo" if s else "Live"
        )
        table_df = table_df.drop(columns=["escalated", "ticket_id", "is_synthetic"]).rename(
            columns={
                "query_id": "ID",
                "created_at": "Timestamp (UTC)",
                "student_name": "Student",
                "category": "Category",
                "query_text": "Query",
                "confidence": "Confidence",
                "engine_mode": "Engine",
                "origin": "Data Origin",
                "status": "Resolution Status",
            }
        )
        st.dataframe(
            table_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Query": st.column_config.TextColumn("Query", width="large"),
            },
        )
