"""Checks of the ontology that need the HermiT reasoner."""

import os

import pytest
from rdflib import OWL, RDF, RDFS, Graph, Literal, Namespace

from dataguard.services import reasoner
from dataguard.services.reasoner import JavaNotFoundError, java_is_available, run_hermit
from tests.conftest import ONTOLOGY_DIR

SCHEMA = Namespace("https://schema.org/")
DG = Namespace("https://github.com/Yasindu01/dataguard/ontology#")
EX = Namespace("http://example.org/")

# On the CI server a missing Java must be an error, so the tests are never skipped there.
needs_java = pytest.mark.skipif(
    not java_is_available() and "CI" not in os.environ,
    reason="HermiT needs Java, and no 'java' command was found",
)


@needs_java
def test_ontology_is_consistent_and_every_class_is_satisfiable(ontology_service):
    result = run_hermit(ontology_service.graph)

    assert result.is_consistent
    assert result.unsatisfiable_classes == set()


@needs_java
def test_item_marked_as_return_is_classified_as_return_item(ontology_service):
    data = Graph()
    data.add((EX.returned, RDF.type, SCHEMA.OrderItem))
    data.add((EX.returned, DG.isReturn, Literal(True)))
    data.add((EX.sold, RDF.type, SCHEMA.OrderItem))
    data.add((EX.sold, DG.isReturn, Literal(False)))

    result = run_hermit(ontology_service.graph + data)

    assert str(DG.ReturnItem) in result.inferred_types[str(EX.returned)]
    assert str(DG.ReturnItem) not in result.inferred_types[str(EX.sold)]


@needs_java
def test_individual_in_two_disjoint_classes_is_inconsistent(ontology_service):
    data = Graph()
    data.add((EX.wrong, RDF.type, SCHEMA.Order))
    data.add((EX.wrong, RDF.type, SCHEMA.Product))

    result = run_hermit(ontology_service.graph + data)

    assert not result.is_consistent
    assert not result.is_valid


@needs_java
def test_class_that_cannot_have_individuals_is_found(ontology_service):
    extra = Graph()
    extra.add((EX.OrderProduct, RDF.type, OWL.Class))
    extra.add((EX.OrderProduct, RDFS.subClassOf, SCHEMA.Order))
    extra.add((EX.OrderProduct, RDFS.subClassOf, SCHEMA.Product))

    result = run_hermit(ontology_service.graph + extra)

    assert result.is_consistent
    assert result.unsatisfiable_classes == {str(EX.OrderProduct)}
    assert not result.is_valid


def test_missing_java_gives_a_clear_error(monkeypatch):
    monkeypatch.setattr(reasoner, "java_is_available", lambda: False)

    with pytest.raises(JavaNotFoundError, match="needs Java"):
        run_hermit(Graph())


@needs_java
def test_command_line_check_accepts_the_ontology(monkeypatch, capsys):
    monkeypatch.setenv("DATAGUARD_ONTOLOGY_DIR", str(ONTOLOGY_DIR))

    assert reasoner.main() == 0
    assert "consistent = True" in capsys.readouterr().out
