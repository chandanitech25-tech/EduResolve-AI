"""Support Tickets page: search, filter, update status, and export CSV."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import CATEGORIES, TICKET_PRIORITIES, TICKET_STATUSES
from src.database import DatabaseManager
from src.ticket_service import TicketService
from src.ui.styles import (
    badge_html,
    priority_variant,
    render_metric_card,
    render_page_header,
    status_variant,
)


def render_tickets_page(
    *,
    db: DatabaseManager,
    ticket_service: TicketService,
) -> None:
    render_page_header(
        kicker="Escalation Queue",
        title="Support Tickets",
        subtitle=(
            "Search, triage, and resolve escalated student support tickets with persistent "
            "SQLite status tracking."
        ),
    )

    metrics = db.get_metrics()
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_metric_card("Total Tickets", str(metrics["total_tickets"]), "All escalated cases")
    with c2:
        render_metric_card("Open", str(metrics["open_tickets"]), "Awaiting triage")
    with c3:
        render_metric_card("In Progress", str(metrics["in_progress_tickets"]), "Under review")
    with c4:
        render_metric_card("Resolved", str(metrics["resolved_tickets"]), "Closed cases")

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)

    with st.container():
        f1, f2, f3, f4 = st.columns([2.0, 1.0, 1.0, 1.0])
        with f1:
            search = st.text_input(
                "Search Tickets",
                placeholder="Search by Ticket ID, student name, email, or issue...",
            )
        with f2:
            status_filter = st.selectbox("Status", ["All", *TICKET_STATUSES])
        with f3:
            category_filter = st.selectbox("Category", ["All", *CATEGORIES])
        with f4:
            priority_filter = st.selectbox("Priority", ["All", *TICKET_PRIORITIES])

    tickets = db.list_tickets(
        status=status_filter,
        category=category_filter,
        priority=priority_filter,
        search=search,
    )

    top_bar_left, top_bar_right = st.columns([2.5, 1.1])
    with top_bar_left:
        st.markdown(f"Showing **{len(tickets)}** matching ticket(s)")
    with top_bar_right:
        if tickets:
            export_df = pd.DataFrame(tickets)
            csv_bytes = export_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Export Tickets CSV",
                data=csv_bytes,
                file_name="eduresolve_tickets.csv",
                mime="text/csv",
                use_container_width=True,
            )

    if not tickets:
        st.info("No support tickets match the selected filters.")
        return

    for ticket in tickets:
        tid = ticket["ticket_id"]
        st_badge = badge_html(ticket["status"], status_variant(ticket["status"]))
        pr_badge = badge_html(ticket["priority"], priority_variant(ticket["priority"]))
        cat_badge = badge_html(ticket["category"], "navy")

        with st.expander(
            f"{tid} · {ticket['subject']} ({ticket['status']} | {ticket['priority']})",
            expanded=(ticket["status"] != "Resolved"),
        ):
            st.markdown(f"{st_badge}{pr_badge}{cat_badge}", unsafe_allow_html=True)
            st.markdown(
                f"**Student:** {ticket['student_name']} (`{ticket['student_email']}`)  \n"
                f"**Created:** {ticket['created_at']} UTC · **Updated:** {ticket['updated_at']} UTC"
            )
            st.markdown(f"**Full Description:** {ticket['description']}")
            st.markdown(f"**Escalation Trigger:** {ticket['escalation_reason']}")

            with st.form(key=f"update_ticket_{tid}"):
                u1, u2 = st.columns([1.0, 2.2])
                with u1:
                    current_idx = (
                        TICKET_STATUSES.index(ticket["status"])
                        if ticket["status"] in TICKET_STATUSES
                        else 0
                    )
                    new_status = st.selectbox(
                        "Update Status",
                        TICKET_STATUSES,
                        index=current_idx,
                        key=f"status_sel_{tid}",
                    )
                with u2:
                    notes = st.text_input(
                        "Resolution / Agent Notes",
                        value=ticket["resolution_notes"],
                        placeholder="Add verification details, UTR check, or resolution summary...",
                        key=f"notes_{tid}",
                    )
                save = st.form_submit_button("Save Ticket Update", type="primary")

            if save:
                try:
                    updated = ticket_service.update_status(tid, new_status, notes)
                    if updated:
                        st.success(f"Ticket `{tid}` updated to **{new_status}**.")
                        st.rerun()
                    else:
                        st.error(f"Ticket `{tid}` could not be found.")
                except Exception as exc:
                    st.error(f"Failed to update ticket `{tid}`: {exc}")
