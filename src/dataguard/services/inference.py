"""Adds the facts that the constraints need and that the data does not state directly.

Two kinds of inference are used:

- OWL: an order item with ``dg:isReturn true`` is a ``dg:ReturnItem``.
- SPARQL rules from ``ontology/rules``, for what OWL cannot express, such as comparing dates.

OWL classification uses OWL-RL (``owlrl``) and not HermiT. Both find the same returns, but
the time of OWL-RL grows with the number of rows, while HermiT becomes too slow after a few
thousand. HermiT is still used to check the ontology itself.
"""

import owlrl
from rdflib import OWL, RDF, RDFS, Graph, Literal, URIRef

from dataguard.services.ontology_service import OntologyService


def infer(data: Graph, ontology: OntologyService) -> None:
    """Add the inferred classes to ``data``."""
    for individual, class_iri in infer_classes(data, ontology.graph):
        data.add((individual, RDF.type, class_iri))
    for rule in ontology.inference_rules():
        new_facts = data.query(rule).graph
        if new_facts is not None:
            data += new_facts


def infer_classes(data: Graph, ontology: Graph) -> list[tuple[URIRef, URIRef]]:
    """Return the new (individual, class) pairs found by OWL-RL."""
    facts = _facts_for_classification(data, ontology)
    individuals = set(facts.subjects())
    closure = ontology + facts
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(closure)

    ontology_classes = set(ontology.subjects(RDF.type, OWL.Class))
    return [
        (individual, class_iri)
        for individual in individuals
        for class_iri in closure.objects(individual, RDF.type)
        if class_iri in ontology_classes
        and isinstance(class_iri, URIRef)
        and isinstance(individual, URIRef)
        and (individual, RDF.type, class_iri) not in data
    ]


def _facts_for_classification(data: Graph, ontology: Graph) -> Graph:
    """Copy only the facts that can change the class of an individual.

    These are the values of properties used in a class definition (``owl:onProperty``) and the
    known classes of the same individuals. This keeps reasoning fast. A value that does not fit
    the range of its property is left out of the copy, because it would contradict the ontology.
    """
    facts = Graph()
    for prop in set(ontology.objects(None, OWL.onProperty)):
        ranges = set(ontology.objects(prop, RDFS.range))
        for individual, value in data.subject_objects(prop):
            if isinstance(value, Literal) and (
                value.ill_typed or (ranges and value.datatype not in ranges)
            ):
                continue
            facts.add((individual, prop, value))
            for class_iri in data.objects(individual, RDF.type):
                facts.add((individual, RDF.type, class_iri))
    return facts
