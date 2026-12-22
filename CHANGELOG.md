# Changelog

This project follows [semantic versioning](https://semver.org). The ontology has its own version.

## Unreleased

### Fixed

- The demo script runs inside the API container again: `httpx` and `python-dotenv` are now installed in the API
  image, and a test checks that every package the script imports is declared there.
- **Assessments page:** a new assessment is selected as soon as it is ready. Before, the browser kept showing the
  earlier one.
- **Upload box:** it now shows the real limit of 50 MB per file instead of 200 MB.
- **Mapping page:** a mapping without proposal details, for example one saved by the demo script, is shown as a table
  of files, columns, meanings and links instead of `{...}`.

### Changed

- **Links between files** get their direction from the data: the file whose values repeat points to the file
  where they are unique. No link points to a column that itself points to another file.
- **One-to-one links** (both columns unique) get their direction from the ontology, and both columns are marked
  "needs review" with a reason that is shown on the mapping page.
- **A link is only as certain as the main classes of its two files**: when another main class came close, the link
  is marked for review.
- The minimum score of a column match is 0.15 instead of 0.10.
- The matching results in [docs/evaluation.md](docs/evaluation.md) were measured again.

## 1.0.0 – 2026-12-20

First release, with ontology 0.6.0.

### Added

- **Ontology** built on schema.org and the W3C Data Quality Vocabulary, with twelve quality constraints and
  two fitness-for-use profiles.
- **Validation:** constraints are compiled to SHACL; CSV files become a knowledge graph; every violation names its
  rule, quality dimension, file and row.
- **Assessment:** scores per dimension, PASS, WARN, FAIL or NOT ASSESSABLE per purpose, an HTML report, and
  exports as JSON, CSV and DQV.
- **Column matching** with embeddings and an optional language model (Gemini or Qwen), checked by the ontology
  and confirmed by a person. Files with one row per order line are supported.
- **Ontology changes** proposed by a language model, verified by seven checks and approved by a curator, with
  versions, comparison and rollback.
- **Plain-language summaries** in which every sentence is checked against the report.
- **Web interface** for datasets, mappings, assessments, the ontology and users.
- **Security:** four roles, one access matrix, bcrypt password hashes and signed tokens.
- Docker Compose start, demo content (`scripts/demo_seed.py`) and an evaluation on two public datasets
  ([docs/evaluation.md](docs/evaluation.md)).

### Performance

- Validation no longer copies the graph, which saves about a third of the memory on large files.

### Known limits

- The proposed links between files can be wrong when two files look like keys of each other.
- See the limits in [docs/evaluation.md](docs/evaluation.md) and [docs/security.md](docs/security.md).
