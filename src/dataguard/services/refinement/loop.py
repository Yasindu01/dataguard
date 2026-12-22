"""Stage 4: the repair loop.

The model proposes; the checks decide. When a check fails, its messages are sent back to the
model with its previous answer, and it is asked for a corrected proposal. After
``max_rounds`` proposals (the first one included) that still fail, the change is rejected
with every reason of every round.
"""

from collections.abc import Sequence

from dataguard.adapters.embeddings.base import EmbeddingModel
from dataguard.adapters.llm.base import LLMClient, LLMUnavailableError
from dataguard.domain.ontology_change import VERIFIED, VERIFYING, OntologyChange, Round
from dataguard.services.ontology_service import OntologyService
from dataguard.services.refinement.checks import VerificationCheck, verify
from dataguard.services.refinement.context import build_context, next_constraint_name
from dataguard.services.refinement.prompt import ANSWER_SCHEMA, Request, build_prompt, read_answer


class RefinementLoop:
    """Asks the model for a proposal and repairs it until every check passes."""

    def __init__(
        self,
        llm: LLMClient,
        embeddings: EmbeddingModel,
        checks: Sequence[VerificationCheck],
        max_rounds: int,
        context_terms: int,
    ) -> None:
        """Keep the model, the checks and the limits."""
        self._llm = llm
        self._embeddings = embeddings
        self._checks = checks
        self._max_rounds = max_rounds
        self._context_terms = context_terms

    def run(self, change: OntologyChange, request: Request, ontology: OntologyService) -> None:
        """Run the rounds. The change ends Verified or Rejected, with every round kept."""
        change.move_to(VERIFYING)
        graph = ontology.graph
        terms = build_context(graph, request.text, self._embeddings, self._context_terms)
        next_constraint = next_constraint_name(graph)
        previous: Round | None = None
        for number in range(1, self._max_rounds + 1):
            prompt = build_prompt(request, terms, next_constraint, previous)
            current = self._round(number, prompt, ontology)
            change.rounds.append(current)
            if current.passed:
                change.move_to(VERIFIED)
                return
            previous = current
        reasons = [failure for r in change.rounds for failure in r.failures()]
        reasons.append(f"still failing after {self._max_rounds} round(s)")
        change.reject(reasons)

    def _round(self, number: int, prompt: str, ontology: OntologyService) -> Round:
        """Ask once and check the answer."""
        try:
            proposal = read_answer(self._llm.ask_json(prompt, ANSWER_SCHEMA))
        except LLMUnavailableError as error:
            return Round(number, None, error=f"no usable answer from the language model: {error}")
        checks = verify(proposal, ontology.graph, ontology.ontology_dir, self._checks)
        return Round(number, proposal, checks)
