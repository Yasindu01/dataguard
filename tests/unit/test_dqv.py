import pytest
from rdflib import XSD, Graph, Literal, URIRef

from dataguard.domain.assessment import (
    AssessmentSummary,
    ConstraintResult,
    Coverage,
    DimensionScore,
)
from dataguard.services.dqv import DQV, InvalidDqvError, build_dqv, check_dqv, measurement_count


def summary(rate_c1=0.5) -> AssessmentSummary:
    constraints = (
        ConstraintResult("C1", "C1", "Completeness", "Violation", 4, 2, 2, rate_c1, ()),
        ConstraintResult("C7", "C7", "Consistency", "Violation", 0, 0, 0, None, ("dg:x",)),
    )
    dimensions = (
        DimensionScore("Completeness", rate_c1, ("C1",), 2),
        DimensionScore("Consistency", None, ("C7",), 0),
    )
    return AssessmentSummary(
        "d1", 1, "0.4.0", rate_c1, dimensions, constraints, Coverage((), (), ""), (), (), ()
    )


def test_one_measurement_per_assessed_constraint_and_dimension(ontology_service):
    graph = build_dqv(summary(), "r1")

    assert measurement_count(graph) == 2  # C7 and Consistency could not be assessed
    check_dqv(graph, ontology_service.graph)
    measurement = URIRef("http://dataguard.local/runs/r1/measurements/C1")
    assert graph.value(measurement, DQV.value) == Literal("0.5", datatype=XSD.decimal)


def test_output_parses_again_as_turtle(ontology_service):
    text = build_dqv(summary(), "r1").serialize(format="turtle")

    assert measurement_count(Graph().parse(data=text, format="turtle")) == 2


def test_a_value_above_one_breaks_the_shapes(ontology_service):
    graph = build_dqv(summary(rate_c1=1.5), "r1")

    with pytest.raises(InvalidDqvError, match="not valid"):
        check_dqv(graph, ontology_service.graph)


def test_a_measurement_of_something_that_is_not_a_metric_breaks_the_shapes(ontology_service):
    graph = build_dqv(summary(), "r1")
    measurement = URIRef("http://dataguard.local/runs/r1/measurements/C1")
    graph.set((measurement, DQV.isMeasurementOf, URIRef("http://example.org/not-a-metric")))

    with pytest.raises(InvalidDqvError):
        check_dqv(graph, ontology_service.graph)
