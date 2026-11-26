"""Student Portal — My Support Tickets (read-only personal ticket tracking)."""

from __future__ import annotations

import streamlit as st

from src.authorization import AuthenticatedUser
from src.ticket_service import TicketService
from src.ui.styles import (
    badge_html,
    priority_variant,
    render_metric_card,
    render_page_header,
    render_ticket_progress_tracker,
    status_variant,
)


def render_student_tickets_page(
    *,
    actor: AuthenticatedUser,
    ticket_service: TicketService,
) -> None:
    render_page_header(
        kicker="Student Workspace",
        title="My Support Tickets",
        subtitle=(
            "Monitor progress on your escalated support requests and view official updates "
            "from our support team."
        ),
    )

    all_my_tickets = ticket_service.list_tickets_for_user(actor)
    open_cnt = sum(1 for t in all_my_tickets if t["status"] == "Open")
    prog_cnt = sum(1 for t in all_my_tickets if t["status"] == "In Progress")
    res_cnt = sum(1 for t in all_my_tickets if t["status"] == "Resolved")

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_metric_card("My Tickets", str(len(all_my_tickets)), "Total escalated")
    with c2:
        render_metric_card("Open", str(open_cnt), "Queued for review")
    with c3:
        render_metric_card("In Progress", str(prog_cnt), "Being investigated")
    with c4:
        render_metric_card("Resolved", str(res_cnt), "Completed")

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)

    s_col, st_col = st.columns([2.2, 1.0])
    with s_col:
        search = st.text_input(
            "Search by Ticket ID or Issue",
            placeholder="e.g., EDU-261126-XXXX or double payment...",
        )
    with st_col:
        status_filter = st.selectbox("Filter Status", ["All", "Open", "In Progress", "Resolved"])

    tickets = ticket_service.list_tickets_for_user(
        actor,
        status=status_filter,
        search=search,
    )

    if not tickets:
        st.info(
            "No matching support tickets found for your account. "
            "Tickets are automatically created when an issue requires human support."
        )
        return

    st.markdown(f"Showing **{len(tickets)}** of your ticket(s)")

    for ticket in tickets:
        tid = ticket["ticket_id"]
        st_badge = badge_html(ticket["status"], status_variant(ticket["status"]))
        pr_badge = badge_html(ticket["priority"], priority_variant(ticket["priority"]))
        cat_badge = badge_html(ticket["category"], "navy")

        with st.expander(
            f"{tid} · {ticket['subject']} ({ticket['status']} | {ticket['priority']})",
            expanded=True,
        ):
            st.markdown(f"{st_badge}{pr_badge}{cat_badge}", unsafe_allow_html=True)
            render_ticket_progress_tracker(ticket["status"])

            st.markdown(
                f"**Created:** {ticket['created_at']} UTC · **Last Updated:** {ticket['updated_at']} UTC"
            )
            st.markdown(f"**Complaint Details:** {ticket['description']}")
            if ticket.get("escalation_reason"):
                st.caption(f"Escalation Trigger: {ticket['escalation_reason']}")

            student_msg = str(ticket.get("student_update", "")).strip()
            if student_msg:
                st.success(f"**Support Team Update:** {student_msg}")
            elif ticket["status"] == "Open":
                st.info("Your ticket is in the queue and will be picked up by a support specialist shortly.")
            elif ticket["status"] == "In Progress":
                st.info("A support specialist is actively reviewing your case.")

            history = ticket_service.get_ticket_history_for_user(actor, tid)
            if history:
                st.markdown("**Status Timeline**")
                for event in history:
                    transition = (
                        f"{event['old_status']} -> {event['new_status']}"
                        if event["old_status"]
                        else f"Created ({event['new_status']})"
                    )
                    update_note = str(event.get("student_update", "")).strip()
                    note_suffix = f" — {update_note}" if update_note else ""
                    st.caption(f"• `{event['created_at']} UTC` · **{transition}**{note_suffix}")
