import numpy as np
import pytest

from dataguard.adapters.embeddings.factory import (
    EmbeddingConfigurationError,
    create_embedding_model,
)
from dataguard.adapters.embeddings.sentence_transformers import SentenceTransformerEmbeddings
from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.config import load_settings


def test_tfidf_finds_the_closest_text():
    scores = TfidfEmbeddings().similarities(
        ["order date", "unit price"], ["price of one unit", "date of the order", "customer"]
    )

    assert scores.shape == (2, 3)
    assert scores[0].argmax() == 1
    assert scores[1].argmax() == 0


def test_tfidf_gives_one_for_the_same_text_and_zero_for_nothing_in_common():
    scores = TfidfEmbeddings().similarities(["delivery"], ["delivery", "xyz"])

    assert scores[0, 0] == pytest.approx(1.0)
    assert scores[0, 1] == pytest.approx(0.0)


def test_empty_lists_give_an_empty_matrix():
    assert TfidfEmbeddings().similarities([], ["a"]).shape == (0, 1)


class UnitVectors:
    """Stands in for a sentence model: every text becomes a fixed unit vector."""

    vectors = {"a": [1.0, 0.0], "b": [0.0, 1.0], "c": [0.6, 0.8]}

    def encode(self, texts, normalize_embeddings):
        assert normalize_embeddings
        return np.array([self.vectors[text] for text in texts])


def test_sentence_transformer_uses_the_dot_product_of_unit_vectors():
    model = SentenceTransformerEmbeddings("any", model=UnitVectors())

    scores = model.similarities(["a", "b"], ["c"])

    assert scores[:, 0] == pytest.approx([0.6, 0.8])


def test_factory_returns_tfidf_by_default():
    assert isinstance(create_embedding_model(load_settings({})), TfidfEmbeddings)


def test_factory_refuses_an_unknown_model_or_a_missing_name():
    with pytest.raises(EmbeddingConfigurationError, match="Unknown"):
        create_embedding_model(load_settings({"DATAGUARD_EMBEDDINGS": "other"}))
    with pytest.raises(EmbeddingConfigurationError, match="SENTENCE_TRANSFORMER"):
        create_embedding_model(load_settings({"DATAGUARD_EMBEDDINGS": "sentence-transformers"}))
