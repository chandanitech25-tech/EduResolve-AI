"""SQLite persistence layer for queries, tickets, and analytics."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from src.config import CATEGORIES, DEFAULT_DB_PATH, TICKET_PRIORITIES, TICKET_STATUSES


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string (seconds precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class DatabaseManager:
    """Thread-safe SQLite manager for EduResolve AI."""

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
        """Create tables and indexes if they do not exist."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tickets (
                    ticket_id TEXT PRIMARY KEY,
                    query_id INTEGER NOT NULL,
                    student_name TEXT NOT NULL,
                    student_email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    escalation_reason TEXT NOT NULL DEFAULT '',
                    resolution_notes TEXT NOT NULL DEFAULT '',
                    is_synthetic INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0, 1)),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (query_id) REFERENCES queries(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_queries_category ON queries(category);
                CREATE INDEX IF NOT EXISTS idx_queries_created_at ON queries(created_at);
                CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
                CREATE INDEX IF NOT EXISTS idx_tickets_category ON tickets(category);
                """
            )
            # Safe schema migration for pre-existing local databases
            q_cols = {row[1] for row in conn.execute("PRAGMA table_info(queries)").fetchall()}
            if "is_synthetic" not in q_cols:
                conn.execute(
                    "ALTER TABLE queries ADD COLUMN is_synthetic INTEGER NOT NULL DEFAULT 0"
                )
            t_cols = {row[1] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()}
            if "is_synthetic" not in t_cols:
                conn.execute(
                    "ALTER TABLE tickets ADD COLUMN is_synthetic INTEGER NOT NULL DEFAULT 0"
                )
            # Ensure initial TKT-24010* seeded records are never mislabelled as live Gemini responses
            conn.execute(
                """
                UPDATE tickets SET is_synthetic = 1
                WHERE ticket_id LIKE 'TKT-2401%'
                """
            )
            conn.execute(
                """
                UPDATE queries SET is_synthetic = 1, engine_mode = 'synthetic_demo'
                WHERE student_email LIKE '%@student.demo'
                  AND id <= 12
                  AND engine_mode IN ('gemini', 'demo')
                  AND created_at <= datetime('now', '-5 minutes')
                """
            )

    def log_query(
        self,
        *,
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
                    student_name, student_email, query_text, category,
                    ai_response, sources_json, confidence,
                    resolved_by_ai, escalated, escalation_reason,
                    engine_mode, is_synthetic, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_name.strip() or "Anonymous Student",
                    student_email.strip() or "student@eduresolve.demo",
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
        student_name: str,
        student_email: str,
        subject: str,
        description: str,
        category: str,
        priority: str,
        status: str = "Open",
        escalation_reason: str = "",
        resolution_notes: str = "",
        is_synthetic: bool = False,
        created_at: str | None = None,
    ) -> str:
        """Persist a new support ticket and return its unique ticket_id."""
        safe_category = category if category in CATEGORIES else "Other"
        safe_priority = priority if priority in TICKET_PRIORITIES else "Medium"
        safe_status = status if status in TICKET_STATUSES else "Open"
        ts = created_at or utc_now_iso()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, query_id, student_name, student_email,
                    subject, description, category, priority, status,
                    escalation_reason, resolution_notes, is_synthetic, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    query_id,
                    student_name.strip() or "Anonymous Student",
                    student_email.strip() or "student@eduresolve.demo",
                    subject.strip(),
                    description.strip(),
                    safe_category,
                    safe_priority,
                    safe_status,
                    escalation_reason.strip(),
                    resolution_notes.strip(),
                    1 if is_synthetic else 0,
                    ts,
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

    def update_ticket_status(
        self,
        ticket_id: str,
        new_status: str,
        resolution_notes: str | None = None,
    ) -> bool:
        """Update a ticket's status (and optionally resolution notes)."""
        if new_status not in TICKET_STATUSES:
            raise ValueError(f"Invalid ticket status: {new_status}")

        ts = utc_now_iso()
        with self._connect() as conn:
            if resolution_notes is not None:
                cur = conn.execute(
                    """
                    UPDATE tickets
                    SET status = ?, resolution_notes = ?, updated_at = ?
                    WHERE ticket_id = ?
                    """,
                    (new_status, resolution_notes.strip(), ts, ticket_id),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE tickets
                    SET status = ?, updated_at = ?
                    WHERE ticket_id = ?
                    """,
                    (new_status, ts, ticket_id),
                )
            return cur.rowcount > 0

    def list_tickets(
        self,
        *,
        status: str = "All",
        category: str = "All",
        priority: str = "All",
        search: str = "",
    ) -> list[dict[str, Any]]:
        """Query tickets with optional status, category, priority, and text filters."""
        clauses: list[str] = []
        params: list[Any] = []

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

    def get_queries_df(self, limit: int | None = None) -> pd.DataFrame:
        """Return query history joined with optional ticket_id as a DataFrame."""
        limit_sql = f"LIMIT {int(limit)}" if limit is not None else ""
        sql = f"""
            SELECT
                q.id AS query_id,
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
                COALESCE(t.priority, '') AS ticket_priority
            FROM queries q
            LEFT JOIN tickets t ON t.query_id = q.id
            ORDER BY q.created_at DESC, q.id DESC
            {limit_sql}
        """
        with self._connect() as conn:
            return pd.read_sql_query(sql, conn)

    def get_tickets_df(self) -> pd.DataFrame:
        """Return all tickets as a DataFrame."""
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT * FROM tickets ORDER BY created_at DESC, rowid DESC",
                conn,
            )

    def get_metrics(self) -> dict[str, Any]:
        """Compute KPI summary metrics for Overview and Analytics."""
        with self._connect() as conn:
            q_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_queries,
                    COALESCE(SUM(resolved_by_ai), 0) AS ai_resolved,
                    COALESCE(SUM(escalated), 0) AS escalated_queries,
                    COALESCE(AVG(confidence), 0.0) AS avg_confidence,
                    COALESCE(SUM(CASE WHEN is_synthetic = 1 THEN 1 ELSE 0 END), 0) AS synthetic_queries,
                    COALESCE(SUM(CASE WHEN is_synthetic = 0 THEN 1 ELSE 0 END), 0) AS live_queries
                FROM queries
                """
            ).fetchone()
            t_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_tickets,
                    COALESCE(SUM(CASE WHEN status = 'Open' THEN 1 ELSE 0 END), 0) AS open_tickets,
                    COALESCE(SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END), 0) AS in_progress_tickets,
                    COALESCE(SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END), 0) AS resolved_tickets
                FROM tickets
                """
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
                "engine_mode": "gemini",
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
                "engine_mode": "gemini",
                "ticket": ("TKT-240101", "High", "In Progress", "Awaiting UTR verification from Razorpay settlement report."),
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
                "engine_mode": "gemini",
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
                "engine_mode": "gemini",
                "ticket": ("TKT-240102", "Medium", "Resolved", "Verified student identity via email OTP and cleared previous device sessions."),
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
                "engine_mode": "gemini",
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
                "engine_mode": "gemini",
                "ticket": ("TKT-240103", "Urgent", "Open", ""),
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
                "engine_mode": "gemini",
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
                "engine_mode": "gemini",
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
                "engine_mode": "gemini",
                "ticket": ("TKT-240104", "High", "Open", ""),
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
                "engine_mode": "gemini",
                "ticket": ("TKT-240105", "Low", "Open", ""),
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
                "engine_mode": "demo",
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
                "engine_mode": "gemini",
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
                t_id, priority, status, notes = item["ticket"]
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
                    resolution_notes=notes,
                    is_synthetic=True,
                    created_at=ts,
                )
        return True
