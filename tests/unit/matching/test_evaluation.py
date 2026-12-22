from dataguard.domain.mapping import mapping_from_dict
from dataguard.domain.matching import ColumnProposal, MappingProposal
from dataguard.services.matching.evaluation import compare_columns, matching_accuracy


def mapping(property_name: str) -> dict:
    return {
        "files": [
            {
                "file": "a.csv",
                "entities": [
                    {
                        "name": "order",
                        "target_class": "schema:Order",
                        "properties": [{"column": "x", "property": property_name}],
                    }
                ],
            }
        ]
    }


def test_same_class_and_property_is_correct():
    reference = mapping_from_dict(mapping("schema:orderDate"))

    accuracy = matching_accuracy(reference, reference)

    assert (accuracy.correct, accuracy.total, accuracy.share) == (1, 1, 1.0)


def test_another_property_is_wrong_and_explained():
    accuracy = matching_accuracy(
        mapping_from_dict(mapping("schema:orderNumber")),
        mapping_from_dict(mapping("schema:orderDate")),
    )

    assert accuracy.share == 0.0
    assert "a.csv/x" in accuracy.wrong[0]


def test_a_column_without_a_concept_must_stay_unmapped():
    reference = mapping_from_dict(mapping("schema:orderDate"))
    columns = tuple(ColumnProposal("a.csv", name, None, None, 0.0, True, ()) for name in "xyz")
    also_y = mapping("schema:orderDate")
    also_y["files"][0]["entities"][0]["properties"].append(
        {"column": "y", "property": "schema:orderNumber"}
    )

    results = compare_columns(
        MappingProposal(mapping_from_dict(also_y), (), columns, {}), reference
    )

    assert [(r.column, r.correct) for r in results] == [("x", True), ("y", False), ("z", True)]
