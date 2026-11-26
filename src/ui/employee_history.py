"""Support Employee Portal — Dedicated Query History & CSV Export."""

from __future__ import annotations

import streamlit as st

from src.analytics_service import AnalyticsService
from src.authorization import AuthenticatedUser
from src.config import CATEGORIES
from src.ui.styles import render_page_header


def render_employee_history_page(
    *,
    actor: AuthenticatedUser,
    analytics_service: AnalyticsService,
) -> None:
    render_page_header(
        kicker="Support Operations",
        title="Query History",
        subtitle=(
            "Audit all student inquiries, AI grounding confidence, engine mode, and export "
            "filtered logs as CSV."
        ),
    )

    queries_df = analytics_service.get_org_queries_df(actor)
    if queries_df.empty:
        st.info("No student queries have been recorded yet.")
        return

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.8, 1.0, 1.0, 1.0])
        with f1:
            q_search = st.text_input(
                "Filter History",
                placeholder="Search student name, email, query, or ticket ID...",
            )
        with f2:
            q_cat = st.selectbox("Category Filter", ["All", *CATEGORIES], key="emp_hist_cat")
        with f3:
            q_outcome = st.selectbox("Outcome Filter", ["All", "AI Resolved", "Escalated"], key="emp_hist_out")
        with f4:
            q_origin = st.selectbox(
                "Data Origin",
                ["All", "Live Only", "Synthetic Demo Only"],
                key="emp_hist_orig",
            )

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
                | filtered_df["student_email"].str.lower().str.contains(needle, na=False)
                | filtered_df["query_text"].str.lower().str.contains(needle, na=False)
                | filtered_df["ticket_id"].str.lower().str.contains(needle, na=False)
            )
            filtered_df = filtered_df[mask]

        csv_data = analytics_service.export_org_queries_csv(actor, filtered_df)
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
            [
                "query_id",
                "created_at",
                "student_name",
                "student_email",
                "category",
                "query_text",
                "confidence",
                "escalated",
                "ticket_id",
                "engine_mode",
                "is_synthetic",
            ]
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
                "student_email": "Email",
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
