import json

import numpy as np
import pytest

from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.adapters.llm.fake import FakeLLM
from dataguard.config import MatchingConfig
from dataguard.services.matching.candidates import describe, score_candidates
from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.matching.ontology_terms import OntologyTerms


@pytest.fixture(scope="module")
def terms(ontology_service) -> OntologyTerms:
    return OntologyTerms(ontology_service.graph)


COLUMNS = [
    ColumnProfile("o.csv", "order_date", ("2025-03-02T10:24:00",), ("2025-03-02T10:24:00",)),
    ColumnProfile("o.csv", "customer", ("CU10", "CU11"), ("CU10", "CU11")),
]


def best(scores, row, terms) -> str:
    return describe(scores.concepts[int(np.argmax(scores.combined[row]))], terms)


def test_embeddings_rank_the_right_concept_first(terms):
    scores = score_candidates(COLUMNS, terms, TfidfEmbeddings(), FakeLLM(), MatchingConfig())

    assert best(scores, 0, terms) == "order date of order"
    assert best(scores, 1, terms).startswith("identifier of")


def test_without_an_llm_only_the_embeddings_count(terms):
    scores = score_candidates(COLUMNS, terms, TfidfEmbeddings(), FakeLLM(), MatchingConfig())

    assert "LLM not used" in scores.llm_notes["o.csv"]
    assert np.array_equal(scores.combined, scores.embedding)


def test_llm_is_asked_once_per_file_with_masked_values_only(terms):
    llm = FakeLLM([{"matches": []}])

    score_candidates(COLUMNS, terms, TfidfEmbeddings(), llm, MatchingConfig())

    assert len(llm.prompts) == 1
    prompt = json.loads(llm.prompts[0])
    assert prompt["columns"][1] == {"name": "customer", "masked_samples": ["aa99"]}
    assert "CU10" not in llm.prompts[0]
    assert "2025-03-02" not in llm.prompts[0]
    assert len(prompt["ontology_terms"]) <= 2 * MatchingConfig().top_candidates


def test_llm_confidence_is_combined_with_the_weights(terms):
    def respond(prompt):
        keys = {t["label"]: t["key"] for t in json.loads(prompt)["ontology_terms"]}
        key = keys["order date of order"]
        return {"matches": [{"column": "order_date", "term": key, "confidence": 0.8}]}

    config = MatchingConfig(embedding_weight=1, llm_weight=3)
    scores = score_candidates(COLUMNS, terms, TfidfEmbeddings(), FakeLLM(respond=respond), config)

    index = next(
        i for i, c in enumerate(scores.concepts) if describe(c, terms) == "order date of order"
    )
    assert scores.llm[0, index] == 0.8
    assert scores.combined[0, index] == pytest.approx((scores.embedding[0, index] + 3 * 0.8) / 4)


def test_answers_about_unknown_terms_or_columns_are_ignored(terms):
    answer = {
        "matches": [
            {"column": "order_date", "term": "t999", "confidence": 1},
            {"column": "not_a_column", "term": "t1", "confidence": 1},
        ]
    }

    scores = score_candidates(
        COLUMNS, terms, TfidfEmbeddings(), FakeLLM([answer]), MatchingConfig()
    )

    assert not scores.llm.any()
