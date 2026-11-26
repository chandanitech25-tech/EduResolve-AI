"""Authentication service using bcrypt password hashing and DB-backed roles."""

from __future__ import annotations

import re
from dataclasses import dataclass

import bcrypt

from src.authorization import AuthenticatedUser
from src.config import AppConfig, USER_ROLES
from src.database import DatabaseManager

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt with a fresh per-user salt."""
    if not plain_password or len(plain_password) < 6:
        raise ValueError("Password must be at least 6 characters long.")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash safely."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except Exception:
        return False


@dataclass(frozen=True)
class AuthResult:
    """Outcome of a login attempt."""

    success: bool
    user: AuthenticatedUser | None = None
    error_message: str = ""


class AuthService:
    """Handles password verification, role resolution from DB, and demo user seeding."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def ensure_configured_demo_users(self, config: AppConfig) -> None:
        """Create or update synthetic demo accounts when configured via env/secrets."""
        for demo_cfg in (config.student_demo, config.employee_demo):
            if not demo_cfg.is_configured:
                continue
            pw_hash = hash_password(demo_cfg.password)
            self.db.upsert_user(
                full_name=demo_cfg.full_name,
                email=demo_cfg.email,
                password_hash=pw_hash,
                role=demo_cfg.role,
                department_or_batch=demo_cfg.department_or_batch,
                is_active=True,
                is_synthetic=True,
            )

    def authenticate(
        self,
        *,
        email: str,
        password: str,
        expected_role: str | None = None,
    ) -> AuthResult:
        """Authenticate user credentials against SQLite; role is always read from DB."""
        clean_email = email.strip().lower()
        if not clean_email or not EMAIL_PATTERN.match(clean_email):
            return AuthResult(success=False, error_message="Please enter a valid email address.")
        if not password:
            return AuthResult(success=False, error_message="Please enter your password.")

        row = self.db.get_user_by_email(clean_email)
        if row is None or not verify_password(password, str(row["password_hash"])):
            return AuthResult(
                success=False,
                error_message="Invalid email address or password.",
            )

        if not row["is_active"]:
            return AuthResult(
                success=False,
                error_message="This account is currently disabled. Please contact support.",
            )

        actual_role = str(row["role"])
        if actual_role not in USER_ROLES:
            return AuthResult(
                success=False,
                error_message="Account role configuration is invalid.",
            )

        # Reject login if user picked the mismatched login tab, never trust UI selector for privilege
        if expected_role in USER_ROLES and actual_role != expected_role:
            role_label = "Student" if actual_role == "student" else "Support Employee"
            return AuthResult(
                success=False,
                error_message=(
                    f"This account is registered as a {role_label}. "
                    f"Please switch to the {role_label} login option."
                ),
            )

        return AuthResult(
            success=True,
            user=AuthenticatedUser(
                user_id=int(row["id"]),
                full_name=str(row["full_name"]),
                email=str(row["email"]),
                role=actual_role,
                department_or_batch=str(row.get("department_or_batch", "")),
            ),
        )
