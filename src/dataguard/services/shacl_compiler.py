"""Compiles the constraints of the ontology into SHACL shapes.

Run ``python -m dataguard.services.shacl_compiler`` to print the shapes.
"""

import sys

from rdflib import Graph, Literal, URIRef

from dataguard.config import load_settings
from dataguard.services.constraint_compilers import get_compiler
from dataguard.services.constraints import ConstraintError, QualityConstraint, read_constraints
from dataguard.services.namespaces import DG, SCHEMA, SH, SHAPES, local_name
from dataguard.services.ontology_service import OntologyService

SHACL_SEVERITY = {DG.Violation: SH.Violation, DG.Warning: SH.Warning}


def compile_shapes(ontology: Graph) -> Graph:
    """Create one SHACL shape for each type of each constraint.

    All nodes have a fixed name and there are no blank nodes, so the same ontology
    always gives exactly the same graph.
    """
    shapes = Graph()
    shapes.bind("dg", DG)
    shapes.bind("schema", SCHEMA)
    shapes.bind("sh", SH)
    shapes.bind("shapes", SHAPES)
    for constraint in read_constraints(ontology):
        for constraint_type in constraint.types:
            shape = SHAPES[f"{constraint.id}-{local_name(constraint_type)}"]
            _describe_shape(shapes, shape, constraint)
            compiler = get_compiler(constraint_type)
            compiler.add_target(shapes, shape, constraint, ontology)
            compiler.add_rule(shapes, shape, constraint, ontology)
    return shapes


def _describe_shape(shapes: Graph, shape: URIRef, constraint: QualityConstraint) -> None:
    """Add the link to the constraint, the severity and the message."""
    if constraint.severity not in SHACL_SEVERITY:
        raise ConstraintError(f"{constraint.id} has an unknown severity")
    shapes.add((shape, DG.fromConstraint, constraint.iri))
    shapes.add((shape, SH.severity, SHACL_SEVERITY[constraint.severity]))
    shapes.add((shape, SH.message, Literal(f"{constraint.id} is broken. Rule: {constraint.rule}")))


def main() -> int:
    """Print the shapes of the DataGuard ontology in Turtle."""
    ontology = OntologyService(load_settings().ontology_dir).graph
    print(compile_shapes(ontology).serialize(format="turtle"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
