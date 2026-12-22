"""Ontology versions: publish, compare and roll back the DataGuard extension.

- The files in ``ontology/`` are the base version. It is saved as version 1 at the first
  start, and again as a new version when the repository brings a new ``owl:versionInfo``.
- Publishing adds an approved proposal to the active extension, increases
  ``owl:versionInfo``, saves the result as a new version and activates it.
- A rollback activates an older version again. It is a new event in the history; no version
  is ever deleted.

Before any version becomes active, the same checks as in the refinement loop run again:
HermiT consistency and the competency-question suite (and the constraints must still
compile). When one fails, the change is refused and the active version stays.
"""

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal
from rdflib.compare import graph_diff, to_isomorphic
from rdflib.namespace import SKOS
from rdflib.term import BNode, Node

from dataguard.domain.ontology_version import Activation, OntologyVersion, TermDiff, VersionDiff
from dataguard.repositories.ontology_version_repository import OntologyVersionRepository
from dataguard.services.constraints import ConstraintError
from dataguard.services.namespaces import short_name
from dataguard.services.ontology_service import ONTOLOGY_IRI, OntologyService, version_of
from dataguard.services.reasoner import JavaNotFoundError, run_hermit
from dataguard.services.refinement.prompt import turtle_prefixes
from dataguard.services.shacl_compiler import compile_shapes

SYSTEM = "system"
DIFF_PREFIXES = {"rdf": RDF, "rdfs": RDFS, "owl": OWL, "xsd": XSD, "skos": SKOS}


class VersionNotFoundError(LookupError):
    """No ontology version has this number."""


class VersionCheckError(ValueError):
    """The version cannot become active because a check fails."""

    def __init__(self, problems: list[str]) -> None:
        """Keep every problem; the message lists them all."""
        super().__init__("The ontology change is refused: " + "; ".join(problems))
        self.problems = problems


class VersionService:
    """Keeps the active ontology in step with the saved versions."""

    def __init__(self, ontology: OntologyService, repository: OntologyVersionRepository) -> None:
        """Keep the ontology service and the repository."""
        self._ontology = ontology
        self._repository = repository

    def start(self) -> OntologyVersion:
        """Activate the saved active version, or save the base version first.

        When the repository files have a new ``owl:versionInfo``, they become a new base
        version: older versions stay in the history but are no longer active.
        """
        base_text = self._ontology.base_extension_text()
        base_info = version_of(Graph().parse(data=base_text, format="turtle"))
        versions = self._repository.list_all()
        if base_info not in {v.version_info for v in versions}:
            message = "Base version from the repository files"
            version = self._repository.add(base_text, base_info, SYSTEM, message, None)
            self._repository.activate(version.number, SYSTEM, message)
        active = self._repository.active()
        if active is None:
            raise RuntimeError("No active ontology version")
        self._ontology.activate(self._graph_of(active.number))
        return active

    def list_versions(self) -> list[OntologyVersion]:
        """Every version, the newest first."""
        return self._repository.list_all()

    def history(self) -> list[Activation]:
        """Every activation event, the newest first."""
        return self._repository.history()

    def get(self, number: int) -> OntologyVersion:
        """One version, or ``VersionNotFoundError``."""
        version = self._repository.get(number)
        if version is None:
            raise VersionNotFoundError(f"No ontology version {number}")
        return version

    def turtle(self, number: int) -> str:
        """The Turtle of one version."""
        self.get(number)
        return self._repository.read_turtle(number)

    def problems_with(self, extension: Graph) -> list[str]:
        """The reasons why ``extension`` cannot become active (empty when it can)."""
        ontology = self._ontology.with_extension(extension)
        problems = []
        try:
            compile_shapes(ontology)
        except ConstraintError as error:
            problems.append(f"the constraints do not compile: {error}")
        try:
            result = run_hermit(ontology)
            if not result.is_consistent:
                problems.append("HermiT finds the ontology inconsistent")
            for class_iri in sorted(result.unsatisfiable_classes):
                problems.append(f"{short_name(class_iri)} can never have an individual")
        except JavaNotFoundError as error:
            problems.append(str(error))
        problems += self._ontology.competency_problems(ontology)
        return problems

    def problems_with_addition(self, turtle: str) -> list[str]:
        """The problems of the active extension plus ``turtle``."""
        return self.problems_with(self._with_addition(turtle))

    def publish_addition(self, turtle: str, author: str, message: str) -> OntologyVersion:
        """Save the active extension plus ``turtle`` as a new version and activate it.

        The caller has checked the addition with ``problems_with_addition``.
        """
        extension = self._with_addition(turtle)
        version_info = next_version_info([v.version_info for v in self._repository.list_all()])
        extension.set((ONTOLOGY_IRI, OWL.versionInfo, Literal(version_info)))
        active = self._repository.active()
        version = self._repository.add(
            extension.serialize(format="turtle"),
            version_info,
            author,
            message,
            None if active is None else active.number,
        )
        self._repository.activate(version.number, author, f"Published: {message}")
        self._ontology.activate(extension)
        return self.get(version.number)

    def activate(self, number: int, user: str) -> OntologyVersion:
        """Make an older (or newer) version active again, after checking it."""
        self.get(number)
        extension = self._graph_of(number)
        problems = self.problems_with(extension)
        if problems:
            raise VersionCheckError(problems)
        self._repository.activate(number, user, f"Version {number} activated")
        self._ontology.activate(extension)
        return self.get(number)

    def diff(self, from_number: int, to_number: int) -> VersionDiff:
        """The triples added and removed from one version to another, grouped by term."""
        self.get(from_number)
        self.get(to_number)
        before = to_isomorphic(self._graph_of(from_number))
        after = to_isomorphic(self._graph_of(to_number))
        _, removed, added = graph_diff(before, after)
        terms: dict[str, tuple[list[str], list[str]]] = {}
        for triples, index in ((added, 0), (removed, 1)):
            for subject, predicate, value in triples:
                term = _term_name(subject)
                terms.setdefault(term, ([], []))[index].append(f"{_show(predicate)} {_show(value)}")
        return VersionDiff(
            from_number,
            to_number,
            tuple(
                TermDiff(term, tuple(sorted(lines[0])), tuple(sorted(lines[1])))
                for term, lines in sorted(terms.items())
            ),
        )

    def _graph_of(self, number: int) -> Graph:
        return Graph().parse(data=self._repository.read_turtle(number), format="turtle")

    def _with_addition(self, turtle: str) -> Graph:
        """A copy of the active extension with the parsed addition."""
        extension = Graph()
        extension += self._ontology.extension
        extension.parse(data=turtle_prefixes() + turtle, format="turtle")
        return extension


def next_version_info(existing: list[str]) -> str:
    """Increase the last number of the highest version: ``0.6.0`` gives ``0.6.1``.

    The highest of all versions is used, so a version made after a rollback never repeats
    the number of a version that already exists.
    """
    numbers = [tuple(int(part) for part in v.split(".")) for v in existing if _is_numeric(v)]
    if not numbers:
        return "0.0.1"
    highest = list(max(numbers))
    highest[-1] += 1
    return ".".join(str(part) for part in highest)


def _is_numeric(version: str) -> bool:
    return all(part.isdigit() for part in version.split("."))


def _term_name(node: Node) -> str:
    """Blank nodes (such as OWL restrictions) are grouped together."""
    return "(blank node)" if isinstance(node, BNode) else _show(node)


def _show(node: Node) -> str:
    """Write a node the way it is written in Turtle, with the usual prefixes."""
    if isinstance(node, Literal):
        return node.n3()
    if isinstance(node, BNode):
        return "[]"
    for prefix, namespace in DIFF_PREFIXES.items():
        if str(node).startswith(str(namespace)):
            return f"{prefix}:{str(node)[len(str(namespace)) :]}"
    return short_name(str(node))
