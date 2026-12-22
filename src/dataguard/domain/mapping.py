"""The mapping: how the columns of CSV files correspond to the ontology.

Classes and properties are written with a short prefix, for example ``schema:Order``.
"""

from collections.abc import Mapping as MappingType
from dataclasses import asdict, dataclass
from typing import Any

VALUE_TYPES = ("string", "dateTime", "decimal", "integer", "boolean")


class MappingError(ValueError):
    """The mapping has a wrong form or does not fit the files or the ontology."""


@dataclass(frozen=True)
class PropertyMapping:
    """A column whose values become values of ``property``.

    ``format`` is only for dates that are not written in ISO form, for example ``%d/%m/%Y``.
    """

    column: str
    property: str
    type: str = "string"
    format: str | None = None


@dataclass(frozen=True)
class RowLink:
    """A link to another entity that is created from the same row."""

    property: str
    entity: str


@dataclass(frozen=True)
class ForeignKey:
    """A link to the entities of another file whose ``key_column`` has the same value.

    With ``inverse`` the link starts at the other entity. For example an order item has the
    order number, but the ontology says ``order schema:orderedItem item``.
    """

    column: str
    property: str
    file: str
    key_column: str
    entity: str
    inverse: bool = False


@dataclass(frozen=True)
class ValueClass:
    """A value that gives the entity one more class, for example the status ``cancelled``."""

    column: str
    value: str
    target_class: str


@dataclass(frozen=True)
class EntityMapping:
    """One kind of entity that is created from each row of a file.

    Without ``key_column`` every row gives a new entity. With it, rows that have the same
    key give the same entity, and an empty key gives no entity.
    """

    name: str
    target_class: str
    key_column: str | None = None
    properties: tuple[PropertyMapping, ...] = ()
    links: tuple[RowLink, ...] = ()
    foreign_keys: tuple[ForeignKey, ...] = ()
    value_classes: tuple[ValueClass, ...] = ()


@dataclass(frozen=True)
class FileMapping:
    """The entities that are created from one file."""

    file: str
    entities: tuple[EntityMapping, ...]


@dataclass(frozen=True)
class DatasetMapping:
    """The mapping of all files of a dataset."""

    files: tuple[FileMapping, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return the mapping as simple values that can be saved as JSON."""
        return asdict(self)


def mapping_from_dict(data: MappingType[str, Any]) -> DatasetMapping:
    """Build a mapping from parsed JSON and check its form."""
    files = []
    for file_data in _list(data, "files"):
        entities = tuple(_read_entity(entity) for entity in _list(file_data, "entities"))
        files.append(_build(FileMapping, {**file_data, "entities": entities}))
    return _build(DatasetMapping, {**data, "files": tuple(files)})


def _read_entity(data: MappingType[str, Any]) -> EntityMapping:
    """Build one entity with its lists of columns and links."""
    parts = {
        "properties": PropertyMapping,
        "links": RowLink,
        "foreign_keys": ForeignKey,
        "value_classes": ValueClass,
    }
    lists = {
        name: tuple(_build(part, item) for item in _list(data, name, required=False))
        for name, part in parts.items()
    }
    return _build(EntityMapping, {**data, **lists})


def _list(data: Any, name: str, required: bool = True) -> list[Any]:
    """Return a list of JSON objects, or explain what is wrong."""
    if not isinstance(data, MappingType):
        raise MappingError(f"Expected a JSON object, but found: {data!r}")
    items = data.get(name, None if required else [])
    if not isinstance(items, list | tuple):
        raise MappingError(f"'{name}' must be a list")
    return list(items)


def _build(part: type[Any], data: Any) -> Any:
    """Create a dataclass from a JSON object. Unknown or missing fields are errors."""
    if not isinstance(data, MappingType):
        raise MappingError(f"Expected a JSON object, but found: {data!r}")
    for name, value in data.items():
        expected = bool if name == "inverse" else (str, tuple, type(None))
        if not isinstance(value, expected):
            raise MappingError(f"'{name}' has a wrong value: {value!r}")
    try:
        return part(**data)
    except TypeError as error:
        raise MappingError(f"{part.__name__}: {error}") from error
