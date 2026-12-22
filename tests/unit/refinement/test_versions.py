import shutil

import pytest
from rdflib import Graph

from dataguard.repositories.database import open_database
from dataguard.repositories.ontology_version_repository import OntologyVersionRepository
from dataguard.services.namespaces import DG, SHAPES
from dataguard.services.ontology_service import OntologyService
from dataguard.services.reasoner import java_is_available
from dataguard.services.versions import (
    VersionCheckError,
    VersionNotFoundError,
    VersionService,
    next_version_info,
)
from tests.conftest import ONTOLOGY_DIR
from tests.unit.refinement import proposals

needs_java = pytest.mark.skipif(not java_is_available(), reason="HermiT needs Java")


def test_the_first_start_saves_the_base_version(make_system):
    system = make_system()

    [version] = system.versions.list_versions()

    assert (version.number, version.author, version.parent, version.is_active) == (
        1,
        "system",
        None,
        True,
    )
    assert version.version_info == system.ontology.version
    assert system.versions.turtle(1) == system.ontology.base_extension_text()
    assert [event.version_number for event in system.versions.history()] == [1]


@needs_java
def test_a_restart_keeps_the_published_version_active(make_system):
    first = make_system()
    first.versions.publish_addition(proposals.GIFT_CARD_TURTLE, "cora", "gift cards")

    again = make_system()

    assert again.versions.list_versions()[0].is_active
    assert (DG.GiftCardPayment, None, None) in again.ontology.graph
    assert len(again.versions.list_versions()) == 2


def test_new_repository_files_become_a_new_base_version(make_system, tmp_path):
    make_system()
    newer = tmp_path / "ontology"
    shutil.copytree(ONTOLOGY_DIR, newer)
    path = newer / "dataguard.ttl"
    old_info = OntologyService(ONTOLOGY_DIR).version
    path.write_text(
        path.read_text(encoding="utf-8").replace(f'"{old_info}"', '"9.0.0"'), encoding="utf-8"
    )
    repository = OntologyVersionRepository(
        open_database(tmp_path / "test.db"), tmp_path / "versions"
    )
    ontology = OntologyService(newer)

    active = VersionService(ontology, repository).start()

    assert (active.number, active.version_info) == (2, "9.0.0")
    assert ontology.version == "9.0.0"


@needs_java
def test_publishing_increases_the_version_info(make_system):
    system = make_system()
    base = system.ontology.version

    version = system.versions.publish_addition(proposals.GIFT_CARD_TURTLE, "cora", "gift cards")

    assert version.version_info == next_version_info([base])
    assert system.ontology.version == version.version_info


@needs_java
def test_the_diff_of_a_known_change(make_system):
    system = make_system()
    base = system.ontology.version
    version = system.versions.publish_addition(proposals.GIFT_CARD_TURTLE, "cora", "gift cards")

    diff = system.versions.diff(1, 2)

    terms = {term.term: term for term in diff.terms}
    assert set(terms) == {"dg:GiftCardPayment", "https://github.com/Yasindu01/dataguard/ontology"}
    gift_card = terms["dg:GiftCardPayment"]
    assert gift_card.removed == ()
    assert gift_card.added == (
        "rdf:type owl:Class",
        'rdfs:comment "A payment made with a gift card. Gap: schema.org has no class for it."@en',
        'rdfs:label "gift card payment"@en',
        "rdfs:subClassOf schema:PaymentMethod",
    )
    header = terms["https://github.com/Yasindu01/dataguard/ontology"]
    assert header.added == (f'owl:versionInfo "{version.version_info}"',)
    assert header.removed == (f'owl:versionInfo "{base}"',)


@needs_java
def test_the_diff_back_is_the_mirror(make_system):
    system = make_system()
    system.versions.publish_addition(proposals.GIFT_CARD_TURTLE, "cora", "gift cards")

    forward = {t.term: t for t in system.versions.diff(1, 2).terms}
    backward = {t.term: t for t in system.versions.diff(2, 1).terms}

    assert {k: (v.added, v.removed) for k, v in forward.items()} == {
        k: (v.removed, v.added) for k, v in backward.items()
    }


@needs_java
def test_rollback_activates_an_older_version_as_a_new_event(make_system):
    system = make_system()
    system.versions.publish_addition(proposals.WITH_CONSTRAINT.turtle, "cora", "coupons")
    assert (SHAPES["C13-Pattern"], None, None) in system.validation.shapes

    active = system.versions.activate(1, "cora")

    assert active.number == 1 and active.is_active
    assert (DG.couponCode, None, None) not in system.ontology.graph
    assert (SHAPES["C13-Pattern"], None, None) not in system.validation.shapes
    assert [e.version_number for e in system.versions.history()] == [1, 2, 1]
    assert system.versions.history()[0].activated_by == "cora"
    assert len(system.versions.list_versions()) == 2  # nothing is deleted


@needs_java
def test_a_rollback_that_breaks_a_competency_question_is_refused(make_system):
    system = make_system()
    # A version saved before revenue reporting needed C9: CQ6 would lose an answer.
    broken = Graph().parse(data=system.versions.turtle(1), format="turtle")
    broken.remove((DG.RevenueReporting, DG.requiresConstraint, DG.C9))
    system.version_repository.add(broken.serialize(format="turtle"), "0.0.9", "old", "old", None)

    with pytest.raises(VersionCheckError, match="CQ6 gives a different answer") as error:
        system.versions.activate(2, "cora")

    assert len(error.value.problems) == 1
    assert system.versions.list_versions()[-1].is_active  # version 1 stays active
    assert (DG.RevenueReporting, DG.requiresConstraint, DG.C9) in system.ontology.graph


@needs_java
def test_an_inconsistent_version_is_refused(make_system):
    system = make_system()
    extension = (
        system.ontology.extension
        + Graph().parse(data=proposals.INCONSISTENT.turtle, format="turtle", publicID=None)
        if False
        else None
    )
    problems = system.versions.problems_with_addition(proposals.INCONSISTENT.turtle)

    assert extension is None
    assert problems == ["dg:GiftCardPayment can never have an individual"]


def test_an_unknown_version(make_system):
    system = make_system()

    with pytest.raises(VersionNotFoundError):
        system.versions.activate(7, "cora")
    with pytest.raises(VersionNotFoundError):
        system.versions.diff(1, 7)


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        (["0.4.0"], "0.4.1"),
        (["0.4.0", "0.4.1", "0.4.2"], "0.4.3"),
        (["0.4.2", "0.4.0"], "0.4.3"),  # after a rollback, a number is never repeated
        (["latest"], "0.0.1"),
    ],
)
def test_next_version_info(existing, expected):
    assert next_version_info(existing) == expected
