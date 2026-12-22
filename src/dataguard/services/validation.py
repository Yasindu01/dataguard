"""Validates a dataset: lift, infer, run SHACL, and describe every violation.

Design pattern: Pipe and filter. Each step takes the result of the step before.
"""

import pyshacl
from rdflib import RDF, Graph, URIRef
from rdflib.term import Node

from dataguard.domain.mapping import DatasetMapping
from dataguard.domain.validation import ValidationResult, Violation
from dataguard.services.constraints import QualityConstraint, read_constraints
from dataguard.services.inference import infer
from dataguard.services.lifting import LiftingResult, Tables, lift
from dataguard.services.mapping_check import check_mapping
from dataguard.services.namespaces import DG, SH, local_name
from dataguard.services.ontology_service import OntologyService
from dataguard.services.shacl_compiler import compile_shapes


class ValidationService:
    """Checks datasets against the constraints of one ontology."""

    def __init__(self, ontology: OntologyService) -> None:
        """Compile the shapes once, and again each time the active ontology changes."""
        self._ontology = ontology
        self._compile()
        ontology.subscribe(self._compile)

    def _compile(self) -> None:
        """Compile the SHACL shapes of the active ontology."""
        self._shapes = compile_shapes(self._ontology.graph)
        self._constraints = {c.iri: c for c in read_constraints(self._ontology.graph)}

    @property
    def shapes(self) -> Graph:
        """The SHACL shapes compiled from the active ontology."""
        return self._shapes

    def validate(self, tables: Tables, mapping: DatasetMapping) -> ValidationResult:
        """Return every violation, sorted by file, row and constraint."""
        lifted = self.lift(tables, mapping)
        self.infer(lifted.graph)
        return ValidationResult(self.check(lifted.graph), lifted.unresolved_links)

    def lift(self, tables: Tables, mapping: DatasetMapping) -> LiftingResult:
        """Check the mapping against the files and the ontology, then build the graph."""
        columns = {file: list(table.columns) for file, table in tables.items()}
        check_mapping(mapping, columns, self._ontology.graph)
        return lift(tables, mapping)

    def infer(self, data: Graph) -> None:
        """Add the inferred facts to the graph."""
        infer(data, self._ontology)

    def check(self, data: Graph) -> list[Violation]:
        """Run the shapes on the graph and describe every violation."""
        report = self._run_shacl(data)
        violations = [
            self._read_violation(report, result, data)
            for result in report.subjects(RDF.type, SH.ValidationResult)
        ]
        violations.sort(key=lambda v: (v.source_file, v.source_row, v.constraint_id))
        return violations

    def _run_shacl(self, data: Graph) -> Graph:
        """Run pySHACL. The ontology is added so that SHACL knows the subclasses.

        It is added to the data graph itself and removed again afterwards, because a copy of
        a large data graph would need twice the memory. ``advanced`` switches on SPARQL
        targets, which are used for excepted classes.
        """
        added = [triple for triple in self._ontology.graph if triple not in data]
        for triple in added:
            data.add(triple)
        try:
            _, report, _ = pyshacl.validate(
                data, shacl_graph=self._shapes, advanced=True, inplace=True
            )
        finally:
            for triple in added:
                data.remove(triple)
        if not isinstance(report, Graph):
            raise RuntimeError(f"SHACL validation failed: {report}")
        return report

    def _read_violation(self, report: Graph, result: Node, data: Graph) -> Violation:
        """Follow the links: result → shape → constraint → dimension, and node → row."""
        constraint = self._constraint_of(report.value(result, SH.sourceShape))
        focus_node = report.value(result, SH.focusNode)
        value = report.value(result, SH.value)
        return Violation(
            constraint_id=constraint.id,
            severity=local_name(constraint.severity),
            dimension=local_name(constraint.dimension),
            focus_node=str(focus_node),
            source_file=str(data.value(focus_node, DG.sourceFile)),
            source_row=int(str(data.value(focus_node, DG.sourceRow))),
            value=None if value is None else str(value),
            message=str(report.value(result, SH.resultMessage)),
        )

    def _constraint_of(self, shape: Node | None) -> QualityConstraint:
        """Return the constraint that a shape was compiled from."""
        return next(
            self._constraints[iri]
            for iri in self._shapes.objects(shape, DG.fromConstraint)
            if isinstance(iri, URIRef)
        )
