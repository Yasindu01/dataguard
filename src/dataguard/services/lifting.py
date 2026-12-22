"""Lifts the rows of CSV files into an RDF graph.

Lifting only translates. It never corrects, guesses or drops a value:

- an empty cell gives no triple, so a MinCount constraint can find it;
- a value with a wrong form is kept as it was written (see ``value_conversion``);
- a foreign key that matches no row is returned as an unresolved link.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote

import pandas as pd
from rdflib import RDF, Graph, Literal, URIRef

from dataguard.domain.mapping import DatasetMapping, EntityMapping, FileMapping, ForeignKey
from dataguard.domain.validation import UnresolvedLink
from dataguard.services.mapping_check import expand
from dataguard.services.namespaces import DG, local_name
from dataguard.services.value_conversion import to_literal

DATA_IRI = "http://dataguard.local/data"

Row = dict[str, str]
Tables = Mapping[str, pd.DataFrame]


@dataclass(frozen=True)
class LiftingResult:
    """The knowledge graph, and the links that could not be made."""

    graph: Graph
    unresolved_links: list[UnresolvedLink]


def lift(tables: Tables, mapping: DatasetMapping) -> LiftingResult:
    """Turn all mapped files into one graph. ``tables`` has one table per file name."""
    graph = Graph()
    rows = {file.file: _numbered_rows(tables[file.file]) for file in mapping.files}
    for file in mapping.files:
        for row_number, row in rows[file.file]:
            _lift_row(graph, file, row_number, row)

    unresolved = []
    for file in mapping.files:
        for entity in file.entities:
            for key in entity.foreign_keys:
                target = _find_entity(mapping, key)
                unresolved += _link_rows(graph, file.file, entity, key, target, rows)
    return LiftingResult(graph, unresolved)


def entity_iri(file: str, entity: EntityMapping, row_number: int, row: Row) -> URIRef | None:
    """Build the IRI of an entity.

    An entity with a key, such as a customer, is one real thing: the same key always gives
    the same IRI. An entity without a key, such as an order, gets its IRI from the file and
    the row. Two orders with the same number must stay two nodes, or the duplicate would
    disappear before it can be found.
    """
    class_name = quote(local_name(expand(entity.target_class)), safe="")
    if entity.key_column is None:
        return URIRef(f"{DATA_IRI}/{class_name}/{quote(file, safe='')}/{row_number}")
    key = row[entity.key_column]
    return URIRef(f"{DATA_IRI}/{class_name}/{quote(key, safe='')}") if key else None


def _numbered_rows(table: pd.DataFrame) -> list[tuple[int, Row]]:
    """Number the rows from 1 and leave out blank lines, which contain no data."""
    records = table.to_dict(orient="records")
    return [
        (number, {str(column): value for column, value in record.items()})
        for number, record in enumerate(records, start=1)
        if any(record.values())
    ]


def _lift_row(graph: Graph, file: FileMapping, row_number: int, row: Row) -> None:
    """Create all entities of one row, then the links between them."""
    iris = {entity.name: entity_iri(file.file, entity, row_number, row) for entity in file.entities}
    for entity in file.entities:
        iri = iris[entity.name]
        if iri is None:
            continue
        graph.add((iri, RDF.type, expand(entity.target_class)))
        _add_source(graph, iri, file.file, row_number)
        for part in entity.properties:
            if row[part.column]:
                graph.add((iri, expand(part.property), to_literal(row[part.column], part)))
        for value_class in entity.value_classes:
            if row[value_class.column] == value_class.value:
                graph.add((iri, RDF.type, expand(value_class.target_class)))
        for link in entity.links:
            target = iris[link.entity]
            if target is not None:
                graph.add((iri, expand(link.property), target))


def _add_source(graph: Graph, iri: URIRef, file: str, row_number: int) -> None:
    """Record where the entity comes from. A shared entity keeps its first place."""
    if (iri, DG.sourceRow, None) not in graph:
        graph.add((iri, DG.sourceFile, Literal(file)))
        graph.add((iri, DG.sourceRow, Literal(row_number)))


def _find_entity(mapping: DatasetMapping, key: ForeignKey) -> EntityMapping:
    """Return the entity that a foreign key points to."""
    return next(
        entity
        for file in mapping.files
        if file.file == key.file
        for entity in file.entities
        if entity.name == key.entity
    )


def _link_rows(
    graph: Graph,
    file: str,
    entity: EntityMapping,
    key: ForeignKey,
    target: EntityMapping,
    rows: Mapping[str, list[tuple[int, Row]]],
) -> list[UnresolvedLink]:
    """Join two files on a key and link their entities.

    If several rows have the same key, the entity is linked to all of them, because
    choosing one would be a guess.
    """
    targets = defaultdict(list)
    for row_number, row in rows[key.file]:
        iri = entity_iri(key.file, target, row_number, row)
        if iri is not None:
            targets[row[key.key_column]].append(iri)

    unresolved = []
    for row_number, row in rows[file]:
        value = row[key.column]
        iri = entity_iri(file, entity, row_number, row)
        if not value or iri is None:
            continue
        if value not in targets:
            unresolved.append(UnresolvedLink(file, row_number, key.column, value))
        for other in targets.get(value, []):
            subject, object_ = (other, iri) if key.inverse else (iri, other)
            graph.add((subject, expand(key.property), object_))
    return unresolved
