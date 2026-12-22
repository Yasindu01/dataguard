"""Stage 1: choose the part of the ontology that the language model may see.

The whole file is not sent: only the terms close to the request (by embedding similarity of
the labels), the classes they belong to, and the small vocabulary used to write constraints.
"""

from collections.abc import Sequence

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.namespace import SKOS
from rdflib.term import Node

from dataguard.adapters.embeddings.base import EmbeddingModel
from dataguard.adapters.llm.prompt_builder import OntologyTerm
from dataguard.services.namespaces import DG, SCHEMA, short_name

DQV_DIMENSION = URIRef("http://www.w3.org/ns/dqv#Dimension")
TERM_TYPES = (OWL.Class, OWL.DatatypeProperty, OWL.ObjectProperty)
NAMESPACES = (str(DG), str(SCHEMA))


def ontology_terms(ontology: Graph) -> list[URIRef]:
    """The classes and properties of schema.org and DataGuard, sorted by IRI."""
    found = {
        subject
        for term_type in TERM_TYPES
        for subject in ontology.subjects(RDF.type, term_type)
        if isinstance(subject, URIRef) and str(subject).startswith(NAMESPACES)
    }
    return sorted(found, key=str)


def term_text(ontology: Graph, term: URIRef) -> str:
    """The label and the synonyms of a term, used to compare it with a request."""
    labels = [str(ontology.value(term, RDFS.label) or short_name(term))]
    labels += sorted(str(label) for label in ontology.objects(term, SKOS.altLabel))
    return ", ".join(labels)


def constraint_vocabulary(ontology: Graph) -> list[URIRef]:
    """The terms needed to write a constraint: the class, its properties and their values."""
    found: set[Node] = {DG.QualityConstraint}
    found |= set(ontology.subjects(RDFS.domain, DG.QualityConstraint))
    # dg:onClass, dg:onProperty and dg:value are annotation properties, which have no domain.
    found |= {
        p for p in ontology.subjects(RDF.type, OWL.AnnotationProperty) if str(p).startswith(DG)
    }
    for value_class in (DG.ConstraintType, DG.Severity, DQV_DIMENSION):
        found |= set(ontology.subjects(RDF.type, value_class))
    return sorted((t for t in found if isinstance(t, URIRef)), key=str)


def nearby_terms(
    ontology: Graph, request_text: str, embeddings: EmbeddingModel, count: int
) -> list[URIRef]:
    """The ``count`` terms most similar to the request, plus the classes they are about."""
    candidates = ontology_terms(ontology)
    texts = [term_text(ontology, term) for term in candidates]
    scores = embeddings.similarities([request_text], texts)[0]
    ranked = sorted(range(len(candidates)), key=lambda i: (-scores[i], str(candidates[i])))
    chosen = [candidates[i] for i in ranked[:count]]
    for term in list(chosen):
        for related in _owners(ontology, term):
            if related not in chosen:
                chosen.append(related)
    return chosen


def _owners(ontology: Graph, term: URIRef) -> list[URIRef]:
    """The domain and range of a property, and the parent of a class."""
    related = []
    predicates = (
        RDFS.domain,
        SCHEMA.domainIncludes,
        RDFS.range,
        SCHEMA.rangeIncludes,
        RDFS.subClassOf,
    )
    for predicate in predicates:
        related += [o for o in ontology.objects(term, predicate) if isinstance(o, URIRef)]
    return sorted(related, key=str)


def describe_terms(ontology: Graph, terms: Sequence[URIRef]) -> list[OntologyTerm]:
    """What the model may see of each term: its short name, label and comment."""
    return [
        OntologyTerm(
            short_name(term),
            term_text(ontology, term),
            str(ontology.value(term, RDFS.comment) or ""),
        )
        for term in terms
    ]


def build_context(
    ontology: Graph, request_text: str, embeddings: EmbeddingModel, count: int
) -> list[OntologyTerm]:
    """The nearby terms first, then the constraint vocabulary, each term once."""
    terms = nearby_terms(ontology, request_text, embeddings, count)
    terms += [t for t in constraint_vocabulary(ontology) if t not in terms]
    return describe_terms(ontology, terms)


def next_constraint_name(ontology: Graph) -> str:
    """The first free constraint name, for example ``dg:C13`` when C1 to C12 exist."""
    numbers = {
        int(str(c).rsplit("#C", 1)[1])
        for c in ontology.subjects(RDF.type, DG.QualityConstraint)
        if str(c).rsplit("#C", 1)[-1].isdigit()
    }
    return f"dg:C{max(numbers, default=0) + 1}"
