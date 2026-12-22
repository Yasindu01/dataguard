"""Loads the DataGuard ontology and answers questions about it.

The ontology has three files. ``schema_subset.ttl`` and ``dqv_subset.ttl`` never change at run
time. ``dataguard.ttl`` is the extension: the files in the repository are the base version,
and a curator can make a newer (or older) version active while the API runs.

Design pattern: Observer. Services that read facts from the ontology once (such as the
compiled SHACL shapes) subscribe with ``subscribe`` and are told when the active extension
changes, so that they read the facts again.
"""

from collections.abc import Callable
from pathlib import Path

from rdflib import OWL, Graph, URIRef

from dataguard.services.competency_questions import answer, check_competency_questions

ONTOLOGY_IRI = URIRef("https://github.com/Yasindu01/dataguard/ontology")
SUPPORTING_FILES = ("schema_subset.ttl", "dqv_subset.ttl")
EXTENSION_FILE = "dataguard.ttl"
ONTOLOGY_FILES = (*SUPPORTING_FILES, EXTENSION_FILE)

Listener = Callable[[], None]


def version_of(extension: Graph) -> str:
    """The ``owl:versionInfo`` of a DataGuard extension graph."""
    version = extension.value(ONTOLOGY_IRI, OWL.versionInfo)
    if version is None:
        raise ValueError("dataguard.ttl has no owl:versionInfo")
    return str(version)


class OntologyService:
    """Gives access to the three ontology files as one RDF graph."""

    def __init__(self, ontology_dir: Path) -> None:
        """Load the ontology files found in ``ontology_dir``."""
        self._ontology_dir = ontology_dir
        self._supporting = self._load(SUPPORTING_FILES)
        self._extension = self._load((EXTENSION_FILE,))
        self._graph = self._supporting + self._extension
        self._listeners: list[Listener] = []

    def _load(self, file_names: tuple[str, ...]) -> Graph:
        """Parse files into one graph.

        rdflib does not follow ``owl:imports``, so the files are loaded one by one.
        """
        graph = Graph()
        for file_name in file_names:
            graph.parse(self._ontology_dir / file_name, format="turtle")
        return graph

    @property
    def ontology_dir(self) -> Path:
        """The folder with the base ontology, the competency questions and the rules."""
        return self._ontology_dir

    @property
    def graph(self) -> Graph:
        """The merged ontology graph (supporting files plus the active extension)."""
        return self._graph

    @property
    def extension(self) -> Graph:
        """The active DataGuard extension alone (the content of ``dataguard.ttl``)."""
        return self._extension

    @property
    def version(self) -> str:
        """The ``owl:versionInfo`` of the active DataGuard extension."""
        return version_of(self._extension)

    def base_extension_text(self) -> str:
        """The text of ``dataguard.ttl`` in the repository: the base version."""
        return (self._ontology_dir / EXTENSION_FILE).read_text(encoding="utf-8")

    def with_extension(self, extension: Graph) -> Graph:
        """The full ontology that ``extension`` would give, without activating it."""
        return self._supporting + extension

    def activate(self, extension: Graph) -> None:
        """Make ``extension`` the active DataGuard extension and tell every subscriber."""
        self._extension = extension
        self._graph = self.with_extension(extension)
        for listener in self._listeners:
            listener()

    def subscribe(self, listener: Listener) -> None:
        """Call ``listener`` every time the active extension changes."""
        self._listeners.append(listener)

    def inference_rules(self) -> list[str]:
        """The SPARQL CONSTRUCT rules in the ``rules`` folder, in the order of their file names."""
        paths = sorted((self._ontology_dir / "rules").glob("*.rq"))
        return [path.read_text(encoding="utf-8") for path in paths]

    def answer_competency_question(self, question_id: str, data: Graph) -> set[str]:
        """Run the SPARQL file of a competency question (for example ``cq1``).

        The query sees the ontology and ``data`` together. The result is the set of
        IRIs in the first column.
        """
        query = (self._ontology_dir / "cq" / f"{question_id}.rq").read_text(encoding="utf-8")
        return answer(query, self._graph + data)

    def competency_problems(self, ontology: Graph | None = None) -> list[str]:
        """The competency questions that ``ontology`` (default: the active one) answers wrongly."""
        return check_competency_questions(self._ontology_dir, ontology or self._graph)
