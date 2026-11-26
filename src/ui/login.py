"""Authentication login view for Student and Support Employee portals."""

from __future__ import annotations

import streamlit as st

from src.auth import AuthService
from src.config import AppConfig


def render_login_page(*, auth_service: AuthService, config: AppConfig) -> None:
    """Render the SaaS login screen with Student and Support Employee sign-in options."""
    _, center_col, _ = st.columns([1.0, 1.8, 1.0])

    with center_col:
        st.markdown(
            """
            <div class="edu-login-brand">
                <h1>EduResolve AI</h1>
                <p>Intelligent Student Support &amp; Query Automation Platform</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            st.subheader("Sign In to Your Workspace")
            st.caption(
                "Role permissions are verified from your authenticated account stored in the database."
            )

            portal_choice = st.radio(
                "Login Portal Option",
                ("Student", "Support Employee"),
                horizontal=True,
                key="login_portal_choice",
            )
            expected_role = "student" if portal_choice == "Student" else "employee"

            with st.form("eduresolve_login_form", clear_on_submit=False):
                email = st.text_input(
                    "Email Address",
                    placeholder="name@eduresolve.edu",
                    key="login_email",
                )
                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password",
                    key="login_password",
                )
                submitted = st.form_submit_button(
                    f"Sign In as {portal_choice}",
                    type="primary",
                    use_container_width=True,
                )

            if submitted:
                result = auth_service.authenticate(
                    email=email,
                    password=password,
                    expected_role=expected_role,
                )
                if result.success and result.user is not None:
                    # Clear prior user view state on fresh authentication
                    for key in ("last_query_outcome", "assistant_query_input"):
                        st.session_state.pop(key, None)
                    st.session_state["auth_user"] = result.user
                    st.rerun()
                else:
                    st.error(result.error_message)

        with st.container(border=True):
            st.markdown("**Demo Account Access & Security**")
            if config.student_demo.is_configured or config.employee_demo.is_configured:
                st.caption(
                    "Synthetic demo accounts are enabled from your local `.env` or Streamlit Secrets "
                    "configuration. Enter the configured email and password above to sign in."
                )
                details: list[str] = []
                if config.student_demo.is_configured:
                    details.append(f"- **Student Demo Email:** `{config.student_demo.email}`")
                if config.employee_demo.is_configured:
                    details.append(f"- **Support Employee Demo Email:** `{config.employee_demo.email}`")
                st.markdown("\n".join(details))
            else:
                st.warning(
                    "No demo credentials are currently configured. Set `STUDENT_DEMO_EMAIL`, "
                    "`STUDENT_DEMO_PASSWORD`, `EMPLOYEE_DEMO_EMAIL`, and `EMPLOYEE_DEMO_PASSWORD` "
                    "in `.env` or Streamlit Secrets to enable demo sign-in."
                )

        st.caption(
            "Independent EdTech portfolio project · Credentials are hashed with bcrypt and never stored in plaintext."
        )
