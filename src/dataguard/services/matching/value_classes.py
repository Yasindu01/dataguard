"""Stage 6: suggest value classes, using the ontology only.

A column with few distinct values (such as an order status) may hold a value that names a
subclass of the file's main class: ``cancelled`` is a synonym (``skos:altLabel``) of
``dg:CancelledOrder``, a subclass of ``schema:Order``. Then every row with that value gives
its entity the subclass too, so constraints about cancelled orders can find them.

The suggestion is made by exact comparison of words with the labels and synonyms in the
ontology; no neural score is involved. It is still marked "needs review", because a person
must confirm that the value really means the class.
"""

from collections.abc import Sequence

from rdflib import URIRef

from dataguard.domain.matching import ValueClassSuggestion
from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.matching.ontology_terms import OntologyTerms, words
from dataguard.services.namespaces import short_name

MAX_DISTINCT_VALUES = 10
"""A column with more distinct values is not a status-like column."""


def suggest_value_classes(
    file: str, main_class: URIRef, columns: Sequence[ColumnProfile], terms: OntologyTerms
) -> list[ValueClassSuggestion]:
    """The value classes of one file, in the order of its columns and values."""
    names = _subclass_names(main_class, terms)
    suggestions = []
    for column in columns:
        distinct = sorted(set(column.all_values))
        if column.file != file or len(distinct) > MAX_DISTINCT_VALUES:
            continue
        for value in distinct:
            subclass = names.get(words(value))
            if subclass is not None:
                suggestions.append(
                    ValueClassSuggestion(
                        file=file,
                        column=column.name,
                        value=value,
                        target_class=short_name(subclass),
                        reason=(
                            f"'{value}' is a name of {short_name(subclass)}, a subclass of "
                            f"{short_name(main_class)}; the column has {len(distinct)} "
                            "distinct values"
                        ),
                    )
                )
    return suggestions


def _subclass_names(main_class: URIRef, terms: OntologyTerms) -> dict[str, URIRef]:
    """Every label and synonym of the subclasses, written as lower-case words."""
    names = {}
    for subclass in terms.subclasses(main_class):
        for name in (terms.label(subclass), *terms.alt_labels(subclass)):
            names[words(name)] = subclass
    return names
