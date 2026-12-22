"""Grounded RAG quality and semantic-cache regressions for the Vertex fixture.

Run with ``pytest evals/test_rag.py`` against a pgvector database and Redis.
The answer and judge models require LLM_API_KEY and DEEPEVAL_API_KEY.
"""
import json
import os
import re
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import pytest
from deepeval.metrics import AnswerRelevancyMetric, ContextualRecallMetric, FaithfulnessMetric
from deepeval.models import OpenAIModel
from deepeval.test_case import LLMTestCase

from backend.app.config import settings
from backend.app.db import SessionLocal, init_db
from backend.app.models import Document, User
from backend.app.services import cache
from backend.app.services.embeddings import get_embedder
from backend.app.services.grounding import REFUSAL, refusal
from backend.app.services.ingestion import ingest_document
from backend.app.services.llm import generate_answer
from backend.app.services.retrieval import filter_relevant, retrieve

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "evals" / "fixtures" / "Vertex_Sales_Register_FY2026.pdf"
DATASET = ROOT / "evals" / "test_dataset.json"
REPORT_DIR = Path(os.getenv("EVAL_REPORT_DIR", "/tmp/rag-docqa-eval"))
CASES = json.loads(DATASET.read_text(encoding="utf-8"))
QUALITY_CATEGORIES = {
    "factual": 6,
    "correction_notice": 5,
    "similar_names": 4,
    "cross_document_comparison": 5,
    "multi_step": 4,
    "unanswerable": 4,
}


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _contains_value(actual: str, expected: str) -> bool:
    if re.search(r"[A-Za-z]", expected):
        return expected.casefold() in actual.casefold()
    digits = _digits(expected)
    return not digits or digits in {_digits(token) for token in re.findall(r"\d[\d,.]*", actual)}


def _check_expected_facts(case: dict, answer: str) -> None:
    for name in case["expected_names"]:
        assert name.casefold() in answer.casefold(), f"{case['id']} missing expected name: {name}"
    for value in case["expected_values"]:
        assert _contains_value(answer, value), f"{case['id']} missing expected value: {value}"


def test_dataset_contract():
    assert len(CASES) == 28
    assert Counter(case["category"] for case in CASES) == Counter(QUALITY_CATEGORIES)
    assert len({case["id"] for case in CASES}) == len(CASES)
    for case in CASES:
        assert {"id", "category", "question", "expected_answer", "source_pages", "should_refuse"} <= case.keys()
        if case["should_refuse"]:
            assert case["source_pages"] == []
        else:
            assert case["source_pages"] and all(page > 0 for page in case["source_pages"])


def _new_eval_user_and_document() -> tuple[int, int]:
    init_db()
    email = f"eval-{uuid.uuid4().hex}@example.invalid"
    with SessionLocal() as db:
        user = User(email=email, password_hash="eval-only")
        db.add(user)
        db.commit()
        db.refresh(user)
        doc = Document(
            user_id=user.id,
            filename=FIXTURE.name,
            stored_path=str(FIXTURE),
            status="queued",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        return user.id, doc.id


def _remove_eval_records(user_id: int) -> None:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
            db.commit()


@pytest.fixture
def indexed_fixture(monkeypatch):
    assert FIXTURE.is_file(), f"Missing PDF fixture: {FIXTURE}"
    user_id, document_id = _new_eval_user_and_document()
    monkeypatch.setattr(settings, "cache_enabled", False)
    try:
        ingest_document(document_id)
        with SessionLocal() as db:
            doc = db.get(Document, document_id)
            assert doc is not None and doc.status == "ready", (
                f"Fixture ingestion failed: {doc.error if doc else 'document disappeared'}"
            )
            yield user_id, document_id
    finally:
        _remove_eval_records(user_id)


def _metric_model() -> OpenAIModel:
    if not settings.llm_api_key:
        pytest.fail("LLM_API_KEY is required for answer generation.")
    api_key = os.environ.get("DEEPEVAL_API_KEY")
    if not api_key:
        pytest.fail("DEEPEVAL_API_KEY is required for the RAG quality evaluation.")
    return OpenAIModel(
        model=os.getenv("DEEPEVAL_MODEL", "gpt-4o-mini"),
        api_key=api_key,
    )


def _write_quality_report(scores, failures, processed_cases, refusals_confirmed):
    categories = {}
    for category, expected_count in QUALITY_CATEGORIES.items():
        category_scores = scores.get(category, {})
        metric_scores = {
            metric: round(sum(values) / len(values), 4)
            for metric, values in category_scores.items()
            if values
        }
        evaluated_cases = (
            refusals_confirmed if category == "unanswerable" else
            len(next(iter(category_scores.values()), []))
        )
        categories[category] = {
            "case_count": expected_count,
            "evaluated_cases": evaluated_cases,
            "refusal_cases": evaluated_cases if category == "unanswerable" else 0,
            "scores": metric_scores,
        }
    report = {
        "threshold": 0.8,
        "processed_cases": processed_cases,
        "categories": categories,
        "failures": failures,
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "category-scores.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


def test_rag_quality(indexed_fixture, monkeypatch):
    user_id, document_id = indexed_fixture
    monkeypatch.setattr(settings, "cache_enabled", False)
    scores: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    failures = []
    processed_cases = refusals_confirmed = 0
    try:
        model = _metric_model()
        metrics = {
            "faithfulness": FaithfulnessMetric(threshold=0.8, model=model, include_reason=True),
            "answer_relevancy": AnswerRelevancyMetric(threshold=0.8, model=model, include_reason=True),
            "contextual_recall": ContextualRecallMetric(threshold=0.8, model=model, include_reason=True),
        }
        with SessionLocal() as db:
            for case in CASES:
                hits = retrieve(
                    db,
                    user_id,
                    case["question"],
                    document_ids=[document_id],
                    mode="hybrid",
                    rerank=True,
                    mmr=False,
                )
                relevant = filter_relevant(hits)
                if not hits or not relevant:
                    answer = refusal()
                else:
                    answer = generate_answer(case["question"], relevant, [])
                processed_cases += 1
                if case["should_refuse"]:
                    assert not answer.is_grounded, f"{case['id']} should have been refused: {answer.answer}"
                    assert REFUSAL.casefold() in answer.answer.casefold(), (
                        f"{case['id']} used an unexpected refusal: {answer.answer}"
                    )
                    assert not answer.citations, f"{case['id']} refusal included citations"
                    refusals_confirmed += 1
                    continue

                assert answer.is_grounded, f"{case['id']} unexpectedly refused: {answer.answer}"
                assert answer.citations, f"{case['id']} returned no citations"
                citation_pages = {citation.page for citation in answer.citations}
                assert set(case["source_pages"]).issubset(citation_pages), (
                    f"{case['id']} cited pages {sorted(citation_pages)}, expected all of "
                    f"{case['source_pages']}"
                )
                _check_expected_facts(case, answer.answer)

                test_case = LLMTestCase(
                    input=case["question"],
                    actual_output=answer.answer,
                    expected_output=case["expected_answer"],
                    retrieval_context=[hit.content for hit in relevant],
                )
                for name, metric in metrics.items():
                    metric.measure(test_case)
                    score = float(metric.score or 0.0)
                    scores[case["category"]][name].append(score)
                    if not metric.is_successful():
                        failures.append(
                            {
                                "id": case["id"],
                                "metric": name,
                                "score": score,
                                "reason": metric.reason,
                            }
                        )
    finally:
        _write_quality_report(scores, failures, processed_cases, refusals_confirmed)
    assert not failures, f"DeepEval metric scores below 0.8: {json.dumps(failures, indent=2)}"


def test_semantic_cache_specificity(monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", True)
    embedder = get_embedder()
    original = "What was Amit Verma's Q1 net revenue?"
    paraphrase = "How much net revenue did Amit Verma generate in Q1?"
    negative_queries = {
        "different_person": "What was Amit Varma's Q1 net revenue?",
        "different_quarter": "What was Amit Verma's Q2 net revenue?",
        "different_metric": "What was Amit Verma's Q1 commission?",
    }
    key = cache.make_key(int(uuid.uuid4().int % 1_000_000_000), [int(uuid.uuid4().int % 1_000_000_000)])
    client = cache._redis()
    client.delete(key)
    false_hits = []
    try:
        original_vector = embedder.embed_query(original)
        cache.store(key, original, original_vector, {"answer": "fixture"}, [])
        paraphrase_hit = cache.lookup(key, paraphrase, embedder.embed_query(paraphrase)) is not None
        for label, query in negative_queries.items():
            if cache.lookup(key, query, embedder.embed_query(query)) is not None:
                false_hits.append({"case": label, "query": query})
    finally:
        client.delete(key)

    cache_report = {
        "similarity_threshold": settings.cache_similarity,
        "paraphrase": {"query": paraphrase, "hit": paraphrase_hit},
        "negative_queries": negative_queries,
        "false_hits": false_hits,
        "proposed_fix": (
            "Before changing cache code, test an intent/entity fingerprint that requires "
            "matching employee, quarter, and metric slots in addition to embedding similarity."
        ),
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "cache-specificity.json").write_text(
        json.dumps(cache_report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(cache_report, indent=2))
    assert paraphrase_hit, "Semantic cache missed the approved paraphrase."
    assert not false_hits, f"Semantic cache produced false hits: {', '.join(false_hits)}"
