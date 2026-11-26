"""Backend role-based access control (RBAC) enforcement helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class AuthorizationError(PermissionError):
    """Raised when an unauthenticated or unauthorized user attempts a restricted action."""


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified user identity stored in session state and passed to backend services."""

    user_id: int
    full_name: str
    email: str
    role: str  # "student" | "employee"
    department_or_batch: str = ""


def require_authenticated(actor: AuthenticatedUser | None) -> AuthenticatedUser:
    """Ensure a valid authenticated user is present."""
    if actor is None:
        raise AuthorizationError("Authentication required. Please sign in to continue.")
    if actor.role not in {"student", "employee"}:
        raise AuthorizationError("Invalid user role.")
    return actor


def require_employee(actor: AuthenticatedUser | None) -> AuthenticatedUser:
    """Ensure the caller is an authenticated Support Employee."""
    user = require_authenticated(actor)
    if user.role != "employee":
        raise AuthorizationError(
            "Access denied: Support Employee permissions are required for this operation."
        )
    return user


def require_student(actor: AuthenticatedUser | None) -> AuthenticatedUser:
    """Ensure the caller is an authenticated Student."""
    user = require_authenticated(actor)
    if user.role != "student":
        raise AuthorizationError(
            "Access denied: Student account permissions are required for this operation."
        )
    return user


def require_ticket_access(actor: AuthenticatedUser | None, ticket: dict[str, Any]) -> AuthenticatedUser:
    """Verify the actor is allowed to view the given ticket record."""
    user = require_authenticated(actor)
    if user.role == "employee":
        return user
    owner_id = ticket.get("user_id")
    owner_email = str(ticket.get("student_email", "")).strip().lower()
    if owner_id == user.user_id or (owner_id is None and owner_email == user.email.lower()):
        return user
    raise AuthorizationError("Access denied: you may only view your own support tickets.")


def sanitize_ticket_for_actor(
    actor: AuthenticatedUser,
    ticket: dict[str, Any],
) -> dict[str, Any]:
    """Strip employee-only internal notes when returning a ticket to a Student."""
    if actor.role == "employee":
        return dict(ticket)
    redacted = dict(ticket)
    redacted["internal_notes"] = ""
    redacted["resolution_notes"] = ""
    return redacted


def sanitize_history_for_actor(
    actor: AuthenticatedUser,
    history: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Strip internal employee notes from ticket status history for Student consumers."""
    if actor.role == "employee":
        return [dict(item) for item in history]
    cleaned: list[dict[str, Any]] = []
    for item in history:
        entry = dict(item)
        entry["internal_note"] = ""
        cleaned.append(entry)
    return cleaned
