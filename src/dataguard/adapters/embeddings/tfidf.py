"""TF-IDF of character n-grams: the default embedding, with nothing to download."""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from dataguard.adapters.embeddings.base import EmbeddingModel


class TfidfEmbeddings(EmbeddingModel):
    """Compares texts by the short pieces of letters they share. Design pattern: Adapter.

    A text is cut into pieces of 2 to 4 characters inside each word: "order date" gives
    " o", "or", "ord", "orde", ... Two texts are similar when they share many pieces, and
    rare pieces count more than common ones (that is what TF-IDF does). This works well for
    abbreviations such as "ord_dt", which share pieces with "order date".
    """

    def similarities(self, queries: Sequence[str], documents: Sequence[str]) -> NDArray[np.float64]:
        """Fit the vocabulary on all texts of this call, then compare them."""
        if not queries or not documents:
            return np.zeros((len(queries), len(documents)))
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=True)
        vectors = vectorizer.fit_transform([*queries, *documents])
        query_vectors = vectors[: len(queries)]
        document_vectors = vectors[len(queries) :]
        return np.asarray(cosine_similarity(query_vectors, document_vectors), dtype=np.float64)
