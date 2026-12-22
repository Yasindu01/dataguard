"""Optional adapter for sentence-transformers models.

The library and its model files are large, so they are not installed by default. Install the
``embeddings`` extra and set ``DATAGUARD_EMBEDDINGS=sentence-transformers`` to use it.
"""

from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from dataguard.adapters.embeddings.base import EmbeddingModel


class SentenceTransformerEmbeddings(EmbeddingModel):
    """Compares texts by meaning with a neural sentence model. Design pattern: Adapter."""

    def __init__(self, model_name: str, model: Any = None) -> None:
        """Load the model. ``model`` lets the tests give a replacement object."""
        if model is None:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(model_name)
        self._model = model

    def similarities(self, queries: Sequence[str], documents: Sequence[str]) -> NDArray[np.float64]:
        """Encode both lists as unit vectors; their dot product is the cosine similarity."""
        if not queries or not documents:
            return np.zeros((len(queries), len(documents)))
        query_vectors = self._model.encode(list(queries), normalize_embeddings=True)
        document_vectors = self._model.encode(list(documents), normalize_embeddings=True)
        return np.asarray(query_vectors @ document_vectors.T, dtype=np.float64)
