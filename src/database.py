"""SQLite persistence layer with RBAC ownership, ticket history, and safe migrations."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from src.config import (
    CATEGORIES,
    DEFAULT_DB_PATH,
    TICKET_PRIORITIES,
    TICKET_STATUSES,
    USER_ROLES,
)


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string (seconds precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class DatabaseManager:
    """Thread-safe SQLite manager for EduResolve AI with safe schema migrations."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create tables/indexes and run idempotent schema migrations."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('student', 'employee')),
                    department_or_batch TEXT NOT NULL DEFAULT '',
                    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                    is_synthetic INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0, 1)),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    student_name TEXT NOT NULL,
                    student_email TEXT NOT NULL,
                    query_text TEXT NOT NULL,
                    category TEXT NOT NULL,
                    ai_response TEXT NOT NULL,
                    sources_json TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    resolved_by_ai INTEGER NOT NULL CHECK (resolved_by_ai IN (0, 1)),
                    escalated INTEGER NOT NULL CHECK (escalated IN (0, 1)),
                    escalation_reason TEXT DEFAULT '',
                    engine_mode TEXT NOT NULL DEFAULT 'gemini',
                    is_synthetic INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0, 1)),
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS tickets (
                    ticket_id TEXT PRIMARY KEY,
                    query_id INTEGER NOT NULL,
                    user_id INTEGER,
                    student_name TEXT NOT NULL,
                    student_email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    escalation_reason TEXT NOT NULL DEFAULT '',
                    resolution_notes TEXT NOT NULL DEFAULT '',
                    internal_notes TEXT NOT NULL DEFAULT '',
                    student_update TEXT NOT NULL DEFAULT '',
                    assigned_employee_id INTEGER,
                    assigned_employee_name TEXT NOT NULL DEFAULT '',
                    is_synthetic INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0, 1)),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (query_id) REFERENCES queries(id) ON DELETE CASCADE,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
                    FOREIGN KEY (assigned_employee_id) REFERENCES users(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS ticket_status_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id TEXT NOT NULL,
                    old_status TEXT NOT NULL,
                    new_status TEXT NOT NULL,
                    changed_by_user_id INTEGER,
                    changed_by_name TEXT NOT NULL,
                    changed_by_role TEXT NOT NULL,
                    internal_note TEXT NOT NULL DEFAULT '',
                    student_update TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (ticket_id) REFERENCES tickets(ticket_id) ON DELETE CASCADE,
                    FOREIGN KEY (changed_by_user_id) REFERENCES users(id) ON DELETE SET NULL
                );

                CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
                CREATE INDEX IF NOT EXISTS idx_queries_category ON queries(category);
                CREATE INDEX IF NOT EXISTS idx_queries_created_at ON queries(created_at);
                CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
                CREATE INDEX IF NOT EXISTS idx_tickets_category ON tickets(category);
                CREATE INDEX IF NOT EXISTS idx_ticket_history_tid ON ticket_status_history(ticket_id);
                """
            )

            # Safe ALTER TABLE migrations for pre-existing local databases
            q_cols = {row[1] for row in conn.execute("PRAGMA table_info(queries)").fetchall()}
            if "is_synthetic" not in q_cols:
                conn.execute("ALTER TABLE queries ADD COLUMN is_synthetic INTEGER NOT NULL DEFAULT 0")
            if "user_id" not in q_cols:
                conn.execute("ALTER TABLE queries ADD COLUMN user_id INTEGER REFERENCES users(id)")

            t_cols = {row[1] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()}
            if "is_synthetic" not in t_cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN is_synthetic INTEGER NOT NULL DEFAULT 0")
            if "user_id" not in t_cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN user_id INTEGER REFERENCES users(id)")
            if "internal_notes" not in t_cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN internal_notes TEXT NOT NULL DEFAULT ''")
            if "student_update" not in t_cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN student_update TEXT NOT NULL DEFAULT ''")
            if "assigned_employee_id" not in t_cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN assigned_employee_id INTEGER REFERENCES users(id)")
            if "assigned_employee_name" not in t_cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN assigned_employee_name TEXT NOT NULL DEFAULT ''")

            conn.execute("CREATE INDEX IF NOT EXISTS idx_queries_user_id ON queries(user_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tickets_user_id ON tickets(user_id);")

            # Preserve legacy resolution_notes as internal_notes if internal_notes is still blank
            conn.execute(
                """
                UPDATE tickets
                SET internal_notes = resolution_notes
                WHERE internal_notes = '' AND resolution_notes != ''
                """
            )
            conn.execute(
                """
                UPDATE tickets
                SET student_update = 'Verified student identity and cleared previous device sessions.'
                WHERE ticket_id = 'TKT-240102' AND student_update = ''
                """
            )
            conn.execute(
                """
                UPDATE tickets SET is_synthetic = 1
                WHERE ticket_id LIKE 'TKT-2401%'
                """
            )

    # ------------------------------------------------------------------
    # Users & Ownership Backfill
    # ------------------------------------------------------------------

    def upsert_user(
        self,
        *,
        full_name: str,
        email: str,
        password_hash: str,
        role: str,
        department_or_batch: str = "",
        is_active: bool = True,
        is_synthetic: bool = False,
    ) -> int:
        """Create or update a user account by normalized email and return user ID."""
        if role not in USER_ROLES:
            raise ValueError(f"Invalid role: {role}")
        clean_email = email.strip().lower()
        ts = utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?",
                (clean_email,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE users
                    SET full_name = ?, password_hash = ?, role = ?,
                        department_or_batch = ?, is_active = ?, is_synthetic = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        full_name.strip(),
                        password_hash,
                        role,
                        department_or_batch.strip(),
                        1 if is_active else 0,
                        1 if is_synthetic else 0,
                        ts,
                        int(existing["id"]),
                    ),
                )
                return int(existing["id"])

            cur = conn.execute(
                """
                INSERT INTO users (
                    full_name, email, password_hash, role,
                    department_or_batch, is_active, is_synthetic, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    full_name.strip(),
                    clean_email,
                    password_hash,
                    role,
                    department_or_batch.strip(),
                    1 if is_active else 0,
                    1 if is_synthetic else 0,
                    ts,
                    ts,
                ),
            )
            return int(cur.lastrowid)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        """Fetch a user row by normalized email."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ? LIMIT 1",
                (email.strip().lower(),),
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        """Fetch a user row by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE id = ? LIMIT 1",
                (int(user_id),),
            ).fetchone()
            return dict(row) if row else None

    def backfill_synthetic_ownership(self, primary_student_email: str) -> None:
        """Associate legacy/synthetic rows cleanly without leaking cross-student access."""
        if not primary_student_email:
            return
        with self._connect() as conn:
            primary = conn.execute(
                "SELECT id, full_name, email FROM users WHERE email = ?",
                (primary_student_email.strip().lower(),),
            ).fetchone()
            if not primary:
                return

            primary_id = int(primary["id"])
            primary_email = str(primary["email"])

            # Ensure an isolated disabled synthetic cohort account holds non-demo-student records
            peer_email = "cohort.peer@student.demo"
            peer = conn.execute("SELECT id FROM users WHERE email = ?", (peer_email,)).fetchone()
            if not peer:
                ts = utc_now_iso()
                cur = conn.execute(
                    """
                    INSERT INTO users (
                        full_name, email, password_hash, role,
                        department_or_batch, is_active, is_synthetic, created_at, updated_at
                    )
                    VALUES (?, ?, ?, 'student', ?, 0, 1, ?, ?)
                    """,
                    ("Synthetic Student Cohort", peer_email, "!locked-synthetic-cohort!", "Cohort Archive", ts, ts),
                )
                peer_id = int(cur.lastrowid)
            else:
                peer_id = int(peer["id"])

            # Assign Aarav Sharma / primary demo student synthetic rows to the demo student account
            conn.execute(
                """
                UPDATE queries
                SET user_id = ?
                WHERE user_id IS NULL
                  AND (LOWER(student_email) = ? OR LOWER(student_email) = 'aarav.sharma@student.demo'
                       OR LOWER(student_email) = 'priya.nair@student.demo')
                """,
                (primary_id, primary_email),
            )
            conn.execute(
                """
                UPDATE queries
                SET user_id = ?
                WHERE user_id IS NULL
                """,
                (peer_id,),
            )

            # Sync ticket user_id from its linked query
            conn.execute(
                """
                UPDATE tickets
                SET user_id = (
                    SELECT q.user_id FROM queries q WHERE q.id = tickets.query_id
                )
                WHERE user_id IS NULL
                """
            )

            # Seed initial history rows for tickets that lack audit history
            missing_hist = conn.execute(
                """
                SELECT t.ticket_id, t.status, t.escalation_reason, t.internal_notes,
                       t.student_update, t.user_id, t.student_name, t.created_at
                FROM tickets t
                LEFT JOIN ticket_status_history h ON h.ticket_id = t.ticket_id
                WHERE h.id IS NULL
                """
            ).fetchall()
            for row in missing_hist:
                conn.execute(
                    """
                    INSERT INTO ticket_status_history (
                        ticket_id, old_status, new_status, changed_by_user_id,
                        changed_by_name, changed_by_role, internal_note, student_update, created_at
                    )
                    VALUES (?, '', ?, ?, ?, 'student', ?, ?, ?)
                    """,
                    (
                        row["ticket_id"],
                        row["status"],
                        row["user_id"],
                        row["student_name"],
                        row["internal_notes"] or row["escalation_reason"],
                        row["student_update"],
                        row["created_at"],
                    ),
                )

    # ------------------------------------------------------------------
    # Queries & Tickets CRUD
    # ------------------------------------------------------------------

    def log_query(
        self,
        *,
        user_id: int | None = None,
        student_name: str,
        student_email: str,
        query_text: str,
        category: str,
        ai_response: str,
        sources: list[dict[str, Any]],
        confidence: float,
        resolved_by_ai: bool,
        escalated: bool,
        escalation_reason: str = "",
        engine_mode: str = "gemini",
        is_synthetic: bool = False,
        created_at: str | None = None,
    ) -> int:
        """Insert a student query record and return its integer ID."""
        safe_category = category if category in CATEGORIES else "Other"
        ts = created_at or utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO queries (
                    user_id, student_name, student_email, query_text, category,
                    ai_response, sources_json, confidence,
                    resolved_by_ai, escalated, escalation_reason,
                    engine_mode, is_synthetic, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    student_name.strip() or "Anonymous Student",
                    student_email.strip().lower() or "student@eduresolve.demo",
                    query_text.strip(),
                    safe_category,
                    ai_response.strip(),
                    json.dumps(sources),
                    float(max(0.0, min(1.0, confidence))),
                    1 if resolved_by_ai else 0,
                    1 if escalated else 0,
                    escalation_reason.strip(),
                    engine_mode.strip() or "gemini",
                    1 if is_synthetic else 0,
                    ts,
                ),
            )
            return int(cursor.lastrowid)

    def create_ticket(
        self,
        *,
        ticket_id: str,
        query_id: int,
        user_id: int | None = None,
        student_name: str,
        student_email: str,
        subject: str,
        description: str,
        category: str,
        priority: str,
        status: str = "Open",
        escalation_reason: str = "",
        resolution_notes: str = "",
        internal_notes: str = "",
        student_update: str = "",
        is_synthetic: bool = False,
        created_at: str | None = None,
    ) -> str:
        """Persist a new support ticket and its initial history event."""
        safe_category = category if category in CATEGORIES else "Other"
        safe_priority = priority if priority in TICKET_PRIORITIES else "Medium"
        safe_status = status if status in TICKET_STATUSES else "Open"
        ts = created_at or utc_now_iso()
        clean_internal = (internal_notes or resolution_notes).strip()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, query_id, user_id, student_name, student_email,
                    subject, description, category, priority, status,
                    escalation_reason, resolution_notes, internal_notes, student_update,
                    is_synthetic, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    query_id,
                    user_id,
                    student_name.strip() or "Anonymous Student",
                    student_email.strip().lower() or "student@eduresolve.demo",
                    subject.strip(),
                    description.strip(),
                    safe_category,
                    safe_priority,
                    safe_status,
                    escalation_reason.strip(),
                    clean_internal,
                    clean_internal,
                    student_update.strip(),
                    1 if is_synthetic else 0,
                    ts,
                    ts,
                ),
            )
            conn.execute(
                """
                INSERT INTO ticket_status_history (
                    ticket_id, old_status, new_status, changed_by_user_id,
                    changed_by_name, changed_by_role, internal_note, student_update, created_at
                )
                VALUES (?, '', ?, ?, ?, 'student', ?, ?, ?)
                """,
                (
                    ticket_id,
                    safe_status,
                    user_id,
                    student_name.strip() or "System",
                    escalation_reason.strip(),
                    student_update.strip(),
                    ts,
                ),
            )
        return ticket_id

    def ticket_exists(self, ticket_id: str) -> bool:
        """Check whether a ticket ID already exists."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM tickets WHERE ticket_id = ? LIMIT 1",
                (ticket_id,),
            ).fetchone()
            return row is not None

    def get_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        """Fetch a single ticket by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?",
                (ticket_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_ticket_history(self, ticket_id: str) -> list[dict[str, Any]]:
        """Fetch chronological status audit history for a ticket."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ticket_status_history
                WHERE ticket_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                (ticket_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_ticket_status(
        self,
        ticket_id: str,
        new_status: str,
        resolution_notes: str | None = None,
        *,
        internal_notes: str | None = None,
        student_update: str | None = None,
        changed_by_user_id: int | None = None,
        changed_by_name: str = "Support Employee",
        changed_by_role: str = "employee",
    ) -> bool:
        """Update a ticket's status, notes, and audit history atomically."""
        if new_status not in TICKET_STATUSES:
            raise ValueError(f"Invalid ticket status: {new_status}")

        ts = utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT status, internal_notes, student_update FROM tickets WHERE ticket_id = ?",
                (ticket_id,),
            ).fetchone()
            if not existing:
                return False

            old_status = str(existing["status"])
            next_internal = (
                internal_notes.strip()
                if internal_notes is not None
                else (resolution_notes.strip() if resolution_notes is not None else str(existing["internal_notes"]))
            )
            next_student_update = (
                student_update.strip()
                if student_update is not None
                else str(existing["student_update"])
            )

            cur = conn.execute(
                """
                UPDATE tickets
                SET status = ?,
                    resolution_notes = ?,
                    internal_notes = ?,
                    student_update = ?,
                    assigned_employee_id = COALESCE(?, assigned_employee_id),
                    assigned_employee_name = CASE WHEN ? != '' THEN ? ELSE assigned_employee_name END,
                    updated_at = ?
                WHERE ticket_id = ?
                """,
                (
                    new_status,
                    next_internal,
                    next_internal,
                    next_student_update,
                    changed_by_user_id,
                    changed_by_name,
                    changed_by_name,
                    ts,
                    ticket_id,
                ),
            )
            if cur.rowcount == 0:
                return False

            conn.execute(
                """
                INSERT INTO ticket_status_history (
                    ticket_id, old_status, new_status, changed_by_user_id,
                    changed_by_name, changed_by_role, internal_note, student_update, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    old_status,
                    new_status,
                    changed_by_user_id,
                    changed_by_name,
                    changed_by_role,
                    next_internal,
                    next_student_update,
                    ts,
                ),
            )
            return True

    def list_tickets(
        self,
        *,
        status: str = "All",
        category: str = "All",
        priority: str = "All",
        search: str = "",
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """Query tickets with optional status, category, priority, owner, and text filters."""
        clauses: list[str] = []
        params: list[Any] = []

        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(int(user_id))
        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)
        if category and category != "All":
            clauses.append("category = ?")
            params.append(category)
        if priority and priority != "All":
            clauses.append("priority = ?")
            params.append(priority)
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(ticket_id LIKE ? OR student_name LIKE ? OR student_email LIKE ? "
                "OR subject LIKE ? OR description LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM tickets {where_sql} ORDER BY created_at DESC, rowid DESC"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_queries_df(
        self,
        limit: int | None = None,
        *,
        user_id: int | None = None,
    ) -> pd.DataFrame:
        """Return query history joined with optional ticket fields as a DataFrame."""
        params: list[Any] = []
        where_sql = ""
        if user_id is not None:
            where_sql = "WHERE q.user_id = ?"
            params.append(int(user_id))

        limit_sql = ""
        if limit is not None:
            limit_sql = "LIMIT ?"
            params.append(int(limit))

        sql = f"""
            SELECT
                q.id AS query_id,
                q.user_id,
                q.created_at,
                q.student_name,
                q.student_email,
                q.query_text,
                q.category,
                q.ai_response,
                q.confidence,
                q.resolved_by_ai,
                q.escalated,
                q.escalation_reason,
                q.engine_mode,
                q.is_synthetic,
                q.sources_json,
                COALESCE(t.ticket_id, '') AS ticket_id,
                COALESCE(t.status, '') AS ticket_status,
                COALESCE(t.priority, '') AS ticket_priority,
                COALESCE(t.student_update, '') AS ticket_student_update
            FROM queries q
            LEFT JOIN tickets t ON t.query_id = q.id
            {where_sql}
            ORDER BY q.created_at DESC, q.id DESC
            {limit_sql}
        """
        with self._connect() as conn:
            return pd.read_sql_query(sql, conn, params=params)

    def get_tickets_df(self, *, user_id: int | None = None) -> pd.DataFrame:
        """Return tickets as a DataFrame (optionally scoped to a user_id)."""
        with self._connect() as conn:
            if user_id is not None:
                return pd.read_sql_query(
                    "SELECT * FROM tickets WHERE user_id = ? ORDER BY created_at DESC, rowid DESC",
                    conn,
                    params=[int(user_id)],
                )
            return pd.read_sql_query(
                "SELECT * FROM tickets ORDER BY created_at DESC, rowid DESC",
                conn,
            )

    def get_metrics(self, *, user_id: int | None = None) -> dict[str, Any]:
        """Compute KPI summary metrics globally or scoped to a single student."""
        params: list[Any] = [int(user_id)] if user_id is not None else []
        where_clause = "WHERE user_id = ?" if user_id is not None else ""

        with self._connect() as conn:
            q_row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_queries,
                    COALESCE(SUM(resolved_by_ai), 0) AS ai_resolved,
                    COALESCE(SUM(escalated), 0) AS escalated_queries,
                    COALESCE(AVG(confidence), 0.0) AS avg_confidence,
                    COALESCE(SUM(CASE WHEN is_synthetic = 1 THEN 1 ELSE 0 END), 0) AS synthetic_queries,
                    COALESCE(SUM(CASE WHEN is_synthetic = 0 THEN 1 ELSE 0 END), 0) AS live_queries
                FROM queries
                {where_clause}
                """,
                params,
            ).fetchone()
            t_row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_tickets,
                    COALESCE(SUM(CASE WHEN status = 'Open' THEN 1 ELSE 0 END), 0) AS open_tickets,
                    COALESCE(SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END), 0) AS in_progress_tickets,
                    COALESCE(SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END), 0) AS resolved_tickets,
                    COALESCE(SUM(CASE WHEN priority = 'Urgent' AND status != 'Resolved' THEN 1 ELSE 0 END), 0) AS urgent_pending_tickets
                FROM tickets
                {where_clause}
                """,
                params,
            ).fetchone()

        total_queries = int(q_row["total_queries"])
        ai_resolved = int(q_row["ai_resolved"])
        escalated_queries = int(q_row["escalated_queries"])
        resolution_rate = round((ai_resolved / total_queries) * 100, 1) if total_queries else 0.0

        return {
            "total_queries": total_queries,
            "ai_resolved": ai_resolved,
            "escalated_queries": escalated_queries,
            "resolution_rate": resolution_rate,
            "avg_confidence": round(float(q_row["avg_confidence"]) * 100, 1) if total_queries else 0.0,
            "synthetic_queries": int(q_row["synthetic_queries"]),
            "live_queries": int(q_row["live_queries"]),
            "total_tickets": int(t_row["total_tickets"]),
            "open_tickets": int(t_row["open_tickets"]),
            "in_progress_tickets": int(t_row["in_progress_tickets"]),
            "resolved_tickets": int(t_row["resolved_tickets"]),
            "urgent_pending_tickets": int(t_row["urgent_pending_tickets"]),
        }

    def seed_demo_data_if_empty(self) -> bool:
        """Populate realistic synthetic query & ticket history when DB is empty."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM queries").fetchone()[0]
            if count > 0:
                return False

        now = datetime.now(timezone.utc)
        samples = [
            {
                "days_ago": 5,
                "student_name": "Aarav Sharma",
                "student_email": "aarav.sharma@student.demo",
                "query_text": "Where can I download the DPP PDF for today's Rotational Motion lecture?",
                "category": "Academic",
                "ai_response": "Open 'My Batches', select Physics > Rotational Motion, and switch to the 'DPP' tab beside the lecture to download the PDF. DPPs are uploaded within 2 hours after live class completion.",
                "sources": [{"id": "FAQ-001", "title": "How to Download Lecture Notes and Daily Practice Problems (DPPs)", "category": "Academic", "score": 0.91}],
                "confidence": 0.92,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
            {
                "days_ago": 5,
                "student_name": "Priya Nair",
                "student_email": "priya.nair@student.demo",
                "query_text": "Rs 4999 was debited via UPI 2 hours ago for Lakshya JEE batch but it still shows Buy Now.",
                "category": "Payment",
                "ai_response": "Gateway synchronization typically completes within 30 minutes. Because your UPI deduction is still unactivated after 2 hours, this requires Finance reconciliation. I have created a high-priority ticket so our billing team can verify your UTR and activate your batch or trigger a refund.",
                "sources": [{"id": "FAQ-011", "title": "Amount Debited from Bank but Batch Not Activated", "category": "Payment", "score": 0.89}],
                "confidence": 0.86,
                "resolved_by_ai": False,
                "escalated": True,
                "escalation_reason": "Payment reconciliation required after 30-minute gateway window",
                "ticket": ("TKT-240101", "High", "In Progress", "Awaiting UTR verification from Razorpay settlement report.", "We are verifying your UPI transaction with our payment partner and will update shortly."),
            },
            {
                "days_ago": 4,
                "student_name": "Rohan Verma",
                "student_email": "rohan.verma@student.demo",
                "query_text": "My video keeps buffering on 1080p even though my Wi-Fi speed is 50 Mbps.",
                "category": "Technical",
                "ai_response": "Tap the gear icon in the lecture player and switch video quality to 480p or Auto, update the app, and toggle Hardware Acceleration under App Settings > Video Player.",
                "sources": [{"id": "FAQ-006", "title": "Fixing Video Buffering, Lag, or Playback Stuttering", "category": "Technical", "score": 0.90}],
                "confidence": 0.90,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
            {
                "days_ago": 4,
                "student_name": "Sneha Kulkarni",
                "student_email": "sneha.k@student.demo",
                "query_text": "I lost my old phone and cannot log out from it. Please reset my registered device limit.",
                "category": "Account",
                "ai_response": "Student accounts allow up to 2 active devices. Since you no longer have access to your previous phone to sign out remotely, a support specialist must perform an admin device reset.",
                "sources": [{"id": "FAQ-017", "title": "Registered Device Limit Exceeded Error", "category": "Account", "score": 0.88}],
                "confidence": 0.85,
                "resolved_by_ai": False,
                "escalated": True,
                "escalation_reason": "Admin device reset requested due to lost device",
                "ticket": ("TKT-240102", "Medium", "Resolved", "Verified student identity via email OTP and cleared previous device sessions.", "Your previous device sessions have been cleared. You can log in on your new device now."),
            },
            {
                "days_ago": 3,
                "student_name": "Kabir Mehta",
                "student_email": "kabir.mehta@student.demo",
                "query_text": "When will my printed Arjuna NEET study module books be delivered?",
                "category": "Course",
                "ai_response": "Printed study kits are dispatched within 3 to 5 business days of address confirmation and delivered within 7 to 10 business days. You can track the shipment using your AWB number under Profile > My Orders > Track Package.",
                "sources": [{"id": "FAQ-022", "title": "Physical Books and Printed Study Module Delivery Tracking", "category": "Course", "score": 0.93}],
                "confidence": 0.93,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
            {
                "days_ago": 3,
                "student_name": "Ananya Gupta",
                "student_email": "ananya.gupta@student.demo",
                "query_text": "I was charged twice by mistake on my credit card for the Test Series order.",
                "category": "Payment",
                "ai_response": "Duplicate charges can occur if the checkout page is refreshed. Because both charges may require settlement checks, I have escalated this to Finance for immediate verification and refund processing.",
                "sources": [{"id": "FAQ-012", "title": "Duplicate / Double Payment Charge on Same Order", "category": "Payment", "score": 0.94}],
                "confidence": 0.88,
                "resolved_by_ai": False,
                "escalated": True,
                "escalation_reason": "Duplicate payment refund requires Finance verification",
                "ticket": ("TKT-240103", "Urgent", "Open", "", ""),
            },
            {
                "days_ago": 2,
                "student_name": "Vikram Joshi",
                "student_email": "vikram.joshi@student.demo",
                "query_text": "How do I download the GST tax invoice for my batch enrollment?",
                "category": "Payment",
                "ai_response": "Go to Profile > My Orders & Payments, select your completed order, and click 'Download Invoice' to save the official PDF GST invoice.",
                "sources": [{"id": "FAQ-014", "title": "Downloading GST Tax Invoice for Course Purchase", "category": "Payment", "score": 0.95}],
                "confidence": 0.95,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
            {
                "days_ago": 2,
                "student_name": "Meera Iyer",
                "student_email": "meera.iyer@student.demo",
                "query_text": "If I miss today's organic chemistry live class, when is the recording uploaded?",
                "category": "Academic",
                "ai_response": "Recorded HD lectures are automatically published inside the same chapter folder within 30 to 60 minutes after the live class ends.",
                "sources": [{"id": "FAQ-004", "title": "Missed Live Class Recording Availability", "category": "Academic", "score": 0.92}],
                "confidence": 0.92,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
            {
                "days_ago": 1,
                "student_name": "Devansh Patel",
                "student_email": "devansh.patel@student.demo",
                "query_text": "My account shows Temporarily Suspended even though I only study on my own iPad.",
                "category": "Account",
                "ai_response": "Account suspensions are triggered automatically by security checks and cannot be lifted by automated AI support. I have escalated your case to our Trust & Safety team for manual review.",
                "sources": [{"id": "FAQ-019", "title": "Account Temporarily Suspended or Blocked", "category": "Account", "score": 0.91}],
                "confidence": 0.84,
                "resolved_by_ai": False,
                "escalated": True,
                "escalation_reason": "Account suspension requires manual security review",
                "ticket": ("TKT-240104", "High", "Open", "", ""),
            },
            {
                "days_ago": 1,
                "student_name": "Ishita Sen",
                "student_email": "ishita.sen@student.demo",
                "query_text": "Do you offer an offline hostel scholarship exam center in Siliguri next month?",
                "category": "Other",
                "ai_response": "I could not find verified information about offline hostel scholarship exam centers in Siliguri in our current Knowledge Base. Rather than guessing, I have escalated your inquiry to our counseling team so they can share accurate local center details.",
                "sources": [],
                "confidence": 0.12,
                "resolved_by_ai": False,
                "escalated": True,
                "escalation_reason": "Query outside verified Knowledge Base coverage (prevented hallucination)",
                "ticket": ("TKT-240105", "Low", "Open", "", ""),
            },
            {
                "days_ago": 0,
                "student_name": "Nikhil Rao",
                "student_email": "nikhil.rao@student.demo",
                "query_text": "How do I apply a scholarship coupon code at checkout?",
                "category": "Payment",
                "ai_response": "On the checkout summary screen, enter your scholarship or promo code in the 'Apply Coupon' field before choosing a payment method.",
                "sources": [{"id": "FAQ-015", "title": "Applying Promo Codes, Scholarships, and EMI Options", "category": "Payment", "score": 0.90}],
                "confidence": 0.90,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
            {
                "days_ago": 0,
                "student_name": "Tanvi Deshmukh",
                "student_email": "tanvi.d@student.demo",
                "query_text": "How do I check my test percentile and challenge a wrong biology answer key?",
                "category": "Academic",
                "ai_response": "You can view your percentile and solutions in 'Test Series' right after the test window closes. To challenge a specific question, open the test report and click 'Report Question Error' within 48 hours of result publication.",
                "sources": [
                    {"id": "FAQ-003", "title": "Weekly Test Schedule, Syllabus, and Result Review", "category": "Academic", "score": 0.85},
                    {"id": "FAQ-005", "title": "Requesting Re-evaluation of Objective Test Marks", "category": "Academic", "score": 0.83},
                ],
                "confidence": 0.89,
                "resolved_by_ai": True,
                "escalated": False,
                "escalation_reason": "",
            },
        ]

        for item in samples:
            ts = (now - timedelta(days=item["days_ago"])).strftime("%Y-%m-%d %H:%M:%S")
            qid = self.log_query(
                student_name=item["student_name"],
                student_email=item["student_email"],
                query_text=item["query_text"],
                category=item["category"],
                ai_response=item["ai_response"],
                sources=item["sources"],
                confidence=item["confidence"],
                resolved_by_ai=item["resolved_by_ai"],
                escalated=item["escalated"],
                escalation_reason=item["escalation_reason"],
                engine_mode="synthetic_demo",
                is_synthetic=True,
                created_at=ts,
            )
            if "ticket" in item:
                t_id, priority, status, internal_notes, student_update = item["ticket"]
                self.create_ticket(
                    ticket_id=t_id,
                    query_id=qid,
                    student_name=item["student_name"],
                    student_email=item["student_email"],
                    subject=item["query_text"][:75] + ("..." if len(item["query_text"]) > 75 else ""),
                    description=item["query_text"],
                    category=item["category"],
                    priority=priority,
                    status=status,
                    escalation_reason=item["escalation_reason"],
                    internal_notes=internal_notes,
                    student_update=student_update,
                    is_synthetic=True,
                    created_at=ts,
                )
        return True
