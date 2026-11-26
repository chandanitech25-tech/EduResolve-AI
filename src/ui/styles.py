"""Shared SaaS design system, CSS theme, and reusable UI components."""

from __future__ import annotations

import html
import streamlit as st

NAVY_900 = "#0F172A"
NAVY_800 = "#1E293B"
SLATE_600 = "#475569"
SLATE_200 = "#E2E8F0"
PURPLE_700 = "#6D28D9"
PURPLE_600 = "#7C3AED"
PURPLE_100 = "#EDE9FE"
BG_LIGHT = "#F8FAFC"

PLOTLY_PALETTE = ["#0F172A", "#6D28D9", "#7C3AED", "#3B82F6", "#64748B", "#A78BFA"]


def inject_global_styles() -> None:
    """Apply clean SaaS light theme with Navy, White, and Purple palette."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }

        .stApp {
            background-color: #F8FAFC;
            color: #0F172A;
        }

        /* Sidebar Navy Theme */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0F172A 0%, #162036 100%);
            border-right: 1px solid #1E293B;
        }

        section[data-testid="stSidebar"] * {
            color: #E2E8F0;
        }

        section[data-testid="stSidebar"] .stRadio > div {
            gap: 0.35rem;
        }

        section[data-testid="stSidebar"] .stRadio label {
            padding: 0.55rem 0.85rem;
            border-radius: 8px;
            border: 1px solid transparent;
            transition: all 0.15s ease;
            font-weight: 500;
            font-size: 0.92rem;
        }

        section[data-testid="stSidebar"] .stRadio label:hover {
            background-color: rgba(124, 58, 237, 0.16);
            border-color: rgba(167, 139, 250, 0.25);
        }

        section[data-testid="stSidebar"] div[role="radiogroup"] label[data-checked="true"],
        section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
            background-color: #6D28D9 !important;
            color: #FFFFFF !important;
            border-color: #7C3AED !important;
        }

        /* Hide radio circle dot in sidebar nav for cleaner SaaS nav items */
        section[data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child {
            display: none;
        }

        /* Main container spacing */
        .block-container {
            padding-top: 1.75rem;
            padding-bottom: 3rem;
            max-width: 1360px;
        }

        /* Style native st.container(border=True) as SaaS white cards */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #FFFFFF;
            border: 1px solid #E2E8F0 !important;
            border-radius: 12px !important;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            padding: 0.4rem 0.5rem;
        }

        /* Page Header */
        .edu-page-header {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 4px solid #6D28D9;
            border-radius: 12px;
            padding: 1.25rem 1.5rem;
            margin-bottom: 1.35rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }
        .edu-page-kicker {
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #6D28D9;
            margin-bottom: 0.25rem;
        }
        .edu-page-title {
            font-size: 1.6rem;
            font-weight: 700;
            color: #0F172A;
            margin: 0;
            line-height: 1.25;
        }
        .edu-page-subtitle {
            font-size: 0.94rem;
            color: #475569;
            margin-top: 0.35rem;
            margin-bottom: 0;
        }

        /* Metric Cards */
        .edu-metric-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 1.05rem 1.15rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            height: 132px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            position: relative;
            overflow: hidden;
            word-break: normal;
            overflow-wrap: normal;
        }
        .edu-metric-card::before {
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 3px;
            background: linear-gradient(90deg, #0F172A, #6D28D9);
        }
        .edu-metric-label {
            font-size: 0.72rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
            margin-bottom: 0.35rem;
            line-height: 1.3;
        }
        .edu-metric-value {
            font-size: 1.65rem;
            font-weight: 700;
            color: #0F172A;
            line-height: 1.15;
            margin-bottom: 0.35rem;
            white-space: nowrap;
        }
        .edu-metric-sub {
            font-size: 0.8rem;
            color: #6D28D9;
            font-weight: 500;
            line-height: 1.3;
        }

        /* Panel Card */
        .edu-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 1.25rem 1.4rem;
            margin-bottom: 1rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }

        /* Badges */
        .edu-badge {
            display: inline-block;
            padding: 0.22rem 0.62rem;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 600;
            line-height: 1.2;
            margin-right: 0.35rem;
        }
        .badge-purple { background: #EDE9FE; color: #5B21B6; border: 1px solid #DDD6FE; }
        .badge-navy { background: #E2E8F0; color: #0F172A; border: 1px solid #CBD5E1; }
        .badge-green { background: #DCFCE7; color: #166534; border: 1px solid #BBF7D0; }
        .badge-amber { background: #FEF3C7; color: #92400E; border: 1px solid #FDE68A; }
        .badge-red { background: #FEE2E2; color: #991B1B; border: 1px solid #FECACA; }
        .badge-blue { background: #DBEAFE; color: #1E40AF; border: 1px solid #BFDBFE; }

        /* Buttons */
        .stButton > button[kind="primary"] {
            background-color: #6D28D9;
            border-color: #6D28D9;
            color: #FFFFFF;
            font-weight: 600;
            border-radius: 8px;
        }
        .stButton > button[kind="primary"]:hover {
            background-color: #5B21B6;
            border-color: #5B21B6;
        }
        .stButton > button, .stDownloadButton > button {
            border-radius: 8px;
            font-weight: 500;
        }

        /* Sidebar status box */
        .edu-sidebar-brand {
            padding: 0.4rem 0.2rem 1rem 0.2rem;
            border-bottom: 1px solid rgba(226, 232, 240, 0.14);
            margin-bottom: 1rem;
        }
        .edu-sidebar-title {
            font-size: 1.25rem;
            font-weight: 700;
            color: #FFFFFF !important;
            margin: 0;
        }
        .edu-sidebar-tag {
            font-size: 0.78rem;
            color: #CBD5E1 !important;
            margin-top: 0.2rem;
        }
        .edu-status-box {
            background: rgba(255, 255, 255, 0.06);
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 10px;
            padding: 0.85rem 0.95rem;
            margin-top: 1.25rem;
            font-size: 0.82rem;
        }
        .edu-status-box code {
            background-color: rgba(15, 23, 42, 0.85) !important;
            color: #F8FAFC !important;
            padding: 0.1rem 0.35rem;
            border-radius: 4px;
            border: 1px solid rgba(255, 255, 255, 0.18);
            font-size: 0.78rem;
        }
        .edu-dot-green {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #22C55E;
            margin-right: 6px;
        }
        .edu-dot-amber {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #F59E0B;
            margin-right: 6px;
        }

        /* Authentication Page */
        .edu-login-brand {
            background: linear-gradient(135deg, #0F172A 0%, #1E293B 55%, #4C1D95 100%);
            color: #FFFFFF;
            border-radius: 14px;
            padding: 1.6rem 1.8rem;
            margin-bottom: 1.25rem;
            box-shadow: 0 6px 20px rgba(15, 23, 42, 0.12);
        }
        .edu-login-brand h1 {
            color: #FFFFFF;
            font-size: 1.75rem;
            font-weight: 700;
            margin: 0 0 0.35rem 0;
        }
        .edu-login-brand p {
            color: #CBD5E1;
            font-size: 0.92rem;
            margin: 0;
        }

        /* Sidebar User Card */
        .edu-user-card {
            background: rgba(255, 255, 255, 0.08);
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 10px;
            padding: 0.75rem 0.9rem;
            margin-bottom: 1rem;
        }
        .edu-user-name {
            font-size: 0.92rem;
            font-weight: 600;
            color: #FFFFFF !important;
            margin-bottom: 0.15rem;
        }
        .edu-user-email {
            font-size: 0.76rem;
            color: #CBD5E1 !important;
            word-break: break-word;
            margin-bottom: 0.45rem;
        }
        .edu-role-pill {
            display: inline-block;
            background: #6D28D9;
            color: #FFFFFF !important;
            font-size: 0.72rem;
            font-weight: 600;
            padding: 0.18rem 0.55rem;
            border-radius: 999px;
        }

        /* Visual Ticket Progress Stepper: Open -> In Progress -> Resolved */
        .edu-stepper {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem;
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin: 0.75rem 0 1rem 0;
        }
        .edu-step {
            flex: 1;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        .edu-step-dot {
            width: 24px;
            height: 24px;
            border-radius: 50%;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            font-size: 0.75rem;
            font-weight: 700;
            flex-shrink: 0;
        }
        .edu-step-done .edu-step-dot {
            background: #6D28D9;
            color: #FFFFFF;
        }
        .edu-step-active .edu-step-dot {
            background: #0F172A;
            color: #FFFFFF;
            box-shadow: 0 0 0 3px #DDD6FE;
        }
        .edu-step-pending .edu-step-dot {
            background: #E2E8F0;
            color: #64748B;
        }
        .edu-step-label {
            font-size: 0.82rem;
            font-weight: 600;
            color: #0F172A;
        }
        .edu-step-pending .edu-step-label {
            color: #64748B;
            font-weight: 500;
        }
        .edu-step-line {
            flex: 0.6;
            height: 2px;
            background: #CBD5E1;
        }
        .edu-step-line-done {
            background: #6D28D9;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(kicker: str, title: str, subtitle: str) -> None:
    """Render a clean SaaS header card at the top of each page."""
    st.markdown(
        f"""
        <div class="edu-page-header">
            <div class="edu-page-kicker">{html.escape(kicker)}</div>
            <h1 class="edu-page-title">{html.escape(title)}</h1>
            <p class="edu-page-subtitle">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_metric_card(label: str, value: str, subtitle: str) -> None:
    """Render a styled metric card."""
    st.markdown(
        f"""
        <div class="edu-metric-card">
            <div class="edu-metric-label">{html.escape(label)}</div>
            <div class="edu-metric-value">{html.escape(value)}</div>
            <div class="edu-metric-sub">{html.escape(subtitle)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def badge_html(text: str, variant: str = "purple") -> str:
    """Return safe HTML for a status or category pill."""
    return f'<span class="edu-badge badge-{html.escape(variant)}">{html.escape(text)}</span>'


def priority_variant(priority: str) -> str:
    return {
        "Urgent": "red",
        "High": "amber",
        "Medium": "purple",
        "Low": "navy",
    }.get(priority, "navy")


def status_variant(status: str) -> str:
    return {
        "Open": "red",
        "In Progress": "amber",
        "Resolved": "green",
    }.get(status, "navy")


def render_ticket_progress_tracker(current_status: str) -> None:
    """Render a visual 3-step progress tracker: Open -> In Progress -> Resolved."""
    order = {"Open": 0, "In Progress": 1, "Resolved": 2}
    idx = order.get(current_status, 0)
    steps = [("1", "Open"), ("2", "In Progress"), ("3", "Resolved")]

    parts: list[str] = ['<div class="edu-stepper">']
    for i, (num, label) in enumerate(steps):
        if i < idx or (idx == 2 and i == 2):
            cls = "edu-step-done"
            symbol = "&#10003;"
        elif i == idx:
            cls = "edu-step-active"
            symbol = num
        else:
            cls = "edu-step-pending"
            symbol = num
        parts.append(
            f'<div class="edu-step {cls}">'
            f'<span class="edu-step-dot">{symbol}</span>'
            f'<span class="edu-step-label">{html.escape(label)}</span>'
            f"</div>"
        )
        if i < len(steps) - 1:
            line_cls = "edu-step-line edu-step-line-done" if i < idx else "edu-step-line"
            parts.append(f'<div class="{line_cls}"></div>')
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)
