"""Gemini AI response engine with grounded FAQ RAG and Demo Mode fallback."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Literal

from google import genai
from pydantic import BaseModel, Field

from src.config import AI_MIN_CONFIDENCE, AppConfig, CATEGORIES, KB_MIN_RELEVANCE_SCORE
from src.knowledge_base import RetrievedFAQ

logger = logging.getLogger(__name__)

CategoryLiteral = Literal["Academic", "Technical", "Payment", "Account", "Course", "Other"]

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Payment": (
        "payment", "pay", "upi", "debited", "deducted", "refund", "double",
        "charged twice", "invoice", "gst", "receipt", "emi", "coupon",
        "discount", "scholarship", "transaction", "utr", "bank", "card", "failed",
    ),
    "Technical": (
        "buffer", "buffering", "lag", "freeze", "freezing", "crash", "crashing",
        "video", "audio", "sound", "sync", "download", "offline", "black screen",
        "drm", "white screen", "blank screen", "app", "browser", "player", "error",
    ),
    "Account": (
        "otp", "login", "log in", "sign in", "device", "limit", "phone number",
        "mobile number", "email", "suspended", "blocked", "locked", "password",
        "profile", "account", "logout",
    ),
    "Academic": (
        "dpp", "note", "notes", "pdf", "doubt", "mentor", "faculty", "test",
        "mock", "syllabus", "rank", "percentile", "lecture", "live class",
        "recording", "recorded", "answer key", "marks", "score", "homework",
    ),
    "Course": (
        "batch", "validity", "expiry", "expire", "transfer", "upgrade", "switch",
        "book", "books", "module", "kit", "delivery", "shipping", "tracking",
        "courier", "language", "medium", "hindi", "english", "hinglish",
    ),
    "Other": (
        "certificate", "support", "agent", "human", "helpline", "hours", "sla",
        "contact",
    ),
}

HUMAN_ESCALATION_PATTERNS: tuple[str, ...] = (
    "talk to human",
    "human agent",
    "speak to support",
    "speak to an agent",
    "create ticket",
    "raise a ticket",
    "escalate",
    "debited",
    "deducted",
    "charged twice",
    "double payment",
    "refund",
    "suspended",
    "blocked",
    "lost my old phone",
    "lost phone",
    "change my phone",
    "change phone",
    "update phone",
)


class StructuredSupportOutput(BaseModel):
    """Schema enforced on Gemini structured JSON responses."""

    category: CategoryLiteral = Field(
        description="Best matching student support category."
    )
    answer: str = Field(
        description=(
            "Helpful, concise response grounded strictly in the provided FAQ context. "
            "If the FAQs do not cover the question, state clearly that verified KB "
            "documentation does not cover it and avoid inventing policies or steps."
        )
    )
    is_answer_supported: bool = Field(
        description="True only if the provided FAQs directly answer the student query."
    )
    needs_escalation: bool = Field(
        description=(
            "True if the query requires human verification, billing/account action, "
            "explicitly asks for a human agent, or is unsupported by the FAQs."
        )
    )
    escalation_reason: str = Field(
        description="Short reason for escalation, or empty string if no escalation is needed."
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Model confidence between 0.0 and 1.0 based on FAQ grounding.",
    )
    cited_faq_ids: list[str] = Field(
        description="List of FAQ IDs (e.g. FAQ-001) actually used to formulate the answer."
    )


@dataclass(frozen=True)
class SupportGenerationResult:
    """Unified output returned by either Gemini AI or Rule-Based Demo Mode."""

    category: str
    answer: str
    is_supported: bool
    needs_escalation: bool
    escalation_reason: str
    confidence: float
    cited_faq_ids: tuple[str, ...]
    engine_mode: str  # "gemini" | "demo"
    fallback_notice: str = ""


def classify_query_rule_based(
    query: str,
    retrieved_faqs: list[RetrievedFAQ] | None = None,
) -> str:
    """Classify a student query into one of the six support categories."""
    q_lower = query.lower()
    scores: dict[str, int] = {cat: 0 for cat in CATEGORIES}

    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if " " in kw:
                if kw in q_lower:
                    scores[category] += 3
            elif re.search(rf"\b{re.escape(kw)}\b", q_lower):
                scores[category] += 2

    if retrieved_faqs:
        top_faq = retrieved_faqs[0]
        if top_faq.score >= KB_MIN_RELEVANCE_SCORE:
            scores[top_faq.faq.category] += 2

    best_cat = max(CATEGORIES, key=lambda c: scores[c])
    return best_cat if scores[best_cat] > 0 else "Other"


def detect_human_escalation_signal(
    query: str,
    retrieved_faqs: list[RetrievedFAQ],
) -> tuple[bool, str]:
    """Detect deterministic triggers that require human ticket escalation."""
    q_lower = query.lower()
    for phrase in HUMAN_ESCALATION_PATTERNS:
        if phrase in q_lower:
            return True, f"Requires human verification or billing/account action ('{phrase}')"

    if retrieved_faqs and retrieved_faqs[0].score >= KB_MIN_RELEVANCE_SCORE:
        top = retrieved_faqs[0].faq
        if top.requires_human_action and any(
            word in q_lower
            for word in ("not activated", "pending", "twice", "refund", "suspended", "blocked", "lost", "unable")
        ):
            return True, f"Matched policy ({top.id}) requires manual specialist review"

    return False, ""


def classify_api_failure(exc: Exception) -> tuple[str, str]:
    """Return a safe (user_notice, escalation_reason) pair without leaking credentials."""
    msg = str(exc).lower()
    if any(tok in msg for tok in ("429", "resource_exhausted", "quota", "rate limit", "rate_limit")):
        return (
            "Gemini API quota or rate limit was reached. Switched automatically to "
            "Rule-Based Demo Mode so your query is still handled safely.",
            "Gemini API quota limit reached; escalated for reliable specialist follow-up",
        )
    if any(tok in msg for tok in ("401", "403", "api_key_invalid", "invalid api key", "unauthenticated", "permission_denied", "revoked")):
        return (
            "Gemini API authentication failed. Please check or rotate GEMINI_API_KEY in .env. "
            "Switched automatically to Rule-Based Demo Mode.",
            "Gemini API authentication error; escalated for reliable specialist follow-up",
        )
    if any(tok in msg for tok in ("timeout", "timed out", "connection", "network", "unavailable", "503")):
        return (
            "Gemini API timed out or is temporarily unreachable. Switched automatically to "
            "Rule-Based Demo Mode so your query is still handled safely.",
            "Gemini API temporarily unavailable; escalated for reliable specialist follow-up",
        )
    return (
        "Gemini API request could not be completed. Switched automatically to "
        "Rule-Based Demo Mode so your query is still handled safely.",
        "AI service unavailable; escalated for reliable specialist follow-up",
    )


class SupportAIEngine:
    """Orchestrates grounded Gemini interactions and rule-based Demo Mode fallback."""

    def __init__(self, config: AppConfig, client: object | None = None) -> None:
        self.config = config
        self._client = client

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client  # type: ignore[return-value]
        return genai.Client(api_key=self.config.gemini_api_key)

    def generate_response(
        self,
        query: str,
        retrieved_faqs: list[RetrievedFAQ],
        force_escalation: bool = False,
    ) -> SupportGenerationResult:
        """Generate a grounded classification, answer, and escalation decision."""
        clean_query = query.strip()
        if not clean_query:
            raise ValueError("Student query cannot be empty.")

        # Pre-check deterministic KB grounding and escalation triggers
        top_score = retrieved_faqs[0].score if retrieved_faqs else 0.0
        has_kb_match = bool(retrieved_faqs) and top_score >= KB_MIN_RELEVANCE_SCORE
        heuristic_escalate, heuristic_reason = detect_human_escalation_signal(
            clean_query, retrieved_faqs
        )

        if not self.config.ai_configured:
            return self._generate_demo_response(
                query=clean_query,
                retrieved_faqs=retrieved_faqs,
                has_kb_match=has_kb_match,
                heuristic_escalate=heuristic_escalate or force_escalation,
                heuristic_reason=heuristic_reason
                or ("Student requested escalation to human support" if force_escalation else ""),
                fallback_notice="",
            )

        try:
            ai_result = self._call_gemini(clean_query, retrieved_faqs)
            return self._apply_grounding_guardrails(
                ai_result=ai_result,
                retrieved_faqs=retrieved_faqs,
                has_kb_match=has_kb_match,
                heuristic_escalate=heuristic_escalate or force_escalation,
                heuristic_reason=heuristic_reason
                or ("Student requested escalation to human support" if force_escalation else ""),
            )
        except Exception as exc:
            logger.warning("Gemini API call failed (%s), falling back to Demo Mode", type(exc).__name__)
            fallback_notice, api_esc_reason = classify_api_failure(exc)
            return self._generate_demo_response(
                query=clean_query,
                retrieved_faqs=retrieved_faqs,
                has_kb_match=has_kb_match,
                heuristic_escalate=True,
                heuristic_reason=heuristic_reason or api_esc_reason,
                fallback_notice=fallback_notice,
            )

    def _call_gemini(
        self,
        query: str,
        retrieved_faqs: list[RetrievedFAQ],
    ) -> StructuredSupportOutput:
        """Call Google Gemini via the official google-genai Interactions API."""
        client = self._get_client()

        if retrieved_faqs:
            context_blocks = [
                (
                    f"[{item.faq.id}] (Category: {item.faq.category}, Relevance: {item.score:.2f})\n"
                    f"Title: {item.faq.title}\n"
                    f"Question: {item.faq.question}\n"
                    f"Verified Answer: {item.faq.answer}\n"
                    f"Requires Human Action: {item.faq.requires_human_action}"
                )
                for item in retrieved_faqs
            ]
            kb_context = "\n\n".join(context_blocks)
        else:
            kb_context = "NO RELEVANT FAQ ARTICLES FOUND."

        system_instruction = (
            "You are EduResolve AI, an enterprise student support automation assistant for an EdTech platform. "
            "Follow these strict rules:\n"
            "1. Classify the student query into exactly one category: Academic, Technical, Payment, Account, Course, or Other.\n"
            "2. Ground your answer ONLY in the retrieved Knowledge Base FAQs provided below.\n"
            "3. NEVER invent refund timelines, prices, URLs, phone numbers, batch dates, or policies not explicitly stated in the FAQs.\n"
            "4. If the retrieved FAQs do not directly answer the query (or NO RELEVANT FAQ ARTICLES FOUND), set "
            "is_answer_supported=false, needs_escalation=true, confidence<=0.35, cited_faq_ids=[], and politely state that "
            "the Knowledge Base does not cover this specific request so a support ticket is being created.\n"
            "5. If the issue involves an active payment deduction/double charge, account suspension, lost-device reset, "
            "phone number change, or explicit request for human support, set needs_escalation=true and explain next steps clearly."
        )

        prompt = (
            f"RETRIEVED KNOWLEDGE BASE ARTICLES:\n{kb_context}\n\n"
            f"STUDENT QUERY:\n{query}\n\n"
            "Return valid JSON adhering strictly to the schema."
        )

        interaction = client.interactions.create(
            model=self.config.gemini_model,
            system_instruction=system_instruction,
            input=prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": StructuredSupportOutput.model_json_schema(),
            },
            store=False,
        )
        if not interaction.output_text:
            raise RuntimeError("Empty response received from Gemini Interactions API.")
        return StructuredSupportOutput.model_validate_json(interaction.output_text)

    def _apply_grounding_guardrails(
        self,
        *,
        ai_result: StructuredSupportOutput,
        retrieved_faqs: list[RetrievedFAQ],
        has_kb_match: bool,
        heuristic_escalate: bool,
        heuristic_reason: str,
    ) -> SupportGenerationResult:
        """Enforce anti-hallucination and escalation invariants over LLM output."""
        valid_ids = {item.faq.id for item in retrieved_faqs}
        cited = tuple(fid for fid in ai_result.cited_faq_ids if fid in valid_ids)
        has_invalid_citation = bool(ai_result.cited_faq_ids) and not cited

        # Prevent hallucinated answers when KB retrieval had no strong match or citations were fabricated
        if (
            not has_kb_match
            or not ai_result.is_answer_supported
            or ai_result.confidence < AI_MIN_CONFIDENCE
            or has_invalid_citation
        ):
            safe_answer = (
                ai_result.answer
                if not ai_result.is_answer_supported and ai_result.needs_escalation
                else (
                    "I could not verify a complete answer for this question in our Knowledge Base. "
                    "To prevent inaccurate guidance, I have escalated your request to a human support specialist."
                )
            )
            reason = (
                ai_result.escalation_reason
                or heuristic_reason
                or "Low Knowledge Base grounding confidence (prevented unsupported answer)"
            )
            return SupportGenerationResult(
                category=ai_result.category,
                answer=safe_answer,
                is_supported=False,
                needs_escalation=True,
                escalation_reason=reason,
                confidence=round(min(ai_result.confidence, 0.45), 2),
                cited_faq_ids=cited if has_kb_match else (),
                engine_mode="gemini",
            )

        if not cited and retrieved_faqs:
            cited = (retrieved_faqs[0].faq.id,)

        needs_esc = bool(ai_result.needs_escalation or heuristic_escalate)
        esc_reason = ai_result.escalation_reason or heuristic_reason

        return SupportGenerationResult(
            category=ai_result.category,
            answer=ai_result.answer.strip(),
            is_supported=True,
            needs_escalation=needs_esc,
            escalation_reason=esc_reason if needs_esc else "",
            confidence=round(float(ai_result.confidence), 2),
            cited_faq_ids=cited,
            engine_mode="gemini",
        )

    def _generate_demo_response(
        self,
        *,
        query: str,
        retrieved_faqs: list[RetrievedFAQ],
        has_kb_match: bool,
        heuristic_escalate: bool,
        heuristic_reason: str,
        fallback_notice: str,
    ) -> SupportGenerationResult:
        """Deterministic rule-based Demo Mode grounded in retrieved FAQs."""
        category = classify_query_rule_based(query, retrieved_faqs)

        if not has_kb_match:
            return SupportGenerationResult(
                category=category,
                answer=(
                    "[Demo Mode — Rule-Based] I could not find a verified Knowledge Base article "
                    "that directly answers your request. To avoid guessing, I have automatically "
                    "escalated this query to a human support specialist."
                ),
                is_supported=False,
                needs_escalation=True,
                escalation_reason=heuristic_reason or "No matching Knowledge Base FAQ above relevance threshold",
                confidence=round(retrieved_faqs[0].score if retrieved_faqs else 0.12, 2),
                cited_faq_ids=(),
                engine_mode="demo",
                fallback_notice=fallback_notice,
            )

        top = retrieved_faqs[0]
        cited = (top.faq.id,)
        confidence = round(min(0.95, max(0.65, 0.55 + top.score * 0.45)), 2)

        if heuristic_escalate:
            answer = (
                f"[Demo Mode — Rule-Based] Based on **{top.faq.title}** ({top.faq.id}):\n\n"
                f"{top.faq.answer}\n\n"
                "Because this request requires account or payment verification by our team, "
                "a support ticket has been created automatically."
            )
            return SupportGenerationResult(
                category=top.faq.category if category == "Other" else category,
                answer=answer,
                is_supported=True,
                needs_escalation=True,
                escalation_reason=heuristic_reason or "Manual specialist review required",
                confidence=confidence,
                cited_faq_ids=cited,
                engine_mode="demo",
                fallback_notice=fallback_notice,
            )

        answer = (
            f"[Demo Mode — Rule-Based] Based on **{top.faq.title}** ({top.faq.id}):\n\n"
            f"{top.faq.answer}"
        )
        return SupportGenerationResult(
            category=top.faq.category if category == "Other" else category,
            answer=answer,
            is_supported=True,
            needs_escalation=False,
            escalation_reason="",
            confidence=confidence,
            cited_faq_ids=cited,
            engine_mode="demo",
            fallback_notice=fallback_notice,
        )
