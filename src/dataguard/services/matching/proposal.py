"""Stage 5: write the chosen matches as a mapping, with reasons.

Entities follow the ontology:

- the main entity of the file has the main class and the columns matched directly to it;
- each relation used by a match gives a linked entity, created from the same row;
- a linked entity whose class has a key (``owl:hasKey``) uses the key column, so that the
  same customer in several rows is one customer;
- a link to another file becomes a foreign key;
- the main entity gets a key only in a file with one row per order line: there the rows with
  the same order number are one order (``dg:groupedBy``).
"""

from collections import defaultdict
from collections.abc import Mapping

from rdflib import URIRef

from dataguard.domain.mapping import (
    EntityMapping,
    FileMapping,
    ForeignKey,
    PropertyMapping,
    RowLink,
)
from dataguard.services.matching.candidates import Concept
from dataguard.services.matching.filters import LinkCandidate
from dataguard.services.matching.ontology_terms import OntologyTerms, words
from dataguard.services.namespaces import local_name, short_name


def entity_name(iri: URIRef) -> str:
    """A readable entity name: ``schema:OrderItem`` becomes ``order_item``."""
    return words(local_name(iri)).replace(" ", "_")


def build_file_mapping(
    file: str,
    main_class: URIRef,
    concepts: Mapping[str, Concept],
    value_types: Mapping[str, str],
    links: Mapping[str, LinkCandidate],
    main_classes: Mapping[str, URIRef],
    terms: OntologyTerms,
    unique_columns: frozenset[str] = frozenset(),
) -> FileMapping:
    """Build the entities of one file.

    ``concepts`` and ``links`` give the choice of each mapped column, and ``value_types``
    the type found by the range check. ``unique_columns`` have (almost) no repeated value.
    """
    direct = []
    linked: dict[tuple[URIRef, URIRef], list[tuple[str, Concept]]] = defaultdict(list)
    for column, concept in concepts.items():
        prop = PropertyMapping(column, short_name(concept.data_property.iri), value_types[column])
        if concept.via is None:
            direct.append(prop)
        else:
            linked[(concept.via.iri, concept.target_class)].append((column, concept))

    relation_uses: dict[URIRef, int] = defaultdict(int)
    for relation, _ in linked:
        relation_uses[relation] += 1

    entities, row_links = [], []
    for (relation, target), matches in sorted(linked.items()):
        name = entity_name(relation)
        if relation_uses[relation] > 1:
            name = f"{name}_{entity_name(target)}"
        key_properties = terms.keys.get(target, frozenset())
        key_column = next(
            (c for c, concept in matches if concept.data_property.iri in key_properties), None
        )
        properties = tuple(
            PropertyMapping(c, short_name(concept.data_property.iri), value_types[c])
            for c, concept in matches
        )
        entities.append(EntityMapping(name, short_name(target), key_column, properties))
        row_links.append(RowLink(short_name(relation), name))

    foreign_keys = tuple(
        ForeignKey(
            column=link.column,
            property=short_name(link.relation.iri),
            file=link.target_file,
            key_column=link.key_column,
            entity=entity_name(main_classes[link.target_file]),
            inverse=link.inverse,
        )
        for link in links.values()
    )
    main = EntityMapping(
        entity_name(main_class),
        short_name(main_class),
        key_column=grouping_key(concepts, unique_columns, terms),
        properties=tuple(direct),
        links=tuple(row_links),
        foreign_keys=foreign_keys,
    )
    return FileMapping(file, (main, *entities))


def grouping_key(
    concepts: Mapping[str, Concept], unique_columns: frozenset[str], terms: OntologyTerms
) -> str | None:
    """The column that groups the rows of a file holding both orders and their lines.

    The row must also describe a line (a class with ``dg:groupedBy``), and the number must be
    repeated. In a file with one row per order there is no line, so no key is given and a
    repeated number stays visible as a duplicate (constraint C8).
    """
    numbers = {
        terms.grouped_by.get(concept.target_class)
        for concept in concepts.values()
        if concept.via is not None
    }
    for column, concept in concepts.items():
        is_number = concept.via is None and concept.data_property.iri in numbers
        if is_number and column not in unique_columns:
            return column
    return None
