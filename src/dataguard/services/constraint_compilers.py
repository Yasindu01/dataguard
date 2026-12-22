"""One compiler per constraint type.

Design patterns:

- Strategy: every ``ConstraintCompiler`` subclass knows how to write one constraint type in SHACL.
- Registry: ``@register`` stores an instance of the class under its constraint type.
- Factory: ``get_compiler`` returns the right compiler for a constraint type.

To support a new constraint type, add one class with ``@register``. Nothing else changes.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, URIRef
from rdflib.term import Node

from dataguard.services.constraints import ConstraintError, QualityConstraint
from dataguard.services.namespaces import DG, SCHEMA, SH, local_name


class ConstraintCompiler(ABC):
    """Strategy interface: writes the target and the rule of a constraint on a SHACL shape."""

    def add_target(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Say which individuals are checked: a class, perhaps without an excepted class."""
        if constraint.except_class is None:
            shapes.add((shape, SH.targetClass, constraint.on_class))
        else:
            add_sparql_target(shapes, shape, constraint)

    @abstractmethod
    def add_rule(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Add the triples that express the rule to ``shapes``."""


_REGISTRY: dict[URIRef, ConstraintCompiler] = {}


def register(
    constraint_type: URIRef,
) -> Callable[[type[ConstraintCompiler]], type[ConstraintCompiler]]:
    """Class decorator that registers a compiler for ``constraint_type``."""

    def add_to_registry(compiler_class: type[ConstraintCompiler]) -> type[ConstraintCompiler]:
        _REGISTRY[constraint_type] = compiler_class()
        return compiler_class

    return add_to_registry


def get_compiler(constraint_type: URIRef) -> ConstraintCompiler:
    """Return the compiler for a constraint type."""
    if constraint_type not in _REGISTRY:
        raise ConstraintError(f"No compiler for constraint type {local_name(constraint_type)}")
    return _REGISTRY[constraint_type]


# --- Types that SHACL can express directly ---


class PropertyCompiler(ConstraintCompiler):
    """Base class for rules that are one SHACL parameter, such as ``sh:minCount 1``."""

    parameter: URIRef

    def add_rule(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Write the path and the SHACL parameter with the value of the constraint."""
        shapes.add((shape, RDF.type, SH.PropertyShape))
        shapes.add((shape, SH.path, required_property(constraint)))
        shapes.add((shape, self.parameter, self.parameter_value(constraint)))

    def parameter_value(self, constraint: QualityConstraint) -> Literal | URIRef:
        """Return the value to write after the SHACL parameter."""
        return required_value(constraint)


@register(DG.MinCount)
class MinCountCompiler(PropertyCompiler):
    """At least this number of values."""

    parameter = SH.minCount


class MaxValuesCompiler(PropertyCompiler):
    """At most this number of values. Used by ``MaxCountCompiler``."""

    parameter = SH.maxCount


@register(DG.Datatype)
class DatatypeCompiler(PropertyCompiler):
    """Every value has this datatype and is valid."""

    parameter = SH.datatype

    def parameter_value(self, constraint: QualityConstraint) -> URIRef:
        """The ontology stores the datatype as text, but SHACL needs an IRI."""
        return URIRef(str(required_value(constraint)))


@register(DG.MinExclusive)
class MinExclusiveCompiler(PropertyCompiler):
    """Every value is greater than the limit."""

    parameter = SH.minExclusive


@register(DG.MinInclusive)
class MinInclusiveCompiler(PropertyCompiler):
    """Every value is greater than or equal to the limit."""

    parameter = SH.minInclusive


@register(DG.Pattern)
class PatternCompiler(PropertyCompiler):
    """Every value matches the regular expression."""

    parameter = SH.pattern


# --- Types that need a SPARQL query ---


@dataclass(frozen=True)
class Condition:
    """The part of a query that finds a violation of ``$this`` and its ``?value``."""

    pattern: str
    group: str = ""


class SparqlCompiler(ConstraintCompiler):
    """Base class for rules that SHACL can only express with a query.

    SHACL runs the query of a rule again for every checked individual, which is slow for
    thousands of rows. So the same condition is also used in the target: one query over the
    whole graph finds the individuals with a violation, and the rule runs only for them.
    """

    @abstractmethod
    def condition(self, constraint: QualityConstraint, ontology: Graph) -> Condition:
        """Return the condition that is true when the constraint is broken."""

    def add_target(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Select the individuals of the class that break the constraint."""
        add_sparql_target(shapes, shape, constraint, self.condition(constraint, ontology))

    def add_rule(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Write the rule. Every row returned by the query is one violation."""
        condition = self.condition(constraint, ontology)
        query = f"""
SELECT DISTINCT $this ?value WHERE {{
    {condition.pattern}
}} {condition.group}
"""
        query_node = URIRef(f"{shape}-query")
        shapes.add((shape, RDF.type, SH.NodeShape))
        shapes.add((shape, SH.sparql, query_node))
        shapes.add((query_node, RDF.type, SH.SPARQLConstraint))
        shapes.add((query_node, SH.select, Literal(query)))


class SharedValueCompiler(SparqlCompiler):
    """A value is shared by too many individuals."""

    def condition(self, constraint: QualityConstraint, ontology: Graph) -> Condition:
        """Count the individuals of the class that have the same value as ``$this``."""
        prop = required_property(constraint).n3()
        return Condition(
            pattern=f"""$this {prop} ?value .
    ?other {prop} ?value .
    FILTER EXISTS {{ {is_a("?other", constraint.on_class)} }}""",
            group=f"""GROUP BY $this ?value
HAVING (COUNT(DISTINCT ?other) > {required_value(constraint)})""",
        )


@register(DG.MaxCount)
class MaxCountCompiler(ConstraintCompiler):
    """At most this number of values, or of individuals that share a value."""

    def add_target(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Let the chosen variant write the target."""
        self._variant(constraint).add_target(shapes, shape, constraint, ontology)

    def add_rule(
        self, shapes: Graph, shape: URIRef, constraint: QualityConstraint, ontology: Graph
    ) -> None:
        """Let the chosen variant write the rule."""
        self._variant(constraint).add_rule(shapes, shape, constraint, ontology)

    def _variant(self, constraint: QualityConstraint) -> ConstraintCompiler:
        """Choose how to count: the values of an individual, or the users of a value."""
        return SharedValueCompiler() if constraint.per_value else MaxValuesCompiler()


@register(DG.NotBefore)
class NotBeforeCompiler(SparqlCompiler):
    """A date is not earlier than another date, which may belong to a linked individual."""

    def condition(self, constraint: QualityConstraint, ontology: Graph) -> Condition:
        """Compare the two dates.

        The conversion to ``xsd:dateTime`` fails for text that is not a date. Such values
        are left out here, because they are the subject of Datatype constraints.
        """
        if constraint.compared_with is None:
            raise ConstraintError(f"{constraint.id} has no dg:comparedWith")
        date_time = XSD.dateTime.n3()
        path = path_to_compared_value(constraint.on_class, constraint.compared_with, ontology)
        return Condition(
            f"""$this {required_property(constraint).n3()} ?value .
    {path}
    FILTER ({date_time}(?value) < {date_time}(?compared))"""
        )


@register(DG.FlagInstances)
class FlagInstancesCompiler(SparqlCompiler):
    """Every individual of the class is reported."""

    def condition(self, constraint: QualityConstraint, ontology: Graph) -> Condition:
        """Always true. The value is added when the individual has one."""
        return Condition(
            f"""$this a ?type .
    OPTIONAL {{ $this {required_property(constraint).n3()} ?value }}"""
        )


# --- Helpers ---


def is_a(variable: str, class_iri: URIRef) -> str:
    """Return the SPARQL pattern "``variable`` belongs to the class or to a subclass"."""
    return f"{variable} a/{RDFS.subClassOf.n3()}* {class_iri.n3()} ."


def add_sparql_target(
    shapes: Graph, shape: URIRef, constraint: QualityConstraint, condition: Condition | None = None
) -> None:
    """Choose the checked individuals with a query instead of ``sh:targetClass``."""
    condition = condition or Condition("")
    exception = ""
    if constraint.except_class is not None:
        exception = f"FILTER NOT EXISTS {{ {is_a('$this', constraint.except_class)} }}"
    query = f"""
SELECT DISTINCT $this WHERE {{
    {is_a("$this", constraint.on_class)}
    {exception}
    {condition.pattern}
}} {condition.group}
"""
    target = URIRef(f"{shape}-target")
    shapes.add((shape, SH.target, target))
    shapes.add((target, RDF.type, SH.SPARQLTarget))
    shapes.add((target, SH.select, Literal(query)))


def required_property(constraint: QualityConstraint) -> URIRef:
    """Return the checked property, or explain that it is missing."""
    if constraint.on_property is None:
        raise ConstraintError(f"{constraint.id} has no dg:onProperty")
    return constraint.on_property


def required_value(constraint: QualityConstraint) -> Literal:
    """Return the value of the constraint, or explain that it is missing."""
    if constraint.value is None:
        raise ConstraintError(f"{constraint.id} has no dg:value")
    return constraint.value


def path_to_compared_value(on_class: URIRef, compared_with: URIRef, ontology: Graph) -> str:
    """Return the SPARQL lines that lead from ``$this`` to ``?compared``.

    If the second property belongs to another class, the ontology tells which object
    property links the two classes, and in which direction.
    """
    own_classes = set(ontology.transitive_objects(on_class, RDFS.subClassOf))
    owners = _domain(ontology, compared_with)
    if owners & own_classes:
        return f"$this {compared_with.n3()} ?compared ."

    paths = []
    for link in sorted(str(iri) for iri in ontology.subjects(RDF.type, OWL.ObjectProperty)):
        prop = URIRef(link)
        domain, range_ = _domain(ontology, prop), _range(ontology, prop)
        if domain & owners and range_ & own_classes:
            paths.append(f"?linked {prop.n3()} $this .")
        if domain & own_classes and range_ & owners:
            paths.append(f"$this {prop.n3()} ?linked .")
    if len(paths) != 1:
        raise ConstraintError(
            f"Expected one link between {local_name(on_class)} and the class of "
            f"{local_name(compared_with)}, found {len(paths)}"
        )
    return f"{paths[0]}\n    ?linked {compared_with.n3()} ?compared ."


def _domain(ontology: Graph, prop: URIRef) -> set[Node]:
    return {*ontology.objects(prop, SCHEMA.domainIncludes), *ontology.objects(prop, RDFS.domain)}


def _range(ontology: Graph, prop: URIRef) -> set[Node]:
    return {*ontology.objects(prop, SCHEMA.rangeIncludes), *ontology.objects(prop, RDFS.range)}
