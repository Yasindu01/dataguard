"""Stage 3 (symbolic): the checks that decide which candidates are possible.

They use only the ontology and the values in the files, never a neural score:

- range: the values must convert to the range of the property;
- structure: the concept must belong to the main class of the file, or to a class that the
  ontology links to it;
- single-valued: checked by the assignment (a functional property gets one column only);
- keys and links: a column of (almost) unique values is a key; a column whose values are
  found in a key of another file is a link, if the ontology relates the two classes;
- direction: the side of a link whose values repeat points to the side where they are unique.
  When both sides are unique (one-to-one), the data cannot tell the direction: the ontology
  chooses it, and a person must check it.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from rdflib import XSD, URIRef

from dataguard.domain.mapping import PropertyMapping
from dataguard.domain.matching import Check
from dataguard.services.matching.candidates import Concept
from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.matching.ontology_terms import DataProperty, OntologyTerms, Relation
from dataguard.services.value_conversion import to_literal

VALUE_TYPES = {
    XSD.dateTime: "dateTime",
    XSD.decimal: "decimal",
    XSD.integer: "integer",
    XSD.boolean: "boolean",
}
INTEGER = re.compile(r"[+-]?\d+")


@dataclass(frozen=True)
class RangeResult:
    """Whether the values fit the range, and the value type to use in the mapping."""

    check: Check
    value_type: str


@dataclass(frozen=True)
class LinkCandidate:
    """A column of ``file`` whose values are found in ``key_column`` of ``target_file``."""

    file: str
    column: str
    target_file: str
    key_column: str
    relation: Relation
    inverse: bool
    share: float
    review_reason: str | None = None


def check_range(column: ColumnProfile, prop: DataProperty, threshold: float) -> RangeResult:
    """Convert the values with the converter of the lifting and count the ones that fit.

    A few bad values are allowed, because the data is expected to contain errors. A property
    with a decimal range gets the type ``integer`` when every value that fits is a whole number.

    A text property accepts any value, except a column of dates or of true/false values: in
    XSD these are other datatypes, so such a column does not hold names or identifiers.
    """
    value_type = VALUE_TYPES.get(prop.range, "string") if prop.range else "string"
    if not column.values:
        return RangeResult(Check("range", True, "the column is empty"), value_type)
    if value_type == "string":
        return _check_text(column, threshold)

    fitting = [value for value in column.values if _fits(value, value_type)]
    share = len(fitting) / len(column.values)
    if value_type == "decimal" and fitting and all(INTEGER.fullmatch(v) for v in fitting):
        value_type = "integer"
    passed = share >= threshold
    detail = f"{share:.0%} of the values are valid {value_type} values"
    return RangeResult(Check("range", passed, detail), value_type)


def _check_text(column: ColumnProfile, threshold: float) -> RangeResult:
    """A text property is refused for a column that mostly holds dates or true/false values."""
    for other_type in ("dateTime", "boolean"):
        share = sum(1 for v in column.values if _fits(v, other_type)) / len(column.values)
        if share >= threshold:
            detail = f"{share:.0%} of the values are {other_type} values, but the range is text"
            return RangeResult(Check("range", False, detail), "string")
    return RangeResult(Check("range", True, "text values fit a text property"), "string")


def _fits(value: str, value_type: str) -> bool:
    literal = to_literal(value, PropertyMapping("", "", value_type))
    return literal.datatype == XSD[value_type] and not literal.ill_typed


def check_structure(concept: Concept, main_class: URIRef, terms: OntologyTerms) -> Check:
    """The concept must belong to the main class, or to a class linked to it."""
    passed = concept.main_class == main_class
    if concept.via is None:
        detail = f"{terms.label(concept.target_class)} is the main class of the file"
    else:
        detail = (
            f"{terms.label(concept.target_class)} is linked from "
            f"{terms.label(concept.via.source)} by {concept.via.label}"
        )
    if not passed:
        detail = f"the main class is {terms.label(main_class)}, but {detail}"
    return Check("structure", passed, detail)


def find_keys(columns: Sequence[ColumnProfile], threshold: float) -> list[ColumnProfile]:
    """Columns with at least two values that are (almost) all different."""
    return [c for c in columns if len(c.all_values) > 1 and c.distinct_share >= threshold]


@dataclass(frozen=True)
class ValueLink:
    """The values of ``column`` are found in the key column ``key`` of another file."""

    column: ColumnProfile
    key: ColumnProfile
    share: float
    one_to_one: bool = False


def find_value_links(
    columns: Sequence[ColumnProfile], keys: Sequence[ColumnProfile], threshold: float
) -> list[ValueLink]:
    """Columns whose values are (almost) all found in a key column of another file.

    Such a column points to the entities of the other file, so its own file is about
    something else: the two files cannot have the same main class.
    """
    links = []
    for column in columns:
        for key in keys:
            if key.file == column.file or not column.all_values:
                continue
            key_values = set(key.all_values)
            found = sum(1 for value in column.all_values if value in key_values)
            share = found / len(column.all_values)
            if share >= threshold:
                links.append(ValueLink(column, key, share))
    return links


def orient_links(links: Sequence[ValueLink], unique_threshold: float) -> list[ValueLink]:
    """Keep the direction that the cardinality shows, and mark the one-to-one links.

    When the values of two columns are found in each other, both columns are keys, and both
    links were found. The column whose values repeat more is the "many" side: only its link is
    kept. When both columns are (almost) unique, the data cannot tell which file points to
    which, so both links are kept and marked ``one_to_one``. Finally, no link may point to a
    column that itself points to another file.
    """
    pairs = {(_place(link.column), _place(link.key)) for link in links}
    oriented = []
    for link in links:
        if (_place(link.key), _place(link.column)) not in pairs:
            oriented.append(link)  # the column is not a key: its values repeat
            continue
        mine, theirs = link.column.distinct_share, link.key.distinct_share
        if min(mine, theirs) >= unique_threshold or mine == theirs:
            oriented.append(replace(link, one_to_one=True))
        elif mine < theirs:
            oriented.append(link)  # this column repeats more: it points to the other one
    # A column that points to another file holds the keys of that file, not of its own:
    # other files point to the original, not to this copy.
    foreign = {_place(link.column) for link in oriented if not link.one_to_one}
    return [link for link in oriented if _place(link.key) not in foreign]


def _place(column: ColumnProfile) -> tuple[str, str]:
    return column.file, column.name


def find_links(
    value_links: Sequence[ValueLink], main_classes: Mapping[str, URIRef], terms: OntologyTerms
) -> list[LinkCandidate]:
    """Keep the value links whose two main classes are related in the ontology.

    If the ontology relates the other class to this one (``Order orderedItem OrderItem``),
    the link is written in that direction, so it is ``inverse``. A one-to-one link is kept
    only from the file whose class is the domain of the relation: the ontology chooses the
    direction that the data could not. It still needs a review, because the main classes of
    both files were chosen from the column names, not from the data.
    """
    links = []
    for link in value_links:
        source = main_classes.get(link.column.file)
        target = main_classes.get(link.key.file)
        if source is None or target is None:
            continue
        relation, inverse = _relation(terms, source, target)
        if relation is None or (link.one_to_one and inverse):
            continue
        reason = None
        if link.one_to_one:
            reason = one_to_one_reason(link, f"{terms.label(source)} {relation.label}")
        links.append(
            LinkCandidate(
                link.column.file,
                link.column.name,
                link.key.file,
                link.key.name,
                relation,
                inverse,
                link.share,
                reason,
            )
        )
    return links


def one_to_one_reason(link: ValueLink, chosen: str | None = None) -> str:
    """The reason, readable by an Analyst, why a one-to-one link must be checked."""
    reason = (
        f"{link.column.file} and {link.key.file} are one-to-one: each value of "
        f"'{link.column.name}' and '{link.key.name}' appears once in each file, so DataGuard "
        "cannot tell from the data which file points to which"
    )
    if chosen is not None:
        reason += f". The ontology chose '{chosen}', which depends on the main classes of both"
        reason += " files"
    return reason + "."


def _relation(terms: OntologyTerms, source: URIRef, target: URIRef) -> tuple[Relation | None, bool]:
    """A relation from ``source`` to ``target``, or else one in the other direction."""
    forward = terms.relations_between(source, target)
    if forward:
        return forward[0], False
    backward = terms.relations_between(target, source)
    if backward:
        return backward[0], True
    return None, False
