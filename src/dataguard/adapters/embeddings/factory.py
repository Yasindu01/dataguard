"""Chooses the embedding adapter named in the settings. Design pattern: Factory."""

from dataguard.adapters.embeddings.base import EmbeddingModel
from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.config import Settings


class EmbeddingConfigurationError(ValueError):
    """The settings do not describe a usable embedding model."""


def create_embedding_model(settings: Settings) -> EmbeddingModel:
    """Return the adapter for ``DATAGUARD_EMBEDDINGS``: ``tfidf`` or ``sentence-transformers``."""
    if settings.embedding_model == "tfidf":
        return TfidfEmbeddings()
    if settings.embedding_model == "sentence-transformers":
        if not settings.sentence_transformer_name:
            raise EmbeddingConfigurationError("DATAGUARD_SENTENCE_TRANSFORMER is not set")
        from dataguard.adapters.embeddings.sentence_transformers import (
            SentenceTransformerEmbeddings,
        )

        return SentenceTransformerEmbeddings(settings.sentence_transformer_name)
    raise EmbeddingConfigurationError(
        f"Unknown embedding model '{settings.embedding_model}': use tfidf or sentence-transformers"
    )
