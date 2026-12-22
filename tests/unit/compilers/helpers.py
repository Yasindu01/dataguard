"""Runs the compiled shapes on a few lines of Turtle."""

import pyshacl
from rdflib import RDF, Graph

from dataguard.services.namespaces import DG, SH, local_name
from dataguard.services.shacl_compiler import compile_shapes

PREFIXES = """
@prefix ex: <http://example.org/> .
@prefix dg: <https://github.com/Yasindu01/dataguard/ontology#> .
@prefix dqv: <http://www.w3.org/ns/dqv#> .
@prefix schema: <https://schema.org/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""


def turtle(text: str) -> Graph:
    return Graph().parse(data=PREFIXES + text, format="turtle")


def broken_by(ontology: Graph, constraint_id: str, data: str) -> list[str]:
    """Return the names of the individuals that break one constraint, sorted."""
    shapes = compile_shapes(ontology)
    _, report, _ = pyshacl.validate(turtle(data) + ontology, shacl_graph=shapes, advanced=True)
    names = []
    for result in report.subjects(RDF.type, SH.ValidationResult):
        shape = report.value(result, SH.sourceShape)
        if shapes.value(shape, DG.fromConstraint) == DG[constraint_id]:
            names.append(local_name(str(report.value(result, SH.focusNode))))
    return sorted(names)
