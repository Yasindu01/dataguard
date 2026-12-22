"""What the column matching needs to know about the ontology.

Everything here is read from the ontology graph; nothing about e-commerce is written in code:

- entity classes: the main classes of the domain, which are the members of
  ``owl:AllDisjointClasses`` (an individual belongs to at most one of them);
- the datatype properties that can hold a value of each class, with their range;
- the relations (object properties) between entity classes;
- the functional properties (one value per entity) and the keys (``owl:hasKey``);
- the number that rows about order lines repeat (``dg:groupedBy``).
"""

import re
from dataclasses import dataclass

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.collection import Collection
from rdflib.namespace import SKOS

from dataguard.services.namespaces import DG, SCHEMA

# Written by the lifting itself, never read from a column.
LIFTING_PROPERTIES = frozenset({DG.sourceFile, DG.sourceRow})


@dataclass(frozen=True)
class DataProperty:
    """A datatype property. Empty ``domains`` means that every class may use it."""

    iri: URIRef
    label: str
    alt_labels: tuple[str, ...]
    comment: str
    domains: frozenset[URIRef]
    range: URIRef | None
    functional: bool


@dataclass(frozen=True)
class Relation:
    """An object property that links an individual of ``source`` to one of ``target``."""

    iri: URIRef
    label: str
    alt_labels: tuple[str, ...]
    source: URIRef
    target: URIRef


class OntologyTerms:
    """Reads the matching facts from the ontology once."""

    def __init__(self, ontology: Graph) -> None:
        """Collect classes, properties, relations and keys."""
        self._graph = ontology
        self.entity_classes = _entity_classes(ontology)
        self.properties = [
            self._data_property(iri)
            for iri in sorted(ontology.subjects(RDF.type, OWL.DatatypeProperty), key=str)
            if isinstance(iri, URIRef) and iri not in LIFTING_PROPERTIES
        ]
        self.relations = self._relations()
        self.keys = self._keys()
        self.grouped_by = {
            line: number
            for line, number in ontology.subject_objects(DG.groupedBy)
            if isinstance(line, URIRef) and isinstance(number, URIRef)
        }

    def label(self, iri: URIRef) -> str:
        """The label of a term, as words: ``orderDate`` becomes ``order date``."""
        label = self._graph.value(iri, RDFS.label)
        return words(str(label) if label is not None else str(iri))

    def alt_labels(self, iri: URIRef) -> tuple[str, ...]:
        """The ``skos:altLabel`` values, sorted so that the order is always the same."""
        return tuple(sorted(str(label) for label in self._graph.objects(iri, SKOS.altLabel)))

    def comment(self, iri: URIRef) -> str:
        """The ``rdfs:comment`` of a term, or an empty text."""
        return str(self._graph.value(iri, RDFS.comment) or "")

    def subclasses(self, class_iri: URIRef) -> list[URIRef]:
        """The named classes declared directly as subclasses of ``class_iri``."""
        found = self._graph.subjects(RDFS.subClassOf, class_iri)
        return sorted((c for c in found if isinstance(c, URIRef)), key=str)

    def properties_of(self, class_iri: URIRef) -> list[DataProperty]:
        """The datatype properties that an individual of this class may have.

        A property without a domain, such as ``schema:identifier``, may be used by every class.
        """
        return [prop for prop in self.properties if not prop.domains or class_iri in prop.domains]

    def relations_from(self, class_iri: URIRef) -> list[Relation]:
        """The relations that start at this class."""
        return [relation for relation in self.relations if relation.source == class_iri]

    def relations_between(self, source: URIRef, target: URIRef) -> list[Relation]:
        """The relations from ``source`` to ``target``."""
        return [r for r in self.relations if r.source == source and r.target == target]

    def _data_property(self, iri: URIRef) -> DataProperty:
        ranges = sorted(self._values(iri, RDFS.range) | self._values(iri, SCHEMA.rangeIncludes))
        return DataProperty(
            iri=iri,
            label=self.label(iri),
            alt_labels=self.alt_labels(iri),
            comment=self.comment(iri),
            domains=frozenset(
                self._values(iri, RDFS.domain) | self._values(iri, SCHEMA.domainIncludes)
            ),
            range=ranges[0] if ranges else None,
            functional=(iri, RDF.type, OWL.FunctionalProperty) in self._graph,
        )

    def _relations(self) -> list[Relation]:
        """One relation for each pair of a domain class and a range class."""
        relations = []
        for iri in sorted(self._graph.subjects(RDF.type, OWL.ObjectProperty), key=str):
            if not isinstance(iri, URIRef):
                continue
            domains = self._values(iri, RDFS.domain) | self._values(iri, SCHEMA.domainIncludes)
            ranges = self._values(iri, RDFS.range) | self._values(iri, SCHEMA.rangeIncludes)
            for source in sorted(domains & self.entity_classes):
                for target in sorted(ranges & self.entity_classes):
                    if source != target:
                        relations.append(
                            Relation(iri, self.label(iri), self.alt_labels(iri), source, target)
                        )
        return relations

    def _keys(self) -> dict[URIRef, frozenset[URIRef]]:
        """The key properties of each class, from ``owl:hasKey``."""
        keys = {}
        for class_iri, key_list in self._graph.subject_objects(OWL.hasKey):
            if isinstance(class_iri, URIRef):
                items = Collection(self._graph, key_list)
                keys[class_iri] = frozenset(i for i in items if isinstance(i, URIRef))
        return keys

    def _values(self, subject: URIRef, predicate: URIRef) -> set[URIRef]:
        return {v for v in self._graph.objects(subject, predicate) if isinstance(v, URIRef)}


def _entity_classes(ontology: Graph) -> frozenset[URIRef]:
    """The members of every ``owl:AllDisjointClasses`` list."""
    classes: set[URIRef] = set()
    for group in ontology.subjects(RDF.type, OWL.AllDisjointClasses):
        members = ontology.value(group, OWL.members)
        if members is not None:
            classes |= {c for c in Collection(ontology, members) if isinstance(c, URIRef)}
    return frozenset(classes)


def words(name: str) -> str:
    """Split a name into lower-case words: ``orderDate``, ``order_date``, ``dlv-dt``."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return " ".join(re.split(r"[\s_\-./]+", spaced.lower())).strip()
