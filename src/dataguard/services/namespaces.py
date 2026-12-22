"""RDF namespaces used by the services."""

from rdflib import Namespace

DG = Namespace("https://github.com/Yasindu01/dataguard/ontology#")
SCHEMA = Namespace("https://schema.org/")
SH = Namespace("http://www.w3.org/ns/shacl#")
SHAPES = Namespace("https://github.com/Yasindu01/dataguard/shapes#")

# Short names that can be used in a mapping file.
PREFIXES = {"dg": DG, "schema": SCHEMA}


def local_name(iri: str) -> str:
    """Return the last part of an IRI, for example ``C5`` for ``...ontology#C5``."""
    return iri.replace("#", "/").rsplit("/", maxsplit=1)[-1]


def short_name(iri: str) -> str:
    """Write an IRI with its prefix, for example ``schema:orderDate``.

    An IRI outside the known namespaces is returned unchanged.
    """
    for prefix, namespace in PREFIXES.items():
        if iri.startswith(str(namespace)):
            return f"{prefix}:{iri[len(str(namespace)) :]}"
    return iri
