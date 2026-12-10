from pathlib import Path

import pytest
from pydantic import ValidationError
from scribear.environment import (
    DEFAULT_MAX_UNFINISHED_JOBS,
    DEFAULT_RECENT_JOBS_LIMIT,
    DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS,
    MAX_RECENT_JOBS_LIMIT,
    Environment,
)

# Stands in for both secrets, so the repr test can look for it.
PLACEHOLDER = "test-only-placeholder"
REQUIRED = {
    "DJANGO_SECRET_KEY": PLACEHOLDER,
    "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
    "POSTGRES_HOST": "db",
    "POSTGRES_DB": "scribear",
    "POSTGRES_USER": "scribear",
    "POSTGRES_PASSWORD": PLACEHOLDER,
}


@pytest.fixture
def env(monkeypatch):
    """Only the required variables, whatever the test container sets."""
    for name in Environment.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def test_applies_defaults_for_optional_settings(env):
    environment = Environment()

    assert environment.scribear_data_dir == Path("/data")
    assert environment.scribear_session_cookie_max_age == (
        DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS
    )
    assert environment.scribear_recent_jobs_limit == DEFAULT_RECENT_JOBS_LIMIT
    assert environment.scribear_max_unfinished_jobs == DEFAULT_MAX_UNFINISHED_JOBS
    assert environment.scribear_session_cookie_secure is False
    assert environment.scribear_log_level == "INFO"


def test_treats_an_empty_variable_as_unset(env):
    env.setenv("SCRIBEAR_RECENT_JOBS_LIMIT", "")

    assert Environment().scribear_recent_jobs_limit == DEFAULT_RECENT_JOBS_LIMIT


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("1", True), ("YES", True), ("off", False), ("0", False)],
)
def test_reads_the_secure_cookie_switch(env, value, expected):
    env.setenv("SCRIBEAR_SESSION_COOKIE_SECURE", value)

    assert Environment().scribear_session_cookie_secure is expected


def test_names_every_missing_or_malformed_variable(env):
    env.delenv("DJANGO_SECRET_KEY")
    env.setenv("SCRIBEAR_RECENT_JOBS_LIMIT", str(MAX_RECENT_JOBS_LIMIT + 1))
    env.setenv("SCRIBEAR_MAX_UNFINISHED_JOBS", "0")
    env.setenv("SCRIBEAR_SESSION_COOKIE_SECURE", "maybe")
    env.setenv("SCRIBEAR_LOG_LEVEL", "LOUD")

    with pytest.raises(ValidationError) as refused:
        Environment()

    assert {error["loc"][0] for error in refused.value.errors()} == {
        "django_secret_key",
        "scribear_recent_jobs_limit",
        "scribear_max_unfinished_jobs",
        "scribear_session_cookie_secure",
        "scribear_log_level",
    }


def test_masks_secrets_in_its_repr(env):
    assert PLACEHOLDER not in repr(Environment())
