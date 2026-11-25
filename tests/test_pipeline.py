"""Integration tests for SupportPipeline, Demo Mode, Gemini mocking, and anti-hallucination."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from src.ai_engine import StructuredSupportOutput, SupportAIEngine
from src.config import AppConfig, DEFAULT_FAQ_PATH
from src.database import DatabaseManager
from src.knowledge_base import KnowledgeBase
from src.support_service import SupportPipeline
from src.ticket_service import TicketService


class _FakeInteractions:
    def __init__(self, payload: StructuredSupportOutput | Exception) -> None:
        self._payload = payload

    def create(self, **kwargs):  # type: ignore[no-untyped-def]
        if isinstance(self._payload, Exception):
            raise self._payload
        return SimpleNamespace(output_text=self._payload.model_dump_json())


class _FakeGenAIClient:
    def __init__(self, payload: StructuredSupportOutput | Exception) -> None:
        self.interactions = _FakeInteractions(payload)


def _build_pipeline(
    tmp_path: Path,
    *,
    api_key: str = "",
    fake_client: object | None = None,
) -> SupportPipeline:
    config = AppConfig(
        gemini_api_key=api_key,
        gemini_model="gemini-4-hydrogen",
        db_path=tmp_path / "pipeline.db",
        faq_path=DEFAULT_FAQ_PATH,
        demo_mode_forced=False,
    )
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    db = DatabaseManager(config.db_path)
    ticket_service = TicketService(db)
    ai_engine = SupportAIEngine(config=config, client=fake_client)
    return SupportPipeline(kb=kb, ai_engine=ai_engine, db=db, ticket_service=ticket_service)


def test_demo_mode_resolves_known_faq_without_ticket(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path, api_key="")
    outcome = pipeline.handle_query(
        student_name="Anika",
        student_email="anika@student.demo",
        query_text="Where can I download lecture notes and DPP PDFs?",
    )

    assert outcome.generation.engine_mode == "demo"
    assert outcome.generation.category == "Academic"
    assert outcome.generation.is_supported is True
    assert outcome.ticket is None
    assert "FAQ-001" in outcome.generation.cited_faq_ids


def test_demo_mode_auto_escalates_payment_deduction(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path, api_key="")
    outcome = pipeline.handle_query(
        student_name="Raj",
        student_email="raj@student.demo",
        query_text="Money was debited from my bank account via UPI but batch is not activated.",
    )

    assert outcome.generation.category == "Payment"
    assert outcome.ticket is not None
    assert outcome.ticket["priority"] in {"High", "Urgent"}
    assert outcome.ticket["status"] == "Open"


def test_out_of_scope_query_prevents_hallucination_and_escalates(tmp_path: Path) -> None:
    # Even if a fake LLM tries to claim support, retrieval guardrail blocks hallucination
    hallucinating_output = StructuredSupportOutput(
        category="Other",
        answer="Yes, we provide free hostel rooms in Siliguri.",
        is_answer_supported=True,
        needs_escalation=False,
        escalation_reason="",
        confidence=0.95,
        cited_faq_ids=["FAQ-999"],
    )
    pipeline = _build_pipeline(
        tmp_path,
        api_key="fake-key",
        fake_client=_FakeGenAIClient(hallucinating_output),
    )
    outcome = pipeline.handle_query(
        student_name="Ishita",
        student_email="ishita@student.demo",
        query_text="Can I book a hostel dormitory near Siliguri railway station?",
    )

    assert outcome.generation.is_supported is False
    assert outcome.generation.needs_escalation is True
    assert outcome.ticket is not None
    assert "Siliguri" not in outcome.generation.answer or "could not verify" in outcome.generation.answer.lower()


def test_gemini_api_failure_falls_back_gracefully_to_demo_mode(tmp_path: Path) -> None:
    pipeline = _build_pipeline(
        tmp_path,
        api_key="fake-key",
        fake_client=_FakeGenAIClient(RuntimeError("429 Quota exceeded")),
    )
    outcome = pipeline.handle_query(
        student_name="Karan",
        student_email="karan@student.demo",
        query_text="My lecture video keeps buffering at 1080p",
    )

    assert outcome.generation.engine_mode == "demo"
    assert "quota" in outcome.generation.fallback_notice.lower()
    assert outcome.ticket is not None


def test_gemini_auth_failure_does_not_leak_key_and_falls_back(tmp_path: Path) -> None:
    pipeline = _build_pipeline(
        tmp_path,
        api_key="secret-test-key-xyz",
        fake_client=_FakeGenAIClient(RuntimeError("401 API_KEY_INVALID secret-test-key-xyz")),
    )
    outcome = pipeline.handle_query(
        student_name="Riya",
        student_email="riya@student.demo",
        query_text="Where can I download lecture notes?",
    )

    assert outcome.generation.engine_mode == "demo"
    assert "authentication failed" in outcome.generation.fallback_notice.lower()
    assert "secret-test-key-xyz" not in outcome.generation.fallback_notice
    assert outcome.ticket is not None


def test_live_gemini_grounded_resolution_logs_as_live_query(tmp_path: Path) -> None:
    valid_output = StructuredSupportOutput(
        category="Academic",
        answer="Open My Batches, select the subject and chapter, and download the PDF under Notes or DPP.",
        is_answer_supported=True,
        needs_escalation=False,
        escalation_reason="",
        confidence=0.94,
        cited_faq_ids=["FAQ-001"],
    )
    pipeline = _build_pipeline(
        tmp_path,
        api_key="fake-key",
        fake_client=_FakeGenAIClient(valid_output),
    )
    outcome = pipeline.handle_query(
        student_name="Meera",
        student_email="meera@live.edu",
        query_text="Where can I download my lecture notes and DPP PDF?",
    )

    assert outcome.generation.engine_mode == "gemini"
    assert outcome.generation.is_supported is True
    assert outcome.ticket is None
    metrics = pipeline.db.get_metrics()
    assert metrics["live_queries"] == 1
    assert metrics["synthetic_queries"] == 0
