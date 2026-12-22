"""Turns a validation into a full assessment, saved as a run.

Design pattern: Pipe and filter. Each stage reads what the stages before it produced:

    lift → infer → validate → dimensions → metrics → categorise → verdicts → DQV report

Every rule comes from the ontology: the dimension of a violation (``dg:measuresDimension``),
the classes a constraint checks (``dg:onClass``, ``dg:exceptClass``), the profiles and the
constraints they require (``dg:requiresConstraint``). Only the formulas are in code, in
``metrics``.

Design pattern: Observer. Each stage publishes a "started" and a "finished" event.
Design pattern: State. The run moves Created → Mapping → Validating → Completed (or Failed).
"""

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from rdflib import OWL, RDF, RDFS, Graph, URIRef

from dataguard.domain.assessment import (
    FAIL,
    NOT_ASSESSABLE,
    PASS,
    WARN,
    AssessmentSummary,
    BlockingConstraint,
    ConstraintResult,
    Coverage,
    DimensionScore,
    FitnessVerdict,
)
from dataguard.domain.dataset import MappingVersion
from dataguard.domain.run import MAPPING, VALIDATING, Run
from dataguard.domain.validation import UnresolvedLink, Violation
from dataguard.repositories.run_repository import RunRepository
from dataguard.services import metrics
from dataguard.services.constraints import QualityConstraint, read_constraints
from dataguard.services.dqv import build_dqv, check_dqv
from dataguard.services.events import FAILED, FINISHED, STARTED, EventBus
from dataguard.services.lifting import Tables
from dataguard.services.matching.ontology_terms import LIFTING_PROPERTIES, OntologyTerms
from dataguard.services.namespaces import DG, local_name, short_name
from dataguard.services.ontology_service import OntologyService
from dataguard.services.validation import ValidationService

DQV_DIMENSION = URIRef("http://www.w3.org/ns/dqv#Dimension")


class RunNotFoundError(LookupError):
    """There is no run with this id."""


class NotRunOwnerError(PermissionError):
    """Only the user who started a run may delete it."""


@dataclass
class _Work:
    """What the stages pass to each other."""

    run_id: str
    dataset_id: str
    tables: Tables
    mapping: MappingVersion
    graph: Graph = field(default_factory=Graph)
    unresolved_links: list[UnresolvedLink] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)
    violations_by_dimension: dict[str, int] = field(default_factory=dict)
    constraints: list[ConstraintResult] = field(default_factory=list)
    dimensions: list[DimensionScore] = field(default_factory=list)
    overall: float | None = None
    coverage: Coverage | None = None
    verdicts: list[FitnessVerdict] = field(default_factory=list)
    dqv: Graph | None = None


class AssessmentService:
    """Runs assessments and keeps their results."""

    def __init__(
        self,
        ontology: OntologyService,
        validation: ValidationService,
        runs: RunRepository,
        events: EventBus,
        weights: Mapping[str, float],
    ) -> None:
        """Read the constraints, dimensions and profiles from the ontology.

        They are read again each time the active ontology changes (Observer).
        """
        self._ontology = ontology
        self._validation = validation
        self._runs = runs
        self._events = events
        self._weights = weights
        self._read_ontology()
        ontology.subscribe(self._read_ontology)
        self._stages: list[tuple[str, str, Callable[[_Work], None]]] = [
            ("lift", MAPPING, self._lift),
            ("infer", VALIDATING, self._infer),
            ("validate", VALIDATING, self._validate),
            ("dimensions", VALIDATING, self._map_dimensions),
            ("metrics", VALIDATING, self._compute_metrics),
            ("categorise", VALIDATING, self._categorise),
            ("verdicts", VALIDATING, self._decide_verdicts),
            ("dqv", VALIDATING, self._write_dqv),
        ]

    def _read_ontology(self) -> None:
        """Read the facts that every run needs from the active ontology."""
        self._graph = self._ontology.graph
        self._terms = OntologyTerms(self._graph)
        # C2 before C10: sort by the length of the name, then by the name.
        self._constraints = sorted(read_constraints(self._graph), key=lambda c: (len(c.id), c.id))

    def assess(
        self,
        dataset_id: str,
        tables: Tables,
        mapping: MappingVersion,
        user: str | None = None,
    ) -> Run:
        """Run every stage and save the run. A failure is saved too, then raised again.

        The run keeps the ontology version it was made with and the user who started it.
        """
        run = Run(
            uuid4().hex,
            dataset_id,
            mapping.version,
            created_at=datetime.now(UTC),
            ontology_version=self._ontology.version,
            created_by=user,
        )
        self._runs.add(run)
        work = _Work(run.id, dataset_id, tables, mapping)
        stage = ""
        try:
            for stage, state, step in self._stages:
                if run.status != state:
                    run.move_to(state)
                    self._runs.update(run)
                self._events.publish(run.id, stage, STARTED)
                step(work)
                self._events.publish(run.id, stage, FINISHED)
        except Exception as error:
            self._events.publish(run.id, stage, FAILED)
            run.fail(f"{stage}: {error}", datetime.now(UTC))
            self._runs.update(run)
            raise
        # Through JSON once, so the summary in memory is exactly what the database returns.
        summary = json.loads(json.dumps(asdict(self._summary(work))))
        dqv = work.dqv.serialize(format="turtle") if work.dqv is not None else ""
        run.complete(summary, dqv, datetime.now(UTC))
        self._runs.update(run)
        return run

    def list_runs(self) -> list[Run]:
        """All runs, the newest first."""
        return self._runs.list_all()

    def get_run(self, run_id: str) -> Run:
        """One run."""
        run = self._runs.get(run_id)
        if run is None:
            raise RunNotFoundError(f"There is no run '{run_id}'")
        return run

    def delete_run(self, run_id: str, user: str | None = None) -> None:
        """Delete one run. With ``user``, only a run that this user started."""
        run = self.get_run(run_id)
        if user is not None and run.created_by != user:
            raise NotRunOwnerError(f"Run '{run_id}' was started by another user")
        self._runs.delete(run.id)

    # --- Stages -------------------------------------------------------------------------

    def _lift(self, work: _Work) -> None:
        lifted = self._validation.lift(work.tables, work.mapping.mapping)
        work.graph = lifted.graph
        work.unresolved_links = lifted.unresolved_links

    def _infer(self, work: _Work) -> None:
        self._validation.infer(work.graph)

    def _validate(self, work: _Work) -> None:
        work.violations = self._validation.check(work.graph)

    def _map_dimensions(self, work: _Work) -> None:
        """Count the problems per dimension. Each violation already carries the dimension
        that the ontology gives its constraint (``dg:fromConstraint`` → ``dg:measuresDimension``).
        """
        work.violations_by_dimension = dict(Counter(v.dimension for v in work.violations))

    def _compute_metrics(self, work: _Work) -> None:
        """Pass rate of each constraint, then the score of each dimension and the overall score."""
        failing: dict[str, set[str]] = defaultdict(set)
        results: Counter[str] = Counter()
        for violation in work.violations:
            failing[violation.constraint_id].add(violation.focus_node)
            results[violation.constraint_id] += 1
        present = set(work.graph.predicates())

        for constraint in self._constraints:
            missing = tuple(
                short_name(p)
                for p in (constraint.on_property, constraint.compared_with)
                if p is not None and p not in present
            )
            checked = self._checked_individuals(constraint, work.graph)
            count = len(failing[constraint.id])
            rate = None if missing else metrics.pass_rate(count, checked)
            work.constraints.append(
                ConstraintResult(
                    constraint_id=constraint.id,
                    label=self._label(constraint.iri),
                    dimension=local_name(constraint.dimension),
                    severity=local_name(constraint.severity),
                    checked=checked,
                    failing=count,
                    results=results[constraint.id],
                    pass_rate=rate,
                    missing=missing,
                )
            )

        for dimension in self._dimensions():
            name = local_name(dimension)
            rates = {c.constraint_id: c.pass_rate for c in work.constraints if c.dimension == name}
            work.dimensions.append(
                DimensionScore(
                    dimension=name,
                    score=metrics.weighted_mean(rates, self._weights),
                    constraints=tuple(rates),
                    violations=work.violations_by_dimension.get(name, 0),
                )
            )
        work.overall = metrics.overall_score({d.dimension: d.score for d in work.dimensions})

    def _categorise(self, work: _Work) -> None:
        """Describe what the data contains, using only the ontology terms found in the graph."""
        types = set(work.graph.objects(None, RDF.type))
        classes = sorted(c for c in self._ontology_classes() if c in types)
        present = set(work.graph.predicates()) - LIFTING_PROPERTIES - {RDF.type}
        properties = sorted(
            p for p in present if isinstance(p, URIRef) and p in self._ontology_properties()
        )
        work.coverage = Coverage(
            classes=tuple(short_name(c) for c in classes),
            properties=tuple(short_name(p) for p in properties),
            description=self._describe_coverage(types, present),
        )

    def _decide_verdicts(self, work: _Work) -> None:
        """Give each fitness profile PASS, WARN, FAIL or NOT ASSESSABLE.

        - NOT ASSESSABLE: a required constraint checks a property that is not in the data;
        - FAIL: a required constraint has a result of severity Violation;
        - WARN: the required constraints have only warnings;
        - PASS: no required constraint has a result.
        """
        by_id = {c.constraint_id: c for c in work.constraints}
        for profile in self._profiles():
            names = [
                local_name(str(i)) for i in self._graph.objects(profile, DG.requiresConstraint)
            ]
            required = [
                by_id[name] for name in sorted(names, key=lambda n: (len(n), n)) if name in by_id
            ]
            missing = tuple(sorted({p for c in required for p in c.missing}))
            blocking = [
                BlockingConstraint(c.constraint_id, c.label, c.severity, c.results)
                for c in required
                if c.results > 0
            ]
            if missing:
                verdict, blocking = NOT_ASSESSABLE, []
            elif any(b.severity == "Violation" for b in blocking):
                verdict = FAIL
                blocking = [b for b in blocking if b.severity == "Violation"]
            elif blocking:
                verdict = WARN
            else:
                verdict = PASS
            work.verdicts.append(
                FitnessVerdict(
                    local_name(profile), self._label(profile), verdict, tuple(blocking), missing
                )
            )

    def _write_dqv(self, work: _Work) -> None:
        """Write the measurements in DQV and check them against their own shapes."""
        work.dqv = build_dqv(self._summary(work), work.run_id)
        check_dqv(work.dqv, self._graph)

    # --- Helpers ------------------------------------------------------------------------

    def _summary(self, work: _Work) -> AssessmentSummary:
        return AssessmentSummary(
            dataset_id=work.dataset_id,
            mapping_version=work.mapping.version,
            ontology_version=self._ontology.version,
            overall_score=work.overall,
            dimensions=tuple(work.dimensions),
            constraints=tuple(work.constraints),
            coverage=work.coverage or Coverage((), (), ""),
            verdicts=tuple(work.verdicts),
            violations=tuple(work.violations),
            unresolved_links=tuple(work.unresolved_links),
        )

    def _checked_individuals(self, constraint: QualityConstraint, data: Graph) -> int:
        """The number of individuals a constraint looks at.

        These are the individuals of ``dg:onClass`` and its subclasses, without those of
        ``dg:exceptClass``. A class that only flags problems (FlagInstances, such as
        DeliveryDelay) is checked against the individuals of its superclass: every delivery
        is checked, and the late ones fail.
        """
        classes = {constraint.on_class}
        if DG.FlagInstances in constraint.types:
            classes = {
                parent
                for parent in self._graph.objects(constraint.on_class, RDFS.subClassOf)
                if isinstance(parent, URIRef)
            } or classes
        individuals = self._individuals(classes, data)
        if constraint.except_class is not None:
            individuals -= self._individuals({constraint.except_class}, data)
        return len(individuals)

    def _individuals(self, classes: set[URIRef], data: Graph) -> set[str]:
        """The individuals of these classes or of any of their subclasses."""
        all_classes = set(classes)
        for class_iri in classes:
            all_classes |= {
                c
                for c in self._graph.transitive_subjects(RDFS.subClassOf, class_iri)
                if isinstance(c, URIRef)
            }
        return {
            str(individual)
            for class_iri in all_classes
            for individual in data.subjects(RDF.type, class_iri)
        }

    def _describe_coverage(self, types: set, present: set) -> str:
        """For example: "order data with customer, order delivery and ordered item; without
        seller". The main things are the classes that no relation in the data points to.
        """
        found = self._terms.entity_classes & types
        used = [r for r in self._terms.relations if r.iri in present and r.source in found]
        roots = sorted(c for c in found if not any(r.target == c for r in used))
        parts = []
        for root in roots:
            relations = self._terms.relations_from(root)
            with_ = sorted({r.label for r in relations if r.iri in present and r.target in found})
            without = sorted({r.label for r in relations if r.iri not in present} - set(with_))
            text = f"{self._terms.label(root)} data"
            if with_:
                text += f" with {_join(with_)} data"
            if without:
                text += f", without {_join(without)} data"
            parts.append(text)
        return "; ".join(parts) if parts else "no data of a known class"

    def _ontology_classes(self) -> set[URIRef]:
        return {c for c in self._graph.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)}

    def _ontology_properties(self) -> set[URIRef]:
        kinds = (OWL.DatatypeProperty, OWL.ObjectProperty)
        return {
            p
            for kind in kinds
            for p in self._graph.subjects(RDF.type, kind)
            if isinstance(p, URIRef)
        }

    def _dimensions(self) -> list[URIRef]:
        """The dimensions that at least one constraint measures, in a fixed order."""
        used = {c.dimension for c in self._constraints}
        return sorted(
            d
            for d in self._graph.subjects(RDF.type, DQV_DIMENSION)
            if isinstance(d, URIRef) and d in used
        )

    def _profiles(self) -> list[URIRef]:
        return sorted(
            p for p in self._graph.subjects(RDF.type, DG.FitnessProfile) if isinstance(p, URIRef)
        )

    def _label(self, iri: URIRef) -> str:
        return str(self._graph.value(iri, RDFS.label) or local_name(iri))


def _join(words: list[str]) -> str:
    """Join with commas and a final "and"."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
