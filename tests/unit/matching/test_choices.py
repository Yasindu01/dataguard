"""The Analyst's choices go through the same symbolic checks as a proposal."""

import pytest

from dataguard.domain.matching import ColumnChoice
from dataguard.services.matching.choices import ChoiceRefusedError
from tests.conftest import load_mapping, load_tables
from tests.unit.matching.test_matching_service import column, service

ORDERS = "orders_dirty.csv"


@pytest.fixture(scope="module")
def tables():
    return load_tables(load_mapping("mapping_synthetic.json"))


@pytest.fixture(scope="module")
def matching(ontology_service):
    return service(ontology_service)


@pytest.fixture(scope="module")
def proposal(matching, tables):
    return matching.propose(tables)


def choice_of(candidate, file, name):
    return ColumnChoice(file, name, candidate.property, candidate.target_class, candidate.via)


def test_without_choices_nothing_changes(proposal):
    assert proposal.choices == ()


def test_a_valid_alternative_is_used_and_needs_no_review(matching, tables, proposal):
    candidate, source = next(
        (other, c)
        for c in proposal.columns
        if c.chosen is not None
        for other in c.alternatives
        if other.passed()
    )
    choice = choice_of(candidate, source.file, source.column)

    changed = matching.propose(tables, [choice])

    found = column(changed, source.file, source.column)
    assert (found.chosen.property, found.chosen.target_class) == (
        candidate.property,
        candidate.target_class,
    )
    assert found.chosen.score == candidate.score  # the real score, not the internal one
    assert not found.needs_review
    assert changed.choices == (choice,)


def test_a_column_can_be_left_unmapped(matching, tables, proposal):
    with_value_class = proposal.value_classes[0]

    changed = matching.propose(
        tables, [ColumnChoice(with_value_class.file, with_value_class.column)]
    )

    found = column(changed, with_value_class.file, with_value_class.column)
    assert found.chosen is None and found.link is None and not found.needs_review
    assert changed.value_classes == ()
    assert with_value_class.column not in str(changed.mapping)


def test_a_choice_with_the_wrong_kind_of_values_is_refused(matching, tables, proposal):
    date = next(
        c.chosen for c in proposal.columns if c.chosen and c.chosen.property == "schema:orderDate"
    )
    other = next(
        c for c in proposal.columns if c.file == ORDERS and c.chosen and "Date" not in str(c.chosen)
    )

    with pytest.raises(ChoiceRefusedError, match="is not possible for column"):
        matching.propose(tables, [choice_of(date, ORDERS, other.column)])


def test_the_same_single_valued_property_for_two_columns_is_refused(matching, tables, proposal):
    dates = [
        c.column
        for c in proposal.columns
        if c.file == ORDERS and c.chosen and "ate" in c.chosen.property
    ]
    date = next(
        c.chosen for c in proposal.columns if c.chosen and c.chosen.property == "schema:orderDate"
    )

    with pytest.raises(ChoiceRefusedError, match="another column already has this property"):
        matching.propose(tables, [choice_of(date, ORDERS, name) for name in dates[:2]])


@pytest.mark.parametrize(
    ("choices", "message"),
    [
        ([ColumnChoice(ORDERS, "nothing")], "There is no column 'nothing'"),
        ([ColumnChoice(ORDERS, "ord_id")] * 2, "has two choices"),
    ],
)
def test_wrong_choices_are_refused(matching, tables, choices, message):
    with pytest.raises(ChoiceRefusedError, match=message):
        matching.propose(tables, choices)


def test_an_unknown_property_is_refused(matching, tables, proposal):
    name = proposal.columns[0].column

    with pytest.raises(ChoiceRefusedError, match="the ontology has no such property"):
        matching.propose(tables, [ColumnChoice(ORDERS, name, "dg:nothing", "schema:Order")])
