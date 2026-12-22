"""The ontology refinement service: starts proposals and records the curator's decisions.

There are two triggers:

- a curator writes a competency question in plain English (with an optional note);
- a column that stayed unmapped after the column matching is sent to the loop with
  "propose a property for this column". This links the matching and the refinement.

Publishing is done by the version service, and only for an approved change.
"""

from datetime import UTC, datetime
from uuid import uuid4

from dataguard.adapters.llm.prompt_builder import ColumnSample
from dataguard.domain.mapping import DatasetMapping, FileMapping
from dataguard.domain.ontology_change import (
    COLUMN_TRIGGER,
    PUBLISHED,
    QUESTION_TRIGGER,
    OntologyChange,
)
from dataguard.repositories.ontology_change_repository import OntologyChangeRepository
from dataguard.services.lifting import Tables
from dataguard.services.matching.columns import MAX_VALUES
from dataguard.services.matching.ontology_terms import words
from dataguard.services.ontology_service import OntologyService
from dataguard.services.refinement.loop import RefinementLoop
from dataguard.services.refinement.prompt import Request
from dataguard.services.versions import VersionService


class ChangeNotFoundError(LookupError):
    """No ontology change has this id."""


class ColumnNotUnmappedError(ValueError):
    """The column does not exist, or the mapping already uses it."""


class RefinementService:
    """Runs the loop for new requests and moves changes through their life cycle."""

    def __init__(
        self,
        ontology: OntologyService,
        repository: OntologyChangeRepository,
        loop: RefinementLoop,
        versions: VersionService,
    ) -> None:
        """Keep the parts the service needs."""
        self._ontology = ontology
        self._repository = repository
        self._loop = loop
        self._versions = versions

    def propose(self, question: str, note: str, user: str) -> OntologyChange:
        """Start a change from a competency question and run the loop."""
        return self._start(Request(question, note), QUESTION_TRIGGER, user)

    def propose_for_column(
        self,
        tables: Tables,
        mapping: DatasetMapping,
        file: str,
        column: str,
        note: str,
        user: str,
    ) -> OntologyChange:
        """Start a change for a column that the mapping does not use."""
        if file not in tables or column not in tables[file].columns:
            raise ColumnNotUnmappedError(f"There is no column '{column}' in file '{file}'")
        file_mapping = next((f for f in mapping.files if f.file == file), None)
        if file_mapping is not None and column in mapped_columns(file_mapping):
            raise ColumnNotUnmappedError(f"Column '{column}' of '{file}' is already mapped")
        entity = "records"
        if file_mapping is not None and file_mapping.entities:
            entity = words(file_mapping.entities[0].target_class.split(":")[-1]) + "s"
        question = (
            f"Propose a property for the unmapped column '{column}' of the file '{file}', "
            f"so that the ontology can answer: which {entity} have a {words(column)}?"
        )
        values = [str(v) for v in tables[file][column] if v][:MAX_VALUES]
        return self._start(
            Request(question, note, ColumnSample(column, values)), COLUMN_TRIGGER, user
        )

    def list_changes(self) -> list[OntologyChange]:
        """All changes, the newest first."""
        return self._repository.list_all()

    def get(self, change_id: str) -> OntologyChange:
        """One change, or ``ChangeNotFoundError``."""
        change = self._repository.get(change_id)
        if change is None:
            raise ChangeNotFoundError(f"No ontology change with id '{change_id}'")
        return change

    def approve(self, change_id: str, curator: str) -> OntologyChange:
        """Record the curator's approval. Only a verified change can be approved."""
        change = self.get(change_id)
        change.approve(curator, datetime.now(UTC))
        self._repository.save(change)
        return change

    def reject(self, change_id: str, curator: str, reason: str) -> OntologyChange:
        """Record the curator's rejection, with the reason."""
        change = self.get(change_id)
        change.reject([f"rejected by {curator}: {reason or 'no reason given'}"])
        self._repository.save(change)
        return change

    def publish(self, change_id: str, curator: str) -> OntologyChange:
        """Publish an approved change as a new ontology version.

        The checks run again on the ontology that is active now. When they fail, the change
        is rejected and the ontology does not change.
        """
        change = self.get(change_id)
        change.state.move_to(PUBLISHED)  # refuses anything but an approved change
        if change.proposal is None:
            raise ValueError("An approved change always has a proposal")
        problems = self._versions.problems_with_addition(change.proposal.turtle)
        if problems:
            change.reject([f"refused at publishing: {p}" for p in problems])
            self._repository.save(change)
            return change
        version = self._versions.publish_addition(
            change.proposal.turtle, curator, f"Change {change.id}: {change.question}"
        )
        change.move_to(PUBLISHED)
        change.published_version = version.number
        self._repository.save(change)
        return change

    def _start(self, request: Request, trigger: str, user: str) -> OntologyChange:
        """Save the new change, run the loop, and save the result."""
        change = OntologyChange(
            id=uuid4().hex,
            question=request.question,
            note=request.note,
            trigger=trigger,
            created_by=user,
            created_at=datetime.now(UTC),
        )
        self._repository.save(change)
        self._loop.run(change, request, self._ontology)
        self._repository.save(change)
        return change


def mapped_columns(file_mapping: FileMapping) -> set[str]:
    """Every column that a file mapping uses, in any role."""
    columns = set()
    for entity in file_mapping.entities:
        if entity.key_column:
            columns.add(entity.key_column)
        columns |= {p.column for p in entity.properties}
        columns |= {k.column for k in entity.foreign_keys}
        columns |= {v.column for v in entity.value_classes}
    return columns
