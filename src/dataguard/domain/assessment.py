"""The result of an assessment: scores, coverage and fitness verdicts."""

from dataclasses import dataclass

from dataguard.domain.validation import UnresolvedLink, Violation

# The name of a verdict, not a password: bandit check B105 is switched off for this line.
PASS = "PASS"  # nosec B105
WARN = "WARN"
FAIL = "FAIL"
NOT_ASSESSABLE = "NOT ASSESSABLE"


@dataclass(frozen=True)
class ConstraintResult:
    """How one constraint did on the data.

    ``checked`` counts the individuals that the constraint looks at, ``failing`` those with at
    least one problem, and ``results`` every problem found. ``pass_rate`` is ``None`` when the
    constraint could not be assessed (``missing`` then lists the properties not in the data).
    """

    constraint_id: str
    label: str
    dimension: str
    severity: str
    checked: int
    failing: int
    results: int
    pass_rate: float | None
    missing: tuple[str, ...]


@dataclass(frozen=True)
class DimensionScore:
    """The score of one quality dimension and the number of problems that belong to it."""

    dimension: str
    score: float | None
    constraints: tuple[str, ...]
    violations: int


@dataclass(frozen=True)
class Coverage:
    """What the data contains, described with ontology terms only."""

    classes: tuple[str, ...]
    properties: tuple[str, ...]
    description: str


@dataclass(frozen=True)
class BlockingConstraint:
    """A required constraint that stops a profile from passing."""

    constraint_id: str
    label: str
    severity: str
    count: int


@dataclass(frozen=True)
class FitnessVerdict:
    """Whether the data is fit for one purpose (``dg:FitnessProfile``)."""

    profile: str
    label: str
    verdict: str
    blocking: tuple[BlockingConstraint, ...]
    missing: tuple[str, ...]


@dataclass(frozen=True)
class AssessmentSummary:
    """Everything an assessment found. It is stored with the run as JSON."""

    dataset_id: str
    mapping_version: int
    ontology_version: str
    overall_score: float | None
    dimensions: tuple[DimensionScore, ...]
    constraints: tuple[ConstraintResult, ...]
    coverage: Coverage
    verdicts: tuple[FitnessVerdict, ...]
    violations: tuple[Violation, ...]
    unresolved_links: tuple[UnresolvedLink, ...]
