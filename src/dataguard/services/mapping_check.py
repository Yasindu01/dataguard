"""Symbolic check of a mapping: it must fit the files and the ontology."""

from collections.abc import Mapping

from rdflib import OWL, RDF, Graph, URIRef

from dataguard.domain.mapping import (
    VALUE_TYPES,
    DatasetMapping,
    EntityMapping,
    FileMapping,
    MappingError,
)
from dataguard.services.namespaces import PREFIXES

Columns = Mapping[str, list[str]]


def expand(short_name: str) -> URIRef:
    """Turn a short name such as ``schema:Order`` into an IRI."""
    prefix, separator, name = short_name.partition(":")
    if not separator or prefix not in PREFIXES:
        raise MappingError(f"Unknown prefix in '{short_name}'")
    return PREFIXES[prefix][name]


def check_mapping(mapping: DatasetMapping, columns: Columns, ontology: Graph) -> None:
    """Raise a ``MappingError`` that lists every problem of the mapping.

    ``columns`` gives the column names of each file in the dataset.
    """
    problems = []
    entities = {file.file: {entity.name for entity in file.entities} for file in mapping.files}
    if len(entities) != len(mapping.files):
        problems.append("a file is mapped twice")
    for file in mapping.files:
        if file.file not in columns:
            problems.append(f"file '{file.file}' is not in the dataset")
            continue
        if len(entities[file.file]) != len(file.entities):
            problems.append(f"{file.file}: two entities have the same name")
        for entity in file.entities:
            found = [
                *_check_columns(file, entity, columns),
                *_check_references(file, entity, entities),
                *_check_terms(entity, ontology),
            ]
            problems += [f"{file.file}, {entity.name}: {problem}" for problem in found]
    if problems:
        raise MappingError("; ".join(problems))


def _check_columns(file: FileMapping, entity: EntityMapping, columns: Columns) -> list[str]:
    """Every column must exist, and every value type must be known."""
    used = {(file.file, entity.key_column)} if entity.key_column else set()
    used |= {(file.file, part.column) for part in entity.properties}
    used |= {(file.file, part.column) for part in entity.foreign_keys}
    used |= {(file.file, part.column) for part in entity.value_classes}
    used |= {(key.file, key.key_column) for key in entity.foreign_keys}
    problems = [
        f"column '{column}' is not in '{file_name}'"
        for file_name, column in sorted(used)
        if column not in columns.get(file_name, [])
    ]
    problems += [
        f"unknown type '{part.type}'" for part in entity.properties if part.type not in VALUE_TYPES
    ]
    return problems


def _check_references(
    file: FileMapping, entity: EntityMapping, entities: Mapping[str, set[str]]
) -> list[str]:
    """Links must point to entities that the mapping creates."""
    targets = [(file.file, link.entity) for link in entity.links]
    targets += [(key.file, key.entity) for key in entity.foreign_keys]
    return [
        f"entity '{name}' is not created from '{file_name}'"
        for file_name, name in targets
        if name not in entities.get(file_name, set())
    ]


def _check_terms(entity: EntityMapping, ontology: Graph) -> list[str]:
    """Classes and properties must be declared in the ontology with the right kind."""
    classes = [entity.target_class, *(part.target_class for part in entity.value_classes)]
    links = [*(part.property for part in entity.links)]
    links += [part.property for part in entity.foreign_keys]
    expected = [(name, OWL.Class) for name in classes]
    expected += [(name, OWL.ObjectProperty) for name in links]
    expected += [(part.property, OWL.DatatypeProperty) for part in entity.properties]

    problems = []
    for name, kind in expected:
        try:
            if (expand(name), RDF.type, kind) not in ontology:
                problems.append(f"'{name}' is not a {kind.fragment} of the ontology")
        except MappingError as error:
            problems.append(str(error))
    return problems
