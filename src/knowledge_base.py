"""TF-IDF & keyword-weighted Knowledge Base retrieval engine."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from src.config import CATEGORIES, DEFAULT_FAQ_PATH, KB_TOP_K

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do",
        "does", "for", "from", "how", "i", "if", "in", "into", "is", "it", "me",
        "my", "of", "on", "or", "our", "so", "that", "the", "their", "them",
        "there", "these", "this", "to", "up", "was", "we", "what", "when",
        "where", "which", "who", "why", "will", "with", "you", "your", "am",
    }
)


def tokenize(text: str) -> list[str]:
    """Normalize, tokenize, and lightly stem English/EdTech query terms."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    tokens: list[str] = []
    for raw in cleaned.split():
        if raw in STOPWORDS or len(raw) <= 1:
            continue
        token = raw
        if len(token) > 4 and token.endswith("ing"):
            token = token[:-3]
        elif len(token) > 3 and token.endswith("ed"):
            token = token[:-2]
        elif len(token) > 3 and token.endswith("es"):
            token = token[:-2]
        elif len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        tokens.append(token)
    return tokens


@dataclass(frozen=True)
class FAQItem:
    """Represents a single structured Knowledge Base FAQ article."""

    id: str
    category: str
    title: str
    question: str
    answer: str
    tags: tuple[str, ...]
    requires_human_action: bool = False


@dataclass(frozen=True)
class RetrievedFAQ:
    """FAQ paired with normalized relevance score (0.0 to 1.0)."""

    faq: FAQItem
    score: float
    matched_terms: tuple[str, ...]


class KnowledgeBase:
    """In-memory TF-IDF + tag-boosted retriever over synthetic student FAQs."""

    def __init__(self, faqs: list[FAQItem]) -> None:
        self.faqs: list[FAQItem] = faqs
        self._doc_tokens: list[list[str]] = []
        self._doc_tf: list[Counter[str]] = []
        self._tag_tokens: list[set[str]] = []
        self._idf: dict[str, float] = {}
        self._doc_norms: list[float] = []
        self._build_index()

    @classmethod
    def from_json(cls, path: Path = DEFAULT_FAQ_PATH) -> "KnowledgeBase":
        """Load FAQ articles from JSON and build the search index."""
        raw_items = json.loads(path.read_text(encoding="utf-8"))
        faqs = [
            FAQItem(
                id=str(item["id"]),
                category=str(item["category"]) if item["category"] in CATEGORIES else "Other",
                title=str(item["title"]),
                question=str(item["question"]),
                answer=str(item["answer"]),
                tags=tuple(str(t).lower() for t in item.get("tags", [])),
                requires_human_action=bool(item.get("requires_human_action", False)),
            )
            for item in raw_items
        ]
        return cls(faqs)

    def _build_index(self) -> None:
        self._doc_tokens.clear()
        self._doc_tf.clear()
        self._tag_tokens.clear()
        self._doc_norms.clear()

        df: Counter[str] = Counter()
        for faq in self.faqs:
            # Weight title and tags higher by repeating them in indexed text
            combined = (
                f"{faq.title} {faq.title} {faq.question} {faq.question} "
                f"{' '.join(faq.tags)} {' '.join(faq.tags)} {faq.answer}"
            )
            tokens = tokenize(combined)
            tf = Counter(tokens)
            self._doc_tokens.append(tokens)
            self._doc_tf.append(tf)

            tag_toks: set[str] = set()
            for tag in faq.tags:
                tag_toks.update(tokenize(tag))
            self._tag_tokens.append(tag_toks)

            for term in tf.keys():
                df[term] += 1

        n_docs = max(len(self.faqs), 1)
        self._idf = {
            term: math.log((n_docs + 1.0) / (freq + 1.0)) + 1.0
            for term, freq in df.items()
        }

        for tf in self._doc_tf:
            sq_sum = sum((count * self._idf.get(term, 1.0)) ** 2 for term, count in tf.items())
            self._doc_norms.append(math.sqrt(sq_sum) or 1.0)

    def retrieve(
        self,
        query: str,
        top_k: int = KB_TOP_K,
        category_hint: str | None = None,
    ) -> list[RetrievedFAQ]:
        """Return top_k FAQs sorted by cosine similarity + tag/category boost."""
        query_tokens = tokenize(query)
        if not query_tokens or not self.faqs:
            return []

        q_tf = Counter(query_tokens)
        q_weights = {term: count * self._idf.get(term, 1.0) for term, count in q_tf.items()}
        q_norm = math.sqrt(sum(w * w for w in q_weights.values())) or 1.0
        q_lower = query.lower()

        q_raw_tokens = re.findall(r"[a-z0-9]+", query.lower())
        stem_to_raw: dict[str, str] = {}
        for raw_tok in q_raw_tokens:
            stemmed = tokenize(raw_tok)
            if stemmed:
                stem_to_raw.setdefault(stemmed[0], raw_tok)

        results: list[RetrievedFAQ] = []
        for idx, faq in enumerate(self.faqs):
            doc_tf = self._doc_tf[idx]
            dot = 0.0
            matched: list[str] = []
            for term, q_w in q_weights.items():
                if term in doc_tf:
                    d_w = doc_tf[term] * self._idf.get(term, 1.0)
                    dot += q_w * d_w
                    matched.append(stem_to_raw.get(term, term))

            cosine = dot / (q_norm * self._doc_norms[idx])
            unique_matched = set(matched)
            coverage = len(unique_matched) / max(len(q_tf), 1)

            # Dampen accidental single-word homonym matches in multi-word queries
            if len(q_tf) >= 3 and len(unique_matched) < 2:
                cosine *= 0.35

            # Phrase/tag boost only when there is meaningful query coverage
            tag_hits = sum(1 for tag in faq.tags if tag in q_lower)
            tag_tok_overlap = len(set(query_tokens) & self._tag_tokens[idx])
            if len(unique_matched) >= 2 or len(q_tf) <= 2:
                boost = min(0.22, tag_hits * 0.10 + tag_tok_overlap * 0.03)
            else:
                boost = 0.0

            if category_hint and faq.category == category_hint and coverage >= 0.34:
                boost += 0.05

            final_score = min(1.0, round(cosine + boost, 4))
            if final_score > 0.0 and matched:
                results.append(
                    RetrievedFAQ(
                        faq=faq,
                        score=final_score,
                        matched_terms=tuple(sorted(unique_matched)),
                    )
                )

        results.sort(key=lambda r: r.score, reverse=True)
        return results[:top_k]

    def filter_faqs(self, category: str = "All", search_text: str = "") -> list[FAQItem]:
        """Filter FAQs for the Knowledge Base browser page."""
        items = self.faqs
        if category and category != "All":
            items = [f for f in items if f.category == category]
        q = search_text.strip().lower()
        if q:
            items = [
                f
                for f in items
                if q in f.title.lower()
                or q in f.question.lower()
                or q in f.answer.lower()
                or any(q in t for t in f.tags)
            ]
        return items
