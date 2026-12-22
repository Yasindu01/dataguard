"""Writes the scores of an assessment in the W3C Data Quality Vocabulary (DQV).

There is one ``dqv:QualityMeasurement`` for each assessed constraint (its metric is the
constraint itself, because ``dg:QualityConstraint`` is a subclass of ``dqv:Metric``) and one
for each dimension score. A dimension score is a metric of its own: the weighted mean of the
pass rates of the constraints of that dimension.
"""

from decimal import Decimal

import pyshacl
from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef

from dataguard.domain.assessment import AssessmentSummary
from dataguard.services.namespaces import DG

DQV = Namespace("http://www.w3.org/ns/dqv#")
DATA = "http://dataguard.local"

# The rules that every DQV output must follow. It is checked before a run is saved.
DQV_SHAPES = """
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix dqv: <http://www.w3.org/ns/dqv#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix check: <http://dataguard.local/shapes/dqv#> .

check:Measurement a sh:NodeShape ;
    sh:targetClass dqv:QualityMeasurement ;
    sh:property [ sh:path dqv:isMeasurementOf ; sh:minCount 1 ; sh:maxCount 1 ;
                  sh:class dqv:Metric ] ;
    sh:property [ sh:path dqv:value ; sh:minCount 1 ; sh:maxCount 1 ;
                  sh:datatype xsd:decimal ; sh:minInclusive 0 ; sh:maxInclusive 1 ] ;
    sh:property [ sh:path dqv:computedOn ; sh:minCount 1 ; sh:maxCount 1 ;
                  sh:nodeKind sh:IRI ] .
"""


class InvalidDqvError(ValueError):
    """The DQV output does not follow its own shapes."""


def dataset_iri(dataset_id: str) -> URIRef:
    """The IRI of a dataset in the DQV output."""
    return URIRef(f"{DATA}/datasets/{dataset_id}")


def dimension_metric(dimension: str) -> URIRef:
    """The metric that gives the score of a dimension, for example ``.../metrics/AccuracyScore``."""
    return URIRef(f"{DATA}/metrics/{dimension}Score")


def build_dqv(summary: AssessmentSummary, run_id: str) -> Graph:
    """Return the measurements of the summary as an RDF graph."""
    graph = Graph()
    graph.bind("dqv", DQV)
    graph.bind("dg", DG)
    dataset = dataset_iri(summary.dataset_id)
    base = f"{DATA}/runs/{run_id}/measurements"

    for result in summary.constraints:
        if result.pass_rate is not None:
            _add_measurement(
                graph,
                URIRef(f"{base}/{result.constraint_id}"),
                DG[result.constraint_id],
                result.pass_rate,
                dataset,
            )
    for dimension in summary.dimensions:
        if dimension.score is None:
            continue
        metric = dimension_metric(dimension.dimension)
        graph.add((metric, RDF.type, DQV.Metric))
        graph.add((metric, DQV.inDimension, DG[dimension.dimension]))
        graph.add((metric, RDFS.label, Literal(f"{dimension.dimension} score", lang="en")))
        _add_measurement(
            graph, URIRef(f"{base}/{dimension.dimension}"), metric, dimension.score, dataset
        )
    return graph


def _add_measurement(
    graph: Graph, measurement: URIRef, metric: URIRef, value: float, dataset: URIRef
) -> None:
    graph.add((measurement, RDF.type, DQV.QualityMeasurement))
    graph.add((measurement, DQV.isMeasurementOf, metric))
    graph.add(
        (measurement, DQV.value, Literal(Decimal(str(round(value, 4))), datatype=XSD.decimal))
    )
    graph.add((measurement, DQV.computedOn, dataset))


def check_dqv(graph: Graph, ontology: Graph) -> None:
    """Raise ``InvalidDqvError`` if a measurement breaks the shapes.

    The ontology is added so that SHACL knows that a constraint is a ``dqv:Metric``.
    """
    shapes = Graph().parse(data=DQV_SHAPES, format="turtle")
    conforms, _, text = pyshacl.validate(graph, shacl_graph=shapes, ont_graph=ontology)
    if not conforms:
        raise InvalidDqvError(f"The DQV output is not valid: {text}")


def measurement_count(graph: Graph) -> int:
    """The number of measurements in a DQV graph."""
    return len(set(graph.subjects(RDF.type, DQV.QualityMeasurement)))
