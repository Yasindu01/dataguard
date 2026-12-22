"""Checks that the ontology is complete and can answer the competency questions."""

import pytest
from rdflib import RDF, RDFS, Graph, Namespace, URIRef

from dataguard.services.competency_questions import check_competency_questions, expected_answers
from dataguard.services.ontology_service import ONTOLOGY_FILES, OntologyService
from tests.conftest import ONTOLOGY_DIR

DG = Namespace("https://github.com/Yasindu01/dataguard/ontology#")
EX = Namespace("http://example.org/")

EXPECTED_ANSWERS = {
    "cq1": {EX.order2, EX.order3},
    "cq2": {EX.item3, EX.item4},
    "cq3": {EX.delivery2},
    "cq4": {EX.item2},
    "cq5": {DG.C7},
    "cq6": {DG.C1, DG.C3, DG.C5, DG.C6, DG.C8, DG.C9},
}


@pytest.mark.parametrize("file_name", ONTOLOGY_FILES)
def test_file_parses(file_name):
    assert len(Graph().parse(ONTOLOGY_DIR / file_name)) > 0


def test_every_dg_term_has_a_label_and_a_comment(ontology_service):
    graph = ontology_service.graph
    # Looking at every position also finds terms that are used but never defined.
    used_terms = {
        node
        for triple in graph
        for node in triple
        if isinstance(node, URIRef) and node.startswith(str(DG))
    }

    assert used_terms
    for term in used_terms:
        assert graph.value(term, RDFS.label), f"{term} has no label"
        assert graph.value(term, RDFS.comment), f"{term} has no comment"


def test_the_twelve_constraints_exist(ontology_service):
    constraints = set(ontology_service.graph.subjects(RDF.type, DG.QualityConstraint))

    assert constraints == {DG[f"C{number}"] for number in range(1, 13)}


@pytest.mark.parametrize(
    "property_name", ["onClass", "constraintType", "severity", "measuresDimension"]
)
def test_every_constraint_is_complete(ontology_service, property_name):
    graph = ontology_service.graph

    for constraint in graph.subjects(RDF.type, DG.QualityConstraint):
        assert graph.value(constraint, DG[property_name], any=True), (
            f"{constraint} has no {property_name}"
        )


@pytest.mark.parametrize(("question_id", "expected"), EXPECTED_ANSWERS.items())
def test_competency_question(ontology_service, question_id, expected):
    data = Graph().parse(ONTOLOGY_DIR / "cq" / "test_graph.ttl")

    answer = ontology_service.answer_competency_question(question_id, data)

    assert answer == {str(iri) for iri in expected}


def test_every_competency_question_is_tested():
    files = {path.stem for path in (ONTOLOGY_DIR / "cq").glob("*.rq")}

    assert files == set(EXPECTED_ANSWERS)


def test_the_suite_file_has_the_same_expected_answers():
    answers = expected_answers(ONTOLOGY_DIR)

    assert {q: set(a.answers) for q, a in answers.items()} == {
        q: {str(i) for i in iris} for q, iris in EXPECTED_ANSWERS.items()
    }
    assert {q for q, a in answers.items() if not a.exact} == {"cq5", "cq6"}


def test_a_new_constraint_may_add_an_answer_to_cq5(ontology_service):
    extended = ontology_service.graph + Graph()
    extended.add((DG.C99, RDF.type, DG.QualityConstraint))
    extended.add((DG.C99, DG.measuresDimension, DG.Consistency))

    assert ontology_service.competency_problems(extended) == []


def test_the_suite_passes_on_the_base_ontology(ontology_service):
    assert ontology_service.competency_problems() == []


def test_the_suite_finds_a_broken_answer(ontology_service):
    broken = ontology_service.graph + Graph()
    broken.remove((DG.C7, DG.measuresDimension, None))

    problems = ontology_service.competency_problems(broken)

    assert len(problems) == 1
    assert problems[0].startswith("CQ5 gives a different answer")


def test_the_suite_reports_a_query_that_cannot_run(tmp_path, ontology_service):
    (tmp_path / "cq").mkdir()
    for name in ("test_graph.ttl",):
        (tmp_path / "cq" / name).write_bytes((ONTOLOGY_DIR / "cq" / name).read_bytes())
    (tmp_path / "cq" / "expected_answers.json").write_text(
        '{"cq9": {"match": "exact", "answers": []}}', encoding="utf-8"
    )
    (tmp_path / "cq" / "cq9.rq").write_text("SELECT nonsense", encoding="utf-8")

    problems = check_competency_questions(tmp_path, ontology_service.graph)

    assert problems[0].startswith("CQ9 cannot run")


def test_missing_version_is_reported(tmp_path):
    for file_name in ONTOLOGY_FILES:
        (tmp_path / file_name).write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="versionInfo"):
        _ = OntologyService(tmp_path).version


def test_delivery_profile_requires_the_delivery_date_checks(ontology_service):
    required = set(
        ontology_service.graph.objects(DG.DeliveryPerformanceAnalysis, DG.requiresConstraint)
    )

    assert {DG.C11, DG.C12} <= required
