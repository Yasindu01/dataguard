from pathlib import Path

import pytest

from dataguard.config import load_settings


def test_defaults_contain_no_secrets():
    settings = load_settings({})

    assert settings.ontology_dir == Path("ontology")
    assert settings.llm_provider == "fake"
    assert settings.gemini_api_key is None
    assert settings.dashscope_api_key is None
    assert settings.jwt_secret is None


def test_values_come_from_the_environment():
    settings = load_settings({"DATAGUARD_DB_PATH": "x.db", "GEMINI_API_KEY": "abc"})

    assert settings.db_path == Path("x.db")
    assert settings.gemini_api_key == "abc"


def test_secrets_are_hidden_when_settings_are_printed():
    settings = load_settings({"GEMINI_API_KEY": "my-key", "DATAGUARD_JWT_SECRET": "my-secret"})

    assert "my-key" not in repr(settings)
    assert "my-secret" not in repr(settings)


def test_matching_settings_have_defaults_and_can_be_changed():
    assert load_settings({}).matching.review_threshold == 0.5

    settings = load_settings({"DATAGUARD_REVIEW_THRESHOLD": "0.7", "DATAGUARD_LLM_WEIGHT": "0.3"})

    assert settings.matching.review_threshold == 0.7
    assert settings.matching.llm_weight == 0.3


def test_constraint_weights_are_read_from_one_variable():
    settings = load_settings({"DATAGUARD_CONSTRAINT_WEIGHTS": "C1=2, C5=1.5"})

    assert settings.constraint_weights == {"C1": 2.0, "C5": 1.5}
    assert load_settings({}).constraint_weights == {}


def test_model_names_have_no_default_in_code():
    settings = load_settings({})

    assert settings.gemini_model is None
    assert settings.qwen_model is None


def test_refinement_defaults_and_overrides():
    assert load_settings({}).refinement.max_rounds == 3

    settings = load_settings(
        {
            "DATAGUARD_MAX_REPAIR_ROUNDS": "5",
            "DATAGUARD_REUSE_THRESHOLD": "0.9",
            "DATAGUARD_CONTEXT_TERMS": "7",
        }
    )

    assert settings.refinement.max_rounds == 5
    assert settings.refinement.reuse_threshold == 0.9
    assert settings.refinement.context_terms == 7


def test_security_settings():
    settings = load_settings(
        {
            "DATAGUARD_TOKEN_MINUTES": "15",
            "DATAGUARD_INSECURE_DEV_SECRET": "TRUE",
            "DATAGUARD_ADMIN_USERNAME": "root",
            "DATAGUARD_ADMIN_PASSWORD": "do not show me",
        }
    )

    assert settings.token_minutes == 15
    assert settings.insecure_dev_secret is True
    assert settings.admin_username == "root"
    assert "do not show me" not in repr(settings)
    assert load_settings({}).token_minutes == 30
    assert load_settings({}).insecure_dev_secret is False


def test_report_plotly_mode():
    assert load_settings({}).report_plotly == "offline"
    assert load_settings({"DATAGUARD_REPORT_PLOTLY": "CDN"}).report_plotly == "cdn"
    with pytest.raises(ValueError, match="DATAGUARD_REPORT_PLOTLY"):
        load_settings({"DATAGUARD_REPORT_PLOTLY": "inline"})
