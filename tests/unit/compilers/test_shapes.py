"""Rules that hold for all generated shapes."""

import pyshacl
import pytest
from rdflib import RDF, BNode, Graph

from dataguard.services import shacl_compiler
from dataguard.services.constraints import ConstraintError
from dataguard.services.namespaces import DG, SH
from dataguard.services.shacl_compiler import compile_shapes
from tests.conftest import ONTOLOGY_DIR
from tests.unit.compilers.helpers import broken_by, turtle

COMPLETE = """
dg:C99 a dg:QualityConstraint ; rdfs:comment "A product name has at most 5 letters." ;
    dg:onClass schema:Product ; dg:onProperty schema:name ;
    dg:constraintType dg:Pattern ; dg:value "^.{0,5}$" ;
    dg:severity dg:Warning ; dg:measuresDimension dg:Accuracy .
"""


def test_same_ontology_gives_the_same_shapes(ontology_service):
    reloaded = Graph().parse(data=ontology_service.graph.serialize(format="nt"), format="nt")

    first = compile_shapes(ontology_service.graph).serialize()

    assert compile_shapes(reloaded).serialize() == first


def test_every_shape_can_be_traced(ontology_service):
    shapes = compile_shapes(ontology_service.graph)
    nodes = {*shapes.subjects(RDF.type, SH.PropertyShape), *shapes.subjects(RDF.type, SH.NodeShape)}

    assert len(nodes) == 14  # C1 and C2 have two types each
    for node in nodes:
        assert shapes.value(node, DG.fromConstraint)
        assert shapes.value(node, SH.severity) in {SH.Violation, SH.Warning}
        assert shapes.value(node, SH.message)


def test_shapes_have_no_blank_nodes(ontology_service):
    shapes = compile_shapes(ontology_service.graph)

    assert not any(isinstance(node, BNode) for triple in shapes for node in triple)


def test_shapes_are_valid_shacl(ontology_service):
    shapes = compile_shapes(ontology_service.graph)

    conforms, _, _ = pyshacl.validate(Graph(), shacl_graph=shapes, advanced=True, meta_shacl=True)

    assert conforms


def test_new_constraint_works_without_a_code_change(ontology_service):
    ontology = ontology_service.graph + turtle(COMPLETE)
    data = """
    ex:short a schema:Product ; schema:name "Lamp" .
    ex:long a schema:Product ; schema:name "Lampshade" .
    """

    assert broken_by(ontology, "C99", data) == ["long"]


@pytest.mark.parametrize(
    ("removed", "message"),
    [
        ("dg:onClass schema:Product ;", "no dg:onClass"),
        ("dg:onProperty schema:name ;", "no dg:onProperty"),
        ("dg:constraintType dg:Pattern ;", "no dg:constraintType"),
        ('dg:value "^.{0,5}$" ;', "no dg:value"),
        ("dg:severity dg:Warning ;", "no dg:severity"),
    ],
)
def test_incomplete_constraint_is_refused(ontology_service, removed, message):
    ontology = ontology_service.graph + turtle(COMPLETE.replace(removed, ""))

    with pytest.raises(ConstraintError, match=message):
        compile_shapes(ontology)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("dg:Pattern", "dg:Unknown", "No compiler"),
        ("dg:Warning", "dg:Unknown", "unknown severity"),
        ("dg:Pattern", "dg:NotBefore", "no dg:comparedWith"),
    ],
)
def test_wrong_constraint_is_refused(ontology_service, old, new, message):
    ontology = ontology_service.graph + turtle(COMPLETE.replace(old, new))

    with pytest.raises(ConstraintError, match=message):
        compile_shapes(ontology)


def test_command_prints_the_shapes(monkeypatch, capsys):
    monkeypatch.setenv("DATAGUARD_ONTOLOGY_DIR", str(ONTOLOGY_DIR))

    assert shacl_compiler.main() == 0
    printed = Graph().parse(data=capsys.readouterr().out, format="turtle")
    assert len(printed) > 0
