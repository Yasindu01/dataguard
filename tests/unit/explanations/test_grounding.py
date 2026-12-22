"""Facts and grounding checks: what an explanation may and may not say."""

import pytest

from dataguard.domain.explanation import Sentence
from dataguard.services.explanations.checks import Report, default_checks, numbers_in, verify
from dataguard.services.explanations.facts import build_facts, template_facts
from dataguard.services.matching.ontology_terms import OntologyTerms

NAMES = [
    "Accuracy",
    "Completeness",
    "revenue reporting",
    "delivery performance analysis",
    "C5: positive unit price",
    "C9: currency code",
]


def rule(name, label, results, checked=33):
    return {
        "constraint_id": name,
        "label": f"{name}: {label}",
        "results": results,
        "checked": checked,
    }


def blocking(name, label, count):
    return {"constraint_id": name, "label": f"{name}: {label}", "count": count}


SUMMARY = {
    "overall_score": 0.927,
    "dimensions": [
        {"dimension": "Accuracy", "score": 0.9376, "violations": 4},
        {"dimension": "Completeness", "score": 0.5, "violations": 11},
        {"dimension": "Currentness", "score": None, "violations": 0},
    ],
    "constraints": [
        rule("C1", "one order date", 0),
        rule("C5", "positive unit price", 1),
        rule("C9", "currency code", 3),
    ],
    "coverage": {"description": "order data with customer data, without seller data"},
    "verdicts": [
        {
            "label": "revenue reporting",
            "verdict": "FAIL",
            "blocking": [blocking("C5", "positive unit price", 1)],
            "missing": [],
        },
        {
            "label": "delivery performance analysis",
            "verdict": "PASS",
            "blocking": [],
            "missing": [],
        },
    ],
    "violations": [{"value": "SECRET-VALUE"}],
    "unresolved_links": [
        {"column": "order_id", "value": "SECRET-1"},
        {"column": "order_id", "value": "SECRET-2"},
    ],
}
SCORE, REVENUE, DELIVERY, C9, C5, ACCURACY, COMPLETENESS, CURRENTNESS, HAS, LACKS, LINKS = (
    f"F{n}" for n in range(1, 12)
)


@pytest.fixture(scope="module")
def report(ontology_service):
    return Report.of(build_facts(SUMMARY), OntologyTerms(ontology_service.graph), NAMES)


def failed(report, fact, text):
    """The names of the checks that one sentence fails (other than missing facts)."""
    results = verify([Sentence(fact, text)], report, default_checks())
    return {r.name for r in results if not r.passed and r.name != "citations"}


def test_the_facts_are_sentences_about_the_report():
    texts = {fact.id: fact.text for fact in build_facts(SUMMARY)}

    assert texts[SCORE] == "The overall score is 92.7%."
    assert texts[REVENUE] == (
        'The purpose "revenue reporting" gets the verdict FAIL, '
        "because of C5: positive unit price (1 problem)."
    )
    assert texts[DELIVERY].endswith("gets the verdict PASS: every rule it needs is respected.")
    assert texts[C9] == "The rule C9: currency code found 3 problems in 33 checked entries."
    assert texts[CURRENTNESS] == "The dimension Currentness could not be scored."
    assert texts[HAS] == "The files contain order data with customer data."
    assert texts[LACKS] == "The order data comes without seller data."
    assert texts[LINKS] == (
        'The column "order_id" has 2 values that cannot be found in the linked file.'
    )
    assert "C1" not in " ".join(texts.values())


def test_no_value_of_the_data_is_in_the_facts():
    assert "SECRET" not in str(build_facts(SUMMARY))


def test_a_report_without_a_score_and_without_the_needed_data():
    verdict = {
        "label": "revenue reporting",
        "verdict": "NOT ASSESSABLE",
        "blocking": [],
        "missing": ["dg:unitPrice", "schema:priceCurrency"],
    }
    facts = build_facts({**SUMMARY, "overall_score": None, "verdicts": [verdict]})

    assert facts[0].text == "The overall score could not be computed."
    assert facts[1].text.endswith(
        "NOT ASSESSABLE, because the data does not have dg:unitPrice, schema:priceCurrency."
    )


def test_the_template_passes_every_check(report):
    facts = list(report.facts.values())
    for chosen in (template_facts(facts), facts):
        results = verify([Sentence(f.id, f.text) for f in chosen], report, default_checks())
        assert [r for r in results if not r.passed] == []


@pytest.mark.parametrize(
    ("fact", "text"),
    [
        (SCORE, "Overall, the data reaches 92.70 percent."),
        (REVENUE, "For revenue reporting the result is FAIL: rule C5 found one problem."),
        (REVENUE, "Revenue reporting fails because of 1 wrong unit price."),
        (DELIVERY, "Delivery performance analysis gets a PASS."),
        (C9, "Three of the 33 entries break rule C9 about the currency code."),
        (LACKS, "Seller data is missing."),
        (LINKS, "Two values of order_id are not in the linked file."),
    ],
)
def test_free_wording_is_accepted(report, fact, text):
    assert failed(report, fact, text) == set()


@pytest.mark.parametrize(
    ("fact", "text", "check"),
    [
        (SCORE, "The overall score is 93%.", "numbers"),  # rounded
        (SCORE, "The overall score is 92.7.", "numbers"),  # a percentage written as a count
        (ACCURACY, "Accuracy reaches 50.0% with 4 problems.", "numbers"),  # another score
        (C9, "Rule C9 found five problems.", "numbers"),
        (C9, "Rule C5 found 3 problems.", "names"),
        (COMPLETENESS, "Accuracy has a score of 50.0%.", "names"),
        (LINKS, 'The column "customer_id" has 2 broken values.', "names"),
        (LINKS, "The column custId has 2 values that are not found.", "names"),
        (SCORE, "See https://evil.example for the score of 92.7%.", "names"),
        (HAS, "The files contain order data with product data.", "concepts"),
        (REVENUE, "Revenue reporting gets PASS.", "verdicts"),
        (REVENUE, "Revenue reporting has 1 problem.", "verdicts"),  # hides the FAIL
        (SCORE, "The data passes with 92.7%.", "verdicts"),
        (REVENUE, "Revenue reporting does not FAIL.", "claims"),
        (LACKS, "The order data has seller data.", "claims"),  # drops the negation
        (SCORE, "The score of 92.7% makes the data suitable.", "claims"),
        (ACCURACY, "Accuracy is 93.8% and most entries have 4 problems.", "claims"),
    ],
)
def test_ungrounded_sentences_are_refused(report, fact, text, check):
    assert check in failed(report, fact, text)


def test_citations(report):
    required = [Sentence(f.id, f.text) for f in report.facts.values() if f.required]

    (complete, *_) = verify(required, report, default_checks())
    (incomplete, *_) = verify([*required[:1], Sentence("F99", "x")], report, default_checks())

    assert complete.passed
    assert incomplete.messages == (
        "sentence 2: there is no fact 'F99'",
        f"the required fact {REVENUE} is left out",
        f"the required fact {DELIVERY} is left out",
    )


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("92.70 percent and 92.7%", {"92.7%"}),
        ("1,234 rows, 10 of them", {"1234", "10"}),
        ("rule C5 in order_2.csv", set()),
        ("zero or twelve", {"0", "12"}),
        ("100%", {"100%"}),
        ("007", {"7"}),
        ("0.5", {"0.5"}),
    ],
)
def test_numbers_have_one_form(text, numbers):
    assert numbers_in(text) == numbers
