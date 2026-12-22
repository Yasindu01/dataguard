"""Runs the matching pipeline and returns a proposed mapping.

Design pattern: Pipe and filter. Each stage takes the result of the stage before:

    columns → neural candidates → symbolic filters → assignment → proposal → value classes
    → mapping check

The LLM and the embeddings are reached only through their interfaces (``LLMClient`` and
``EmbeddingModel``), so the service does not know which provider is used.
"""

from collections.abc import Iterable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from rdflib import URIRef

from dataguard.adapters.embeddings.base import EmbeddingModel
from dataguard.adapters.llm.base import LLMClient
from dataguard.config import MatchingConfig
from dataguard.domain.mapping import DatasetMapping, FileMapping, ValueClass
from dataguard.domain.matching import (
    Check,
    ColumnChoice,
    ColumnProposal,
    FileProposal,
    LinkChoice,
    MappingProposal,
    ScoredCandidate,
)
from dataguard.services.lifting import Tables
from dataguard.services.mapping_check import check_mapping
from dataguard.services.matching.assignment import Assignment, Option, assign
from dataguard.services.matching.candidates import (
    Concept,
    NeuralScores,
    describe,
    score_candidates,
)
from dataguard.services.matching.choices import ChoiceRefusedError, Choices, is_concept
from dataguard.services.matching.columns import ColumnProfile, profile_columns
from dataguard.services.matching.filters import (
    LinkCandidate,
    RangeResult,
    ValueLink,
    check_range,
    check_structure,
    find_keys,
    find_links,
    find_value_links,
    one_to_one_reason,
    orient_links,
)
from dataguard.services.matching.ontology_terms import OntologyTerms
from dataguard.services.matching.proposal import build_file_mapping
from dataguard.services.matching.value_classes import suggest_value_classes
from dataguard.services.namespaces import short_name
from dataguard.services.ontology_service import OntologyService

ALTERNATIVES = 3
TIE_MARGIN = 0.01


@dataclass
class _FileState:
    """What is known about one file while the stages run.

    It belongs to one request. The service itself keeps nothing about a request, because
    several requests can run at the same time.
    """

    name: str
    rows: list[int]
    column_names: list[str]
    choices: Choices
    main_class: URIRef | None = None
    assignment: Assignment | None = None
    runner_up: URIRef | None = None
    class_confidence: float = 1.0
    """1 - (total of the second-best main class / total of the best): 0 for a tie."""


class MatchingService:
    """Proposes a mapping for the files of a dataset."""

    def __init__(
        self,
        ontology: OntologyService,
        embeddings: EmbeddingModel,
        llm: LLMClient,
        config: MatchingConfig,
    ) -> None:
        """Read the matching facts from the ontology, and again when it changes."""
        self._ontology = ontology
        self._read_terms()
        ontology.subscribe(self._read_terms)
        self._embeddings = embeddings
        self._llm = llm
        self._config = config

    def _read_terms(self) -> None:
        """Read the classes, properties and keys of the active ontology."""
        self._terms = OntologyTerms(self._ontology.graph)

    def propose(self, tables: Tables, choices: Iterable[ColumnChoice] = ()) -> MappingProposal:
        """Return a mapping proposal. It must be confirmed before it is used.

        ``choices`` are the decisions of a person about single columns. They go through the
        same checks; a choice that does not pass raises ``ChoiceRefusedError``.
        """
        columns = profile_columns(tables)
        decided = Choices(choices, columns)
        neural = score_candidates(columns, self._terms, self._embeddings, self._llm, self._config)
        ranges = _RangeCache(columns, self._config.range_threshold)
        files = [
            _FileState(
                name,
                [i for i, c in enumerate(columns) if c.file == name],
                [c.name for c in columns if c.file == name],
                decided,
            )
            for name in tables
        ]

        # A column that holds the key of another file points to it, if its values repeat
        # there more (many to one). A file that points to nothing is decided first. A file
        # cannot take the main class of a file it is linked to, and the ontology must relate
        # the two classes.
        keys = find_keys(columns, self._config.key_threshold)
        value_links = orient_links(
            find_value_links(columns, keys, self._config.link_threshold),
            self._config.unique_threshold,
        )
        points_to: dict[str, set[str]] = {f.name: set() for f in files}
        linked_to: dict[str, set[str]] = {f.name: set() for f in files}
        for link in value_links:
            if not link.one_to_one:
                points_to[link.column.file].add(link.key.file)
            linked_to[link.column.file].add(link.key.file)
            linked_to[link.key.file].add(link.column.file)
        main_classes: dict[str, URIRef] = {}
        for file in sorted(files, key=lambda f: len(points_to[f.name])):
            linked = {main_classes[g] for g in linked_to[file.name] if g in main_classes}
            self._choose_main_class(file, neural, ranges, linked)
            if file.main_class is not None:
                main_classes[file.name] = file.main_class

        # Links need the main classes of both files, so they come second.
        links = find_links(value_links, main_classes, self._terms)
        for file in files:
            if file.main_class is not None:
                options = self._options(file, file.main_class, neural, ranges)
                options += self._allowed(file, _link_options(file, columns, links))
                file.assignment = assign(len(file.rows), options, self._config.min_score)

        self._check_choices(files, neural, ranges)
        proposal = self._proposal(files, columns, neural, ranges, keys, main_classes)
        proposal = replace(proposal, choices=decided.all())
        proposal = _mark_one_to_one(proposal, value_links, links, main_classes, decided)
        proposal = self._add_value_classes(proposal, columns, main_classes)
        check_mapping(
            proposal.mapping,
            {name: list(table.columns) for name, table in tables.items()},
            self._ontology.graph,
        )
        return proposal

    def _choose_main_class(
        self,
        file: _FileState,
        neural: NeuralScores,
        ranges: "_RangeCache",
        linked: set[URIRef],
    ) -> None:
        """Try the entity classes as the main class and keep the best valid assignment.

        ``linked`` are the main classes of the files that this file is linked to. They are
        excluded, and a class that the ontology relates to all of them is preferred. Only if
        no such class fits the columns, any other class is tried.
        """
        candidates = self._terms.entity_classes - linked
        related = {c for c in candidates if all(self._related(c, other) for other in linked)}
        for group in (related, candidates - related):
            self._best_main_class(file, group, neural, ranges)
            if file.main_class is not None:
                return

    def _related(self, one: URIRef, other: URIRef) -> bool:
        """Whether the ontology has a relation between the two classes, in either direction."""
        return bool(
            self._terms.relations_between(one, other) or self._terms.relations_between(other, one)
        )

    def _best_main_class(
        self,
        file: _FileState,
        classes: AbstractSet[URIRef],
        neural: NeuralScores,
        ranges: "_RangeCache",
    ) -> None:
        """Keep the class of ``classes`` with the best valid assignment.

        The second-best class gives the class confidence: when it reaches almost the same
        total, the column names could not really decide, and the links of the file are less
        certain.
        """
        results: list[tuple[float, URIRef, Assignment]] = []
        for main_class in sorted(classes):
            options = self._options(file, main_class, neural, ranges)
            if not any(isinstance(o.choice, Concept) and o.choice.via is None for o in options):
                continue
            result = assign(len(file.rows), options, self._config.min_score)
            if not self.structure_problems(result, main_class):
                results.append((result.total, main_class, result))
        if not results:
            return
        results.sort(key=lambda item: -item[0])
        total, file.main_class, file.assignment = results[0]
        if len(results) > 1 and total > 0:
            file.runner_up = results[1][1]
            file.class_confidence = round(float(1 - results[1][0] / total), 3)

    def structure_problems(self, result: Assignment, main_class: URIRef) -> list[str]:
        """Check the structural rules again on the chosen combination.

        At least one column must belong to the main class itself, every concept must belong
        to the main class or a class linked to it, and a functional property is used once.
        """
        concepts = [o.choice for o in result.chosen.values() if o and isinstance(o.choice, Concept)]
        problems = []
        if not any(concept.via is None for concept in concepts):
            problems.append("no column belongs to the main class")
        problems += [
            f"{describe(c, self._terms)} does not belong to the main class"
            for c in concepts
            if c.main_class != main_class
        ]
        functional = [c for c in concepts if c.data_property.functional]
        if len(functional) != len(set(functional)):
            problems.append("a functional property is used twice")
        return problems

    def _options(
        self, file: _FileState, main_class: URIRef, neural: NeuralScores, ranges: "_RangeCache"
    ) -> list[Option]:
        """The concepts of each column that pass the range and structure checks."""
        options = []
        for position, row in enumerate(file.rows):
            for index, concept in enumerate(neural.concepts):
                if concept.main_class != main_class:
                    continue
                if not ranges.get(row, concept).check.passed:
                    continue
                options.append(
                    Option(
                        position,
                        self._slot(concept, position),
                        neural.combined[row, index],
                        concept,
                    )
                )
        return self._allowed(file, options)

    def _allowed(self, file: _FileState, options: list[Option]) -> list[Option]:
        """Keep the options that agree with the choices of the person."""
        narrowed = (file.choices.narrow(o, file.name, file.column_names[o.column]) for o in options)
        return [option for option in narrowed if option is not None]

    def _check_choices(
        self, files: Sequence[_FileState], neural: NeuralScores, ranges: "_RangeCache"
    ) -> None:
        """Refuse the proposal when a chosen concept did not survive, and say why."""
        for file in files:
            for position, row in enumerate(file.rows):
                choice = file.choices.get(file.name, file.column_names[position])
                if choice is None or choice.property is None:
                    continue
                if file.assignment and file.assignment.chosen[position] is not None:
                    continue
                concept = next((c for c in neural.concepts if is_concept(choice, c)), None)
                if concept is None:
                    reason = "the ontology has no such property for this class"
                else:
                    scored = self._scored(row, concept, file.main_class, neural, ranges)
                    failed = [c.detail for c in scored.checks if not c.passed]
                    reason = "; ".join(failed) or "another column already has this property"
                raise ChoiceRefusedError(
                    f"'{choice.property}' is not possible for column '{choice.column}' "
                    f"of {file.name}: {reason}"
                )

    def _slot(self, concept: Concept, position: int) -> object:
        """Which options exclude each other.

        A functional property, or the key of a linked entity, can be chosen once per file.
        Any other property may be chosen for several columns, so each column has its own slot.
        """
        is_key = concept.data_property.iri in self._terms.keys.get(
            concept.target_class, frozenset()
        )
        if concept.data_property.functional or (concept.via is not None and is_key):
            return concept
        return (concept, position)

    def _proposal(
        self,
        files: Sequence[_FileState],
        columns: Sequence[ColumnProfile],
        neural: NeuralScores,
        ranges: "_RangeCache",
        keys: Sequence[ColumnProfile],
        main_classes: dict[str, URIRef],
    ) -> MappingProposal:
        """Build the mapping and explain the choice made for every column."""
        file_mappings: list[FileMapping] = []
        file_proposals, column_proposals = [], []
        by_name = {file.name: file for file in files}
        for file in files:
            chosen = file.assignment.chosen if file.assignment else {}
            concepts = {
                columns[file.rows[p]].name: o.choice
                for p, o in chosen.items()
                if o is not None and isinstance(o.choice, Concept)
            }
            links = {
                columns[file.rows[p]].name: o.choice
                for p, o in chosen.items()
                if o is not None and isinstance(o.choice, LinkCandidate)
            }
            if file.main_class is not None:
                value_types = {
                    columns[row].name: ranges.get(row, concept).value_type
                    for row in file.rows
                    if (concept := concepts.get(columns[row].name)) is not None
                }
                file_mappings.append(
                    build_file_mapping(
                        file.name,
                        file.main_class,
                        concepts,
                        value_types,
                        links,
                        main_classes,
                        self._terms,
                        frozenset(k.name for k in keys if k.file == file.name),
                    )
                )
            file_proposals.append(
                FileProposal(
                    file.name,
                    short_name(file.main_class) if file.main_class else None,
                    tuple(k.name for k in keys if k.file == file.name),
                )
            )
            for row in file.rows:
                column = columns[row].name
                column_proposals.append(
                    self._column_proposal(
                        file,
                        by_name,
                        row,
                        column,
                        concepts.get(column),
                        links.get(column),
                        neural,
                        ranges,
                    )
                )
        return MappingProposal(
            DatasetMapping(tuple(file_mappings)),
            tuple(file_proposals),
            tuple(column_proposals),
            neural.llm_notes,
        )

    def _add_value_classes(
        self,
        proposal: MappingProposal,
        columns: Sequence[ColumnProfile],
        main_classes: dict[str, URIRef],
    ) -> MappingProposal:
        """Add the suggested value classes to the main entity of each file.

        The columns that carry them are marked "needs review".
        """
        unmapped = {(c.file, c.column) for c in proposal.choices if c.property is None}
        suggestions = [
            suggestion
            for file, main_class in main_classes.items()
            for suggestion in suggest_value_classes(file, main_class, columns, self._terms)
            if (file, suggestion.column) not in unmapped
        ]
        if not suggestions:
            return proposal
        files = []
        for file_mapping in proposal.mapping.files:
            found = tuple(
                ValueClass(s.column, s.value, s.target_class)
                for s in suggestions
                if s.file == file_mapping.file
            )
            if found:
                main, *others = file_mapping.entities
                main = replace(main, value_classes=main.value_classes + found)
                file_mapping = replace(file_mapping, entities=(main, *others))
            files.append(file_mapping)
        to_review = {(s.file, s.column) for s in suggestions}
        column_proposals = tuple(
            replace(c, needs_review=True) if (c.file, c.column) in to_review else c
            for c in proposal.columns
        )
        return replace(
            proposal,
            mapping=DatasetMapping(tuple(files)),
            columns=column_proposals,
            value_classes=tuple(suggestions),
        )

    def _column_proposal(
        self,
        file: _FileState,
        files: dict[str, _FileState],
        row: int,
        column: str,
        concept: Concept | None,
        link: LinkCandidate | None,
        neural: NeuralScores,
        ranges: "_RangeCache",
    ) -> ColumnProposal:
        """Explain one column: the choice, its confidence, and the best alternatives."""
        main_class = file.main_class
        chosen = None if concept is None else self._scored(row, concept, main_class, neural, ranges)
        link_choice = None if link is None else _link_choice(link)
        review_reason = None
        if chosen is not None:
            confidence = chosen.score
        elif link is not None and link_choice is not None:
            # A link is only as certain as the main classes of the two files it connects.
            weakest = min((file, files[link.target_file]), key=lambda f: f.class_confidence)
            confidence = link_choice.share * weakest.class_confidence
            if confidence < self._config.review_threshold:
                review_reason = self._class_doubt(weakest)
        else:
            confidence = 0.0

        taken = self._taken_functional(file, neural)
        ranked = sorted(range(len(neural.concepts)), key=lambda i: -neural.combined[row, i])
        alternatives = []
        for index in ranked:
            other = neural.concepts[index]
            if other == concept:
                continue
            scored = self._scored(row, other, main_class, neural, ranges)
            used_by = taken.get(other.data_property.iri) if other.data_property.functional else None
            if used_by is not None and used_by != column:
                check = Check("single-valued", False, f"already chosen for column '{used_by}'")
                scored = _with_check(scored, check)
            alternatives.append(scored)
            if len(alternatives) == ALTERNATIVES:
                break
        # Two candidates that both pass every check with (almost) the same score: the
        # data cannot decide between them, so a person must.
        tie = chosen is not None and any(
            alternative.passed() and chosen.score - alternative.score <= TIE_MARGIN
            for alternative in alternatives
        )
        return ColumnProposal(
            file=file.name,
            column=column,
            chosen=chosen,
            link=link_choice,
            confidence=round(confidence, 3),
            needs_review=file.choices.get(file.name, column) is None
            and (confidence < self._config.review_threshold or tie),
            alternatives=tuple(alternatives),
            review_reason=review_reason,
        )

    def _class_doubt(self, file: _FileState) -> str:
        """Why a link is uncertain: the main class of one of its files was a close choice."""
        chosen = self._terms.label(file.main_class) if file.main_class else "none"
        other = self._terms.label(file.runner_up) if file.runner_up else "another class"
        return (
            f"The main class of {file.name} ({chosen}) was chosen from the column names, and "
            f"{other} came close. If it is wrong, this link is wrong too."
        )

    def _taken_functional(self, file: _FileState, neural: NeuralScores) -> dict[URIRef, str]:
        """The functional properties chosen in this file, with the column that has them."""
        if file.assignment is None:
            return {}
        taken = {}
        for position, option in file.assignment.chosen.items():
            if option is not None and isinstance(option.choice, Concept):
                if option.choice.data_property.functional:
                    taken[option.choice.data_property.iri] = file.column_names[position]
        return taken

    def _scored(
        self,
        row: int,
        concept: Concept,
        main_class: URIRef | None,
        neural: NeuralScores,
        ranges: "_RangeCache",
    ) -> ScoredCandidate:
        """A candidate with its neural scores and the results of its symbolic checks."""
        index = neural.concepts.index(concept)
        checks = [ranges.get(row, concept).check]
        if main_class is not None:
            checks.append(check_structure(concept, main_class, self._terms))
        if concept.data_property.functional:
            checks.append(Check("single-valued", True, "one value per entity: one column only"))
        return ScoredCandidate(
            property=short_name(concept.data_property.iri),
            target_class=short_name(concept.target_class),
            via=short_name(concept.via.iri) if concept.via else None,
            description=describe(concept, self._terms),
            embedding_score=round(float(neural.embedding[row, index]), 3),
            llm_score=round(float(neural.llm[row, index]), 3),
            score=round(float(neural.combined[row, index]), 3),
            checks=tuple(checks),
        )


class _RangeCache:
    """Range checks, computed once for each column and range type."""

    def __init__(self, columns: Sequence[ColumnProfile], threshold: float) -> None:
        self._columns = columns
        self._threshold = threshold
        self._results: dict[tuple[int, URIRef | None], RangeResult] = {}

    def get(self, row: int, concept: Concept) -> RangeResult:
        key = (row, concept.data_property.range)
        if key not in self._results:
            self._results[key] = check_range(
                self._columns[row], concept.data_property, self._threshold
            )
        return self._results[key]


def _link_options(
    file: _FileState, columns: Sequence[ColumnProfile], links: Sequence[LinkCandidate]
) -> list[Option]:
    """A link is an option of its column, with the share of values found as its score."""
    positions = {columns[row].name: position for position, row in enumerate(file.rows)}
    return [
        Option(positions[link.column], ("link", link.column), link.share, link)
        for link in links
        if link.file == file.name
    ]


def _mark_one_to_one(
    proposal: MappingProposal,
    value_links: Sequence[ValueLink],
    links: Sequence[LinkCandidate],
    main_classes: dict[str, URIRef],
    choices: Choices,
) -> MappingProposal:
    """Mark both columns of every one-to-one link "needs review", with the reason.

    The data cannot tell which of the two files points to the other, so the direction and the
    main classes of both files depend on a choice that a person must check. A column that
    the person has already decided is not marked again.
    """
    chosen = {(link.file, link.column): link for link in links}
    reasons: dict[tuple[str, str], str] = {}
    for value_link in value_links:
        if not value_link.one_to_one:
            continue
        files = (value_link.column.file, value_link.key.file)
        if not all(file in main_classes for file in files):
            continue
        place = (value_link.column.file, value_link.column.name)
        link = chosen.get(place)
        reason = link.review_reason if link else None
        reason = reason or one_to_one_reason(value_link)
        for file, column in (place, (value_link.key.file, value_link.key.name)):
            if link is not None or (file, column) not in reasons:
                reasons[(file, column)] = reason
    columns = tuple(
        replace(c, needs_review=True, review_reason=reasons[(c.file, c.column)])
        if (c.file, c.column) in reasons and choices.get(c.file, c.column) is None
        else c
        for c in proposal.columns
    )
    return replace(proposal, columns=columns)


def _link_choice(link: LinkCandidate) -> LinkChoice:
    checks = (
        Check(
            "link",
            True,
            f"{link.share:.0%} of the values are found in column '{link.key_column}' "
            f"of {link.target_file}",
        ),
        Check("structure", True, f"the ontology relates the two classes by {link.relation.label}"),
    )
    return LinkChoice(
        short_name(link.relation.iri),
        link.target_file,
        link.key_column,
        link.inverse,
        link.share,
        checks,
    )


def _with_check(candidate: ScoredCandidate, check: Check) -> ScoredCandidate:
    """Return the candidate with ``check`` in place of the earlier check of the same name."""
    others = tuple(c for c in candidate.checks if c.name != check.name)
    return ScoredCandidate(
        candidate.property,
        candidate.target_class,
        candidate.via,
        candidate.description,
        candidate.embedding_score,
        candidate.llm_score,
        candidate.score,
        (*others, check),
    )
