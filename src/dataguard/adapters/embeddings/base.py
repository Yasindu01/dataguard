"""The interface of every embedding adapter.

Design pattern: Adapter. The matching service compares texts through ``EmbeddingModel`` and
does not know which model computes the vectors.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray


class EmbeddingModel(ABC):
    """Turns texts into vectors, so that similar texts get similar vectors."""

    @abstractmethod
    def similarities(self, queries: Sequence[str], documents: Sequence[str]) -> NDArray[np.float64]:
        """Return a matrix with one row per query and one column per document.

        Each value is the cosine similarity, between 0 (nothing in common) and 1 (the same).
        """
