"""End-to-end orchestration for processing a student support query."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.ai_engine import SupportAIEngine, SupportGenerationResult
from src.authorization import AuthenticatedUser, require_authenticated
from src.config import KB_TOP_K
from src.database import DatabaseManager
from src.knowledge_base import KnowledgeBase, RetrievedFAQ
from src.ticket_service import TicketService


@dataclass(frozen=True)
class ProcessedQueryOutcome:
    """Complete result of handling a student query end-to-end."""

    query_id: int
    generation: SupportGenerationResult
    retrieved_faqs: list[RetrievedFAQ]
    ticket: dict[str, str] | None


class SupportPipeline:
    """Coordinates retrieval, AI generation/Demo Mode, DB logging, and ticket escalation."""

    def __init__(
        self,
        kb: KnowledgeBase,
        ai_engine: SupportAIEngine,
        db: DatabaseManager,
        ticket_service: TicketService,
    ) -> None:
        self.kb = kb
        self.ai_engine = ai_engine
        self.db = db
        self.ticket_service = ticket_service

    def handle_query(
        self,
        *,
        query_text: str,
        actor: AuthenticatedUser | None = None,
        student_name: str = "",
        student_email: str = "",
        force_escalation: bool = False,
        top_k: int = KB_TOP_K,
    ) -> ProcessedQueryOutcome:
        """Retrieve FAQs, generate grounded response, persist query, and escalate if needed."""
        clean_query = query_text.strip()
        if not clean_query:
            raise ValueError("Please enter a student support question before submitting.")

        if actor is not None:
            authed = require_authenticated(actor)
            resolved_user_id: int | None = authed.user_id
            resolved_name = authed.full_name
            resolved_email = authed.email
        else:
            resolved_user_id = None
            resolved_name = student_name.strip() or "Anonymous Student"
            resolved_email = student_email.strip().lower() or "student@eduresolve.demo"

        retrieved = self.kb.retrieve(clean_query, top_k=top_k)
        gen = self.ai_engine.generate_response(
            query=clean_query,
            retrieved_faqs=retrieved,
            force_escalation=force_escalation,
        )

        cited_set = set(gen.cited_faq_ids)
        sources_payload: list[dict[str, Any]] = [
            {
                "id": item.faq.id,
                "title": item.faq.title,
                "category": item.faq.category,
                "score": item.score,
                "cited": item.faq.id in cited_set,
            }
            for item in retrieved
            if (item.faq.id in cited_set or gen.is_supported)
        ]

        escalated = bool(gen.needs_escalation or force_escalation)
        resolved_by_ai = bool(gen.is_supported and not escalated)

        query_id = self.db.log_query(
            user_id=resolved_user_id,
            student_name=resolved_name,
            student_email=resolved_email,
            query_text=clean_query,
            category=gen.category,
            ai_response=gen.answer,
            sources=sources_payload,
            confidence=gen.confidence,
            resolved_by_ai=resolved_by_ai,
            escalated=escalated,
            escalation_reason=gen.escalation_reason if escalated else "",
            engine_mode=gen.engine_mode,
        )

        ticket_info: dict[str, str] | None = None
        if escalated:
            ticket_info = self.ticket_service.escalate_query(
                query_id=query_id,
                user_id=resolved_user_id,
                student_name=resolved_name,
                student_email=resolved_email,
                query_text=clean_query,
                category=gen.category,
                escalation_reason=gen.escalation_reason,
            )

        return ProcessedQueryOutcome(
            query_id=query_id,
            generation=gen,
            retrieved_faqs=retrieved,
            ticket=ticket_info,
        )
