"""Runs the HermiT OWL reasoner on an RDF graph.

Run ``python -m dataguard.services.reasoner`` to check the DataGuard ontology.
"""

import shutil
import sys
from io import BytesIO

import owlready2
from rdflib import OWL, RDF, Graph, URIRef

from dataguard.config import load_settings
from dataguard.domain.reasoning import ReasoningResult
from dataguard.services.ontology_service import OntologyService

WORKING_IRI = "http://dataguard.local/reasoning#"


class JavaNotFoundError(RuntimeError):
    """HermiT is a Java program, so it cannot run without Java."""


def java_is_available() -> bool:
    """Tell whether the ``java`` command exists."""
    return shutil.which("java") is not None


def run_hermit(graph: Graph) -> ReasoningResult:
    """Check the consistency of ``graph`` and classify its individuals."""
    if not java_is_available():
        raise JavaNotFoundError("HermiT needs Java. Install it and add it to the PATH.")

    world = _load_into_owlready(graph)
    try:
        owlready2.sync_reasoner_hermit(world, debug=0)
    except owlready2.OwlReadyInconsistentOntologyError:
        return ReasoningResult(is_consistent=False)

    # Owlready2 also lists owl:Nothing, which is empty by definition and not an error.
    unsatisfiable = set(world.inconsistent_classes()) - {owlready2.Nothing}
    return ReasoningResult(
        is_consistent=True,
        unsatisfiable_classes={cls.iri for cls in unsatisfiable},
        inferred_types=_read_types(world, graph),
    )


def _load_into_owlready(graph: Graph) -> owlready2.World:
    """Copy the graph into a new Owlready2 world, using N-Triples as the common format."""
    triples = _without_ontology_headers(graph).serialize(format="nt", encoding="utf-8")
    world = owlready2.World()
    world.get_ontology(WORKING_IRI).load(fileobj=BytesIO(triples))
    return world


def _without_ontology_headers(graph: Graph) -> Graph:
    """Copy the graph without the ``owl:Ontology`` descriptions.

    The files are already merged, so ``owl:imports`` must not trigger a download.
    """
    copy = Graph()
    copy += graph
    for header in graph.subjects(RDF.type, OWL.Ontology):
        copy.remove((header, None, None))
    return copy


def _read_types(world: owlready2.World, graph: Graph) -> dict[str, set[str]]:
    """Read the classes of every individual after reasoning, including parent classes."""
    types = {}
    for subject in set(graph.subjects(RDF.type)):
        entity = world[str(subject)] if isinstance(subject, URIRef) else None
        if isinstance(entity, owlready2.Thing):
            classes = entity.INDIRECT_is_a
            types[entity.iri] = {c.iri for c in classes if isinstance(c, owlready2.ThingClass)}
    return types


def main() -> int:
    """Check the ontology and return 0 when it is valid, 1 when it is not."""
    service = OntologyService(load_settings().ontology_dir)
    result = run_hermit(service.graph)
    print(f"Ontology {service.version}: consistent = {result.is_consistent}")
    for class_iri in sorted(result.unsatisfiable_classes):
        print(f"Unsatisfiable class: {class_iri}")
    return 0 if result.is_valid else 1


if __name__ == "__main__":
    sys.exit(main())
