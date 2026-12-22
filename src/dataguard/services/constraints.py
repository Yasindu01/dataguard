"""Reads the quality constraints that are stored in the ontology."""

from dataclasses import dataclass

from rdflib import RDF, RDFS, Graph, Literal, URIRef

from dataguard.services.namespaces import DG, local_name


class ConstraintError(ValueError):
    """A constraint in the ontology is incomplete or cannot be compiled."""


@dataclass(frozen=True)
class QualityConstraint:
    """One ``dg:QualityConstraint`` individual."""

    iri: URIRef
    rule: str
    on_class: URIRef
    types: tuple[URIRef, ...]
    severity: URIRef
    dimension: URIRef
    on_property: URIRef | None
    compared_with: URIRef | None
    except_class: URIRef | None
    value: Literal | None
    per_value: bool

    @property
    def id(self) -> str:
        """The short name, for example ``C5``."""
        return local_name(self.iri)


def read_constraints(ontology: Graph) -> list[QualityConstraint]:
    """Read every constraint, sorted by IRI so that the order is always the same."""
    iris = sorted(str(iri) for iri in ontology.subjects(RDF.type, DG.QualityConstraint))
    return [_read_constraint(ontology, URIRef(iri)) for iri in iris]


def _read_constraint(ontology: Graph, iri: URIRef) -> QualityConstraint:
    """Read the properties of one constraint."""
    types = sorted(URIRef(str(node)) for node in ontology.objects(iri, DG.constraintType))
    if not types:
        raise ConstraintError(f"{local_name(iri)} has no dg:constraintType")
    value = ontology.value(iri, DG.value)
    return QualityConstraint(
        iri=iri,
        rule=str(ontology.value(iri, RDFS.comment)),
        on_class=_required_iri(ontology, iri, DG.onClass),
        types=tuple(types),
        severity=_required_iri(ontology, iri, DG.severity),
        dimension=_required_iri(ontology, iri, DG.measuresDimension),
        on_property=_optional_iri(ontology, iri, DG.onProperty),
        compared_with=_optional_iri(ontology, iri, DG.comparedWith),
        except_class=_optional_iri(ontology, iri, DG.exceptClass),
        value=value if isinstance(value, Literal) else None,
        per_value=ontology.value(iri, DG.perValue) == Literal(True),
    )


def _optional_iri(ontology: Graph, subject: URIRef, predicate: URIRef) -> URIRef | None:
    value = ontology.value(subject, predicate)
    return value if isinstance(value, URIRef) else None


def _required_iri(ontology: Graph, subject: URIRef, predicate: URIRef) -> URIRef:
    value = _optional_iri(ontology, subject, predicate)
    if value is None:
        raise ConstraintError(f"{local_name(subject)} has no dg:{local_name(predicate)}")
    return value
