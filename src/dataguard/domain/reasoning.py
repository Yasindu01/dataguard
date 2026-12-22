"""Result of a reasoning run."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ReasoningResult:
    """What the OWL reasoner found.

    ``inferred_types`` links the IRI of each individual to the IRIs of all its classes.
    When the ontology is inconsistent nothing can be inferred, so the other fields are empty.
    """

    is_consistent: bool
    unsatisfiable_classes: set[str] = field(default_factory=set)
    inferred_types: dict[str, set[str]] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        """True when there is no contradiction and every class can have individuals."""
        return self.is_consistent and not self.unsatisfiable_classes
