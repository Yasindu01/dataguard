"""Application settings, read from environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class MatchingConfig:
    """Weights and limits of the column matching.

    - ``embedding_weight`` and ``llm_weight``: how much each neural score counts.
    - ``range_threshold``: the share of values that must convert to the range of a property.
    - ``review_threshold``: a match with a lower confidence must be reviewed by a person.
    - ``key_threshold``: the share of distinct values that makes a column a key candidate.
    - ``link_threshold``: the share of values that must be found in a key column of another file.
    - ``unique_threshold``: two linked key columns with at least this share of distinct values
      are both unique (one-to-one), so the data cannot tell the direction of the link.
    - ``min_score``: a candidate with a lower score is never chosen; the column stays unmapped.
    - ``top_candidates``: how many candidates per column are shown to the LLM.
    """

    embedding_weight: float = 0.5
    llm_weight: float = 0.5
    range_threshold: float = 0.8
    review_threshold: float = 0.5
    key_threshold: float = 0.9
    link_threshold: float = 0.9
    unique_threshold: float = 0.99
    min_score: float = 0.15
    top_candidates: int = 5


@dataclass(frozen=True)
class RefinementConfig:
    """Limits of the ontology refinement loop.

    - ``max_rounds``: proposals per request, the first one included; then the change is rejected.
    - ``reuse_threshold``: a new term whose label is at least this similar to an existing
      label is flagged "reuse the existing term instead".
    - ``context_terms``: how many nearby classes and properties are shown to the LLM.
    """

    max_rounds: int = 3
    reuse_threshold: float = 0.8
    context_terms: int = 15


DEFAULT_EXPLANATION_ROUNDS = 3


@dataclass(frozen=True)
class Settings:
    """All settings of the application.

    Secrets have ``repr=False`` so that they never appear in logs.
    """

    db_path: Path
    data_dir: Path
    versions_dir: Path
    max_file_bytes: int
    ontology_dir: Path
    api_url: str
    llm_provider: str
    llm_timeout_seconds: float
    gemini_model: str | None
    qwen_model: str | None
    dashscope_base_url: str | None
    embedding_model: str
    sentence_transformer_name: str | None
    matching: MatchingConfig
    refinement: RefinementConfig
    explanation_rounds: int
    constraint_weights: dict[str, float]
    token_minutes: int
    report_plotly: str
    insecure_dev_secret: bool
    admin_username: str | None
    gemini_api_key: str | None = field(repr=False)
    dashscope_api_key: str | None = field(repr=False)
    jwt_secret: str | None = field(repr=False)
    admin_password: str | None = field(repr=False)


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Build the settings from ``env``, using safe defaults for local development.

    Secrets and model names have no default: they are ``None`` when the variable is missing
    or empty.
    """
    return Settings(
        db_path=Path(env.get("DATAGUARD_DB_PATH", "data/dataguard.db")),
        data_dir=Path(env.get("DATAGUARD_DATA_DIR", "data/datasets")),
        versions_dir=Path(env.get("DATAGUARD_VERSIONS_DIR", "data/ontology_versions")),
        max_file_bytes=int(env.get("DATAGUARD_MAX_FILE_MB", "50")) * 1024 * 1024,
        ontology_dir=Path(env.get("DATAGUARD_ONTOLOGY_DIR", "ontology")),
        api_url=env.get("DATAGUARD_API_URL", "http://127.0.0.1:8000"),
        llm_provider=env.get("DATAGUARD_LLM_PROVIDER", "fake"),
        llm_timeout_seconds=float(env.get("DATAGUARD_LLM_TIMEOUT_SECONDS", "30")),
        gemini_model=env.get("GEMINI_MODEL") or None,
        qwen_model=env.get("QWEN_MODEL") or None,
        dashscope_base_url=env.get("DASHSCOPE_BASE_URL") or None,
        embedding_model=env.get("DATAGUARD_EMBEDDINGS", "tfidf"),
        sentence_transformer_name=env.get("DATAGUARD_SENTENCE_TRANSFORMER") or None,
        matching=_matching_config(env),
        refinement=_refinement_config(env),
        explanation_rounds=int(
            env.get("DATAGUARD_MAX_EXPLANATION_ROUNDS", DEFAULT_EXPLANATION_ROUNDS)
        ),
        constraint_weights=_weights(env.get("DATAGUARD_CONSTRAINT_WEIGHTS", "")),
        token_minutes=int(env.get("DATAGUARD_TOKEN_MINUTES", "30")),
        report_plotly=_choice(env, "DATAGUARD_REPORT_PLOTLY", ("offline", "cdn")),
        insecure_dev_secret=env.get("DATAGUARD_INSECURE_DEV_SECRET", "").lower() == "true",
        admin_username=env.get("DATAGUARD_ADMIN_USERNAME") or None,
        gemini_api_key=env.get("GEMINI_API_KEY") or None,
        dashscope_api_key=env.get("DASHSCOPE_API_KEY") or None,
        jwt_secret=env.get("DATAGUARD_JWT_SECRET") or None,
        admin_password=env.get("DATAGUARD_ADMIN_PASSWORD") or None,
    )


def _matching_config(env: Mapping[str, str]) -> MatchingConfig:
    """Read the matching settings. A missing variable keeps the default value."""
    default = MatchingConfig()
    return MatchingConfig(
        embedding_weight=float(env.get("DATAGUARD_EMBEDDING_WEIGHT", default.embedding_weight)),
        llm_weight=float(env.get("DATAGUARD_LLM_WEIGHT", default.llm_weight)),
        range_threshold=float(env.get("DATAGUARD_RANGE_THRESHOLD", default.range_threshold)),
        review_threshold=float(env.get("DATAGUARD_REVIEW_THRESHOLD", default.review_threshold)),
        key_threshold=float(env.get("DATAGUARD_KEY_THRESHOLD", default.key_threshold)),
        link_threshold=float(env.get("DATAGUARD_LINK_THRESHOLD", default.link_threshold)),
        unique_threshold=float(env.get("DATAGUARD_UNIQUE_THRESHOLD", default.unique_threshold)),
        min_score=float(env.get("DATAGUARD_MIN_SCORE", default.min_score)),
        top_candidates=int(env.get("DATAGUARD_TOP_CANDIDATES", default.top_candidates)),
    )


def _choice(env: Mapping[str, str], name: str, allowed: tuple[str, ...]) -> str:
    """Read a setting that has a few allowed values. The first one is the default."""
    value = env.get(name, allowed[0]).lower()
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, not '{value}'")
    return value


def _refinement_config(env: Mapping[str, str]) -> RefinementConfig:
    """Read the refinement settings. A missing variable keeps the default value."""
    default = RefinementConfig()
    return RefinementConfig(
        max_rounds=int(env.get("DATAGUARD_MAX_REPAIR_ROUNDS", default.max_rounds)),
        reuse_threshold=float(env.get("DATAGUARD_REUSE_THRESHOLD", default.reuse_threshold)),
        context_terms=int(env.get("DATAGUARD_CONTEXT_TERMS", default.context_terms)),
    )


def _weights(text: str) -> dict[str, float]:
    """Read constraint weights written as ``C1=2,C5=1.5``. A constraint not listed has weight 1."""
    weights = {}
    for part in text.split(","):
        if part.strip():
            name, _, value = part.partition("=")
            weights[name.strip()] = float(value)
    return weights
