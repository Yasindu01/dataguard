"""Stage 2 (neural): score every concept that a column may stand for.

Two neural scores are computed and then combined with the weights of the settings:

- an embedding similarity between the column name and the names of the concept;
- the confidence given by the LLM, asked once per file.

Nothing is decided here. The scores only rank the candidates for the symbolic stages.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from rdflib import URIRef

from dataguard.adapters.embeddings.base import EmbeddingModel
from dataguard.adapters.llm.base import LLMClient, LLMUnavailableError
from dataguard.adapters.llm.prompt_builder import ColumnSample, OntologyTerm, render_prompt
from dataguard.config import MatchingConfig
from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.matching.ontology_terms import DataProperty, OntologyTerms, Relation

LLM_TASK = (
    "Each column comes from one CSV file of an online shop. For each column, choose the "
    "ontology terms that the column may contain, best first, with a confidence between 0 "
    "and 1. Use only the given term keys. Leave out a column that fits no term."
)

LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "matches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column": {"type": "string"},
                    "term": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
                "required": ["column", "term", "confidence"],
            },
        }
    },
    "required": ["matches"],
}


@dataclass(frozen=True)
class Concept:
    """A property of a class. ``via`` is the relation from the main class, if there is one.

    Examples: ``orderDate`` of an ``Order`` (no relation), or ``deliveredDate`` of the
    ``ParcelDelivery`` that an ``Order`` reaches through ``orderDelivery``.
    """

    data_property: DataProperty
    target_class: URIRef
    via: Relation | None

    @property
    def main_class(self) -> URIRef:
        """The class of the main entity of the file, if this concept is chosen."""
        return self.via.source if self.via else self.target_class


@dataclass(frozen=True)
class NeuralScores:
    """The scores of every column (rows) for every concept (columns of the matrices).

    ``llm`` is ``None`` for a file when the model was not available; ``llm_notes`` says why.
    """

    concepts: list[Concept]
    embedding: NDArray[np.float64]
    llm: NDArray[np.float64]
    combined: NDArray[np.float64]
    llm_notes: dict[str, str]


def all_concepts(terms: OntologyTerms) -> list[Concept]:
    """Every property of every entity class, directly or through one relation."""
    concepts = []
    for class_iri in sorted(terms.entity_classes):
        concepts += [Concept(prop, class_iri, None) for prop in terms.properties_of(class_iri)]
        for relation in terms.relations_from(class_iri):
            concepts += [
                Concept(prop, relation.target, relation)
                for prop in terms.properties_of(relation.target)
            ]
    return concepts


def concept_texts(concept: Concept, terms: OntologyTerms) -> list[str]:
    """The names that a column header may use for this concept.

    For a concept reached through a relation, the relation name comes first ("customer
    identifier"). If the property is the key of its class, the relation or class name alone
    is enough too, because one column usually holds the key ("customer", "product").
    """
    prop = concept.data_property
    prop_names = [prop.label, *prop.alt_labels]
    if concept.via is None:
        return prop_names
    via_names = [concept.via.label, *concept.via.alt_labels]
    texts = [f"{via} {name}" for via in via_names for name in prop_names]
    if prop.iri in terms.keys.get(concept.target_class, frozenset()):
        class_name = terms.label(concept.target_class)
        texts += [*via_names, class_name, f"{class_name} {prop.label}"]
    return texts


def describe(concept: Concept, terms: OntologyTerms) -> str:
    """A short description for people and for the LLM."""
    text = f"{concept.data_property.label} of {terms.label(concept.target_class)}"
    if concept.via is not None:
        text += f", linked from {terms.label(concept.via.source)} by {concept.via.label}"
    return text


def score_candidates(
    columns: Sequence[ColumnProfile],
    terms: OntologyTerms,
    embeddings: EmbeddingModel,
    llm: LLMClient,
    config: MatchingConfig,
) -> NeuralScores:
    """Compute the embedding, LLM and combined scores of every column and concept."""
    concepts = all_concepts(terms)
    embedding = _embedding_scores(columns, concepts, terms, embeddings)
    llm_scores = np.zeros_like(embedding)
    combined = embedding.copy()
    notes = {}
    for file in dict.fromkeys(column.file for column in columns):
        rows = [i for i, column in enumerate(columns) if column.file == file]
        try:
            llm_scores[rows] = _llm_scores(
                [columns[i] for i in rows], embedding[rows], concepts, terms, llm, config
            )
        except LLMUnavailableError as error:
            notes[file] = f"LLM not used: {error}"
            continue
        total = config.embedding_weight + config.llm_weight
        combined[rows] = (
            config.embedding_weight * embedding[rows] + config.llm_weight * llm_scores[rows]
        ) / total
    return NeuralScores(concepts, embedding, llm_scores, combined, notes)


def _embedding_scores(
    columns: Sequence[ColumnProfile],
    concepts: Sequence[Concept],
    terms: OntologyTerms,
    embeddings: EmbeddingModel,
) -> NDArray[np.float64]:
    """The best similarity between the column name and any name of the concept."""
    texts, owners = [], []
    for index, concept in enumerate(concepts):
        for text in concept_texts(concept, terms):
            texts.append(text)
            owners.append(index)
    similarities = embeddings.similarities([c.text for c in columns], texts)
    scores = np.zeros((len(columns), len(concepts)))
    for text_index, concept_index in enumerate(owners):
        scores[:, concept_index] = np.maximum(scores[:, concept_index], similarities[:, text_index])
    return np.clip(scores, 0.0, 1.0)


def _llm_scores(
    columns: Sequence[ColumnProfile],
    embedding: NDArray[np.float64],
    concepts: Sequence[Concept],
    terms: OntologyTerms,
    llm: LLMClient,
    config: MatchingConfig,
) -> NDArray[np.float64]:
    """Ask the LLM once for the whole file, showing the best candidates of each column.

    Only answers about the columns and term keys that were shown are kept: the model
    cannot add a concept of its own.
    """
    shown: list[int] = []
    for row in embedding:
        for index in np.argsort(-row, kind="stable")[: config.top_candidates]:
            if int(index) not in shown:
                shown.append(int(index))
    keys = {f"t{number}": index for number, index in enumerate(shown, start=1)}
    prompt = render_prompt(
        LLM_TASK,
        [ColumnSample(column.name, column.values) for column in columns],
        [
            OntologyTerm(
                key, describe(concepts[index], terms), concepts[index].data_property.comment
            )
            for key, index in keys.items()
        ],
    )
    answer = llm.ask_json(prompt, LLM_SCHEMA)

    scores = np.zeros((len(columns), len(concepts)))
    rows = {column.name: row for row, column in enumerate(columns)}
    for match in answer["matches"]:
        row, index = rows.get(match["column"]), keys.get(match["term"])
        if row is not None and index is not None:
            scores[row, index] = max(scores[row, index], float(match["confidence"]))
    return scores
