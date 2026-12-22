import pytest

from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.services.reasoner import java_is_available
from dataguard.services.refinement import checks
from dataguard.services.refinement.checks import (
    CompetencyQuestionCheck,
    ConsistencyCheck,
    ConstraintCheck,
    ConventionCheck,
    RegressionCheck,
    ReuseCheck,
    SyntaxCheck,
    default_checks,
    verify,
)
from tests.conftest import ONTOLOGY_DIR
from tests.unit.refinement import proposals

needs_java = pytest.mark.skipif(not java_is_available(), reason="HermiT needs Java")


def candidate(ontology_service, proposal):
    result, parsed = SyntaxCheck().parse(proposal, ontology_service.graph, ONTOLOGY_DIR)
    assert result.passed, result.messages
    return parsed


def run(check, ontology_service, proposal):
    return check.run(candidate(ontology_service, proposal))


def test_syntax_passes_and_finds_the_new_term(ontology_service):
    parsed = candidate(ontology_service, proposals.VALID)

    assert [str(t) for t in parsed.new_terms] == [
        "https://github.com/Yasindu01/dataguard/ontology#GiftCardPayment"
    ]


def test_syntax_reports_malformed_turtle(ontology_service):
    result, parsed = SyntaxCheck().parse(proposals.MALFORMED, ontology_service.graph, ONTOLOGY_DIR)

    assert parsed is None
    assert not result.passed
    assert result.messages[0].startswith("the Turtle does not parse")


@pytest.mark.parametrize(
    ("parts", "message"),
    [
        ({"sparql": "SELECT ?x WHERE {"}, "the SPARQL does not parse"),
        ({"sparql": "ASK { ?x ?y ?z }"}, "the query must be a SELECT query"),
        ({"positive": "ex:a ex:b"}, "the positive example does not parse"),
        ({"negative": "ex:a ex:b"}, "the negative example does not parse"),
        ({"turtle": "# only a comment"}, "the Turtle adds nothing"),
    ],
)
def test_syntax_reports_each_broken_part(ontology_service, parts, message):
    result, _ = SyntaxCheck().parse(
        proposals.proposal(**parts), ontology_service.graph, ONTOLOGY_DIR
    )

    assert any(m.startswith(message) for m in result.messages)


def test_conventions_pass_for_a_new_dg_class(ontology_service):
    assert run(ConventionCheck(), ontology_service, proposals.VALID).passed


def test_conventions_refuse_a_redefined_schema_term(ontology_service):
    result = run(ConventionCheck(), ontology_service, proposals.REDEFINES_SCHEMA)

    assert not result.passed
    assert result.messages == (
        "schema:paymentMethod already exists: it must not be redefined (the proposal adds "
        "http://www.w3.org/2000/01/rdf-schema#range)",
    )


def test_conventions_allow_a_synonym_on_an_existing_term(ontology_service):
    synonym = proposals.proposal(
        turtle=proposals.GIFT_CARD_TURTLE + 'schema:paymentMethod skos:altLabel "paid with"@en .'
    )

    assert run(ConventionCheck(), ontology_service, synonym).passed


def test_conventions_refuse_a_term_outside_dg_and_a_missing_comment(ontology_service):
    turtle = (
        'ex:Coupon a owl:Class ; rdfs:label "coupon"@en .\n'
        'dg:Voucher a owl:Class ; rdfs:label "voucher"@en .'
    )

    result = run(ConventionCheck(), ontology_service, proposals.proposal(turtle=turtle))

    assert set(result.messages) == {
        "http://example.org/Coupon is created outside the dg: namespace",
        "http://example.org/Coupon has no rdfs:comment",
        "dg:Voucher has no rdfs:comment",
    }


def test_reuse_flags_a_near_duplicate_with_the_existing_iri(ontology_service):
    check = ReuseCheck(TfidfEmbeddings(), threshold=0.8)

    result = run(check, ontology_service, proposals.NEAR_DUPLICATE)

    assert not result.passed
    assert "dg:deliveryDate ('delivery dates') is very close to " in result.messages[0]
    assert "https://github.com/Yasindu01/dataguard/ontology#deliveredDate" in result.messages[0]
    assert result.messages[0].endswith("reuse the existing term instead")


def test_reuse_flags_the_same_label(ontology_service):
    same = proposals.NEAR_DUPLICATE.turtle.replace('"delivery dates"', '"delivered date"')

    result = run(
        ReuseCheck(TfidfEmbeddings(), 0.99), ontology_service, proposals.proposal(turtle=same)
    )

    assert (
        "has the same label as https://github.com/Yasindu01/dataguard/ontology#deliveredDate"
        in result.messages[0]
    )


def test_reuse_passes_for_a_new_concept(ontology_service):
    assert run(ReuseCheck(TfidfEmbeddings(), 0.8), ontology_service, proposals.VALID).passed


def test_reuse_passes_when_nothing_new_is_defined(ontology_service):
    turtle = 'schema:paymentMethod skos:altLabel "paid with"@en .'

    result = run(
        ReuseCheck(TfidfEmbeddings(), 0.8), ontology_service, proposals.proposal(turtle=turtle)
    )

    assert result.passed


def test_a_complete_new_constraint_compiles(ontology_service):
    result = run(ConstraintCheck(), ontology_service, proposals.WITH_CONSTRAINT)

    assert result.passed
    assert result.messages == ("1 new constraint(s) complete and compiled",)


def test_an_incomplete_constraint_is_refused(ontology_service):
    result = run(ConstraintCheck(), ontology_service, proposals.INCOMPLETE_CONSTRAINT)

    assert result.messages == ("dg:C13 has no dg:severity",)


def test_a_constraint_that_does_not_compile_is_refused(ontology_service):
    turtle = proposals.CONSTRAINT_TURTLE.replace("dg:Pattern", "dg:Teleport")

    result = run(ConstraintCheck(), ontology_service, proposals.proposal(turtle=turtle))

    assert not result.passed
    assert "No compiler for constraint type Teleport" in result.messages[0]


@needs_java
def test_consistency_passes_for_a_valid_proposal(ontology_service):
    assert run(ConsistencyCheck(), ontology_service, proposals.VALID).passed


@needs_java
def test_consistency_finds_an_unsatisfiable_class(ontology_service):
    result = run(ConsistencyCheck(), ontology_service, proposals.INCONSISTENT)

    assert result.messages == ("these classes can never have an individual: dg:GiftCardPayment",)


@needs_java
def test_consistency_finds_a_contradiction(ontology_service):
    turtle = proposals.GIFT_CARD_TURTLE + "\ndg:card9 a dg:GiftCardPayment, schema:Person ."

    result = run(ConsistencyCheck(), ontology_service, proposals.proposal(turtle=turtle))

    assert result.messages == ("HermiT finds the ontology with the additions inconsistent",)


def test_consistency_without_java_fails_with_a_message(ontology_service, monkeypatch):
    def no_java(graph):
        raise checks.JavaNotFoundError("HermiT needs Java.")

    monkeypatch.setattr(checks, "run_hermit", no_java)

    assert run(ConsistencyCheck(), ontology_service, proposals.VALID).messages == (
        "HermiT needs Java.",
    )


def test_the_competency_question_passes_on_the_two_examples(ontology_service):
    result = run(CompetencyQuestionCheck(), ontology_service, proposals.VALID)

    assert result.passed


def test_the_competency_question_fails_when_the_examples_are_swapped(ontology_service):
    swapped = proposals.proposal(
        positive=proposals.GIFT_CARD_NEGATIVE, negative=proposals.GIFT_CARD_POSITIVE
    )

    result = run(CompetencyQuestionCheck(), ontology_service, swapped)

    assert result.messages == (
        "the query returns nothing on the positive example",
        "the query returns ['http://example.org/o1'] on the negative example, "
        "where it must return nothing",
    )


def test_a_query_that_fails_when_it_runs(ontology_service):
    broken = proposals.proposal(sparql="SELECT ?x WHERE { ?x ?p ?o } ORDER BY xsd:nothing(?x)")

    result = run(CompetencyQuestionCheck(), ontology_service, broken)

    assert not result.passed


def test_regression_passes_when_nothing_changes(ontology_service):
    assert run(RegressionCheck(), ontology_service, proposals.VALID).passed


def test_regression_fails_when_an_old_question_changes(ontology_service):
    # Example data leaked into the ontology: an item of the test graph becomes a return.
    turtle = proposals.GIFT_CARD_TURTLE + "\nex:item1 dg:isReturn true ."

    result = run(RegressionCheck(), ontology_service, proposals.proposal(turtle=turtle))

    assert not result.passed
    assert result.messages[0].startswith("CQ4 gives a different answer")


@needs_java
def test_verify_runs_every_check_in_order(ontology_service):
    results = verify(
        proposals.VALID,
        ontology_service.graph,
        ONTOLOGY_DIR,
        default_checks(TfidfEmbeddings(), 0.8),
    )

    assert [r.name for r in results] == [
        "syntax",
        "namespace and conventions",
        "reuse",
        "constraints",
        "consistency",
        "competency question",
        "regression",
    ]
    assert all(r.passed for r in results)


def test_verify_stops_after_a_syntax_error(ontology_service):
    results = verify(
        proposals.MALFORMED,
        ontology_service.graph,
        ONTOLOGY_DIR,
        default_checks(TfidfEmbeddings(), 0.8),
    )

    assert [r.name for r in results] == ["syntax"]
