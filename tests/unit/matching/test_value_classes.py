from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.matching.ontology_terms import OntologyTerms
from dataguard.services.matching.value_classes import MAX_DISTINCT_VALUES, suggest_value_classes
from dataguard.services.namespaces import SCHEMA


def profile(name, values, file="orders.csv"):
    return ColumnProfile(file, name, tuple(values), tuple(values))


def suggest(ontology_service, columns, main_class=SCHEMA.Order):
    return suggest_value_classes(
        "orders.csv", main_class, columns, OntologyTerms(ontology_service.graph)
    )


def test_a_synonym_of_a_subclass_is_found(ontology_service):
    columns = [profile("state", ["Canceled", "open", "open"])]

    [suggestion] = suggest(ontology_service, columns)

    assert (suggestion.value, suggestion.target_class) == ("Canceled", "dg:CancelledOrder")


def test_the_label_of_a_subclass_is_found(ontology_service):
    [suggestion] = suggest(ontology_service, [profile("kind", ["cancelled order", "order"])])

    assert suggestion.target_class == "dg:CancelledOrder"


def test_a_column_with_many_distinct_values_is_not_a_status(ontology_service):
    values = ["cancelled", *(f"v{i}" for i in range(MAX_DISTINCT_VALUES))]

    assert suggest(ontology_service, [profile("note", values)]) == []


def test_only_subclasses_of_the_main_class_and_columns_of_the_file(ontology_service):
    columns = [profile("stat", ["cancelled"], file="other.csv"), profile("x", ["return item"])]

    assert suggest(ontology_service, columns) == []
    assert suggest(ontology_service, [profile("x", ["cancelled"])], SCHEMA.OrderItem) == []
