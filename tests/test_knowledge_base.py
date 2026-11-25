"""Tests for KnowledgeBase FAQ loading, filtering, and TF-IDF retrieval."""

from __future__ import annotations

from src.config import DEFAULT_FAQ_PATH
from src.knowledge_base import KnowledgeBase


def test_faq_dataset_has_at_least_20_entries_across_categories() -> None:
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    assert len(kb.faqs) >= 20
    categories = {faq.category for faq in kb.faqs}
    assert {"Academic", "Technical", "Payment", "Account", "Course", "Other"}.issubset(categories)


def test_retrieve_returns_relevant_dpp_faq() -> None:
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    results = kb.retrieve("How can I download lecture notes and DPP PDF?")
    assert results
    assert results[0].faq.id == "FAQ-001"
    assert results[0].score > 0.3
    assert results[0].matched_terms


def test_retrieve_returns_relevant_payment_faq() -> None:
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    results = kb.retrieve("Money was debited via UPI but my batch is still not activated")
    assert results
    assert results[0].faq.id == "FAQ-011"
    assert results[0].faq.category == "Payment"


def test_retrieve_empty_or_out_of_scope_query_has_low_or_no_match() -> None:
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    assert kb.retrieve("   ") == []
    out_of_scope = kb.retrieve("Book me a flight ticket to Paris next Tuesday")
    assert not out_of_scope or out_of_scope[0].score < 0.16


def test_filter_faqs_by_category_and_search() -> None:
    kb = KnowledgeBase.from_json(DEFAULT_FAQ_PATH)
    tech_only = kb.filter_faqs(category="Technical")
    assert tech_only
    assert all(f.category == "Technical" for f in tech_only)

    invoice_hits = kb.filter_faqs(category="All", search_text="GST")
    assert len(invoice_hits) == 1
    assert invoice_hits[0].id == "FAQ-014"
