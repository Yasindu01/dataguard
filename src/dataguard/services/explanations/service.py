"""Stage 4: the repair loop, and the template when no explanation is accepted.

The model proposes sentences; the checks decide. A refused answer goes back with the problems
found. After ``max_rounds`` answers, or when the model cannot be reached, the facts themselves
become the explanation, so there is always a correct one.
"""

import logging
from dataclasses import asdict
from datetime import UTC, datetime

from rdflib import RDFS

from dataguard.adapters.llm.base import LLMClient, LLMUnavailableError
from dataguard.domain.explanation import MODEL, TEMPLATE, Explanation, Fact, Sentence
from dataguard.domain.run import Run
from dataguard.repositories.run_repository import RunRepository
from dataguard.services.assessment import RunNotFoundError
from dataguard.services.explanations.checks import Report, default_checks, verify
from dataguard.services.explanations.facts import build_facts, template_facts
from dataguard.services.explanations.prompt import ANSWER_SCHEMA, build_prompt, read_answer
from dataguard.services.matching.ontology_terms import OntologyTerms
from dataguard.services.namespaces import DG
from dataguard.services.ontology_service import OntologyService
from dataguard.services.report import completed_summary

logger = logging.getLogger(__name__)


class ExplanationService:
    """Explains completed runs in plain language and stores the explanation with the run."""

    def __init__(
        self, ontology: OntologyService, llm: LLMClient, runs: RunRepository, max_rounds: int
    ) -> None:
        """Keep the parts. The words of the ontology are read for each explanation."""
        self._ontology = ontology
        self._llm = llm
        self._runs = runs
        self._max_rounds = max_rounds
        self._checks = default_checks()

    def explain(self, run_id: str, user: str) -> Run:
        """Write an explanation for a completed run, store it, and return the run."""
        run = self._runs.get(run_id)
        if run is None:
            raise RunNotFoundError(f"There is no run '{run_id}'")
        facts = build_facts(completed_summary(run))
        sentences, rounds, refusals = self._ask(facts)
        source = MODEL
        if sentences is None:
            source = TEMPLATE
            sentences = tuple(Sentence(fact.id, fact.text) for fact in template_facts(facts))
        explanation = Explanation(
            sentences, source, rounds, tuple(refusals), datetime.now(UTC), user
        )
        run.explanation = {
            **asdict(explanation),
            "created_at": explanation.created_at.isoformat(),
        }
        self._runs.update(run)
        return run

    def _ask(self, facts: list[Fact]) -> tuple[tuple[Sentence, ...] | None, int, list[str]]:
        """Run the rounds. Return the accepted sentences (or None), the rounds and the refusals."""
        report = Report.of(facts, OntologyTerms(self._ontology.graph), self._names())
        refusals: list[str] = []
        sentences: tuple[Sentence, ...] = ()
        problems: list[str] = []
        for number in range(1, self._max_rounds + 1):
            prompt = build_prompt(facts, sentences, problems)
            try:
                sentences = read_answer(self._llm.ask_json(prompt, ANSWER_SCHEMA))
            except LLMUnavailableError as error:
                # The adapter has already tried again, so asking once more would not help.
                logger.warning("No explanation from the language model: %s", error)
                refusals.append(f"round {number}: no usable answer from the language model")
                return None, number, refusals
            results = verify(sentences, report, self._checks)
            problems = [f"{r.name}: {message}" for r in results for message in r.messages]
            if not problems:
                return sentences, number, refusals
            refusals += [f"round {number}, {problem}" for problem in problems]
        return None, self._max_rounds, refusals

    def _names(self) -> list[str]:
        """The labels of every dimension, purpose and rule of the ontology."""
        graph = self._ontology.graph
        subjects = {
            *graph.objects(None, DG.measuresDimension),
            *graph.subjects(DG.requiresConstraint),
            *graph.subjects(DG.constraintType),
        }
        return sorted({str(label) for s in subjects for label in graph.objects(s, RDFS.label)})
