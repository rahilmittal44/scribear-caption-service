"""Deployment settings for the jobs API, read from the environment.

settings.py reads every environment variable through Environment, so a
missing or malformed value stops startup with every bad variable named.
"""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SECONDS_PER_DAY = 60 * 60 * 24
DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS = 14 * SECONDS_PER_DAY
# One worker captions one video at a time, a few minutes each, so this caps
# the wait for the last video in line at roughly an hour or two.
DEFAULT_MAX_UNFINISHED_JOBS = 20
# The session cookie carries the list, and a browser drops cookies over 4 KB.
DEFAULT_RECENT_JOBS_LIMIT = 20
MAX_RECENT_JOBS_LIMIT = 50

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Environment(BaseSettings):
    """Each field reads the variable of the same name, such as DJANGO_SECRET_KEY.

    An empty variable counts as unset, so Compose can pass every variable
    through and the defaults below still apply.
    """

    model_config = SettingsConfigDict(env_ignore_empty=True, frozen=True)

    # SecretStr keeps these out of reprs and validation errors. Only
    # settings.py unwraps them, to hand them to Django.
    django_secret_key: SecretStr
    # Comma-separated, such as localhost,127.0.0.1.
    django_allowed_hosts: str
    postgres_host: str
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr

    # Caption and media files live under <data dir>/jobs/<job_id>/.
    scribear_data_dir: Path = Path("/data")
    scribear_session_cookie_name: str = "scribear_session"
    scribear_session_cookie_max_age: PositiveInt = (
        DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS
    )
    # Accepts true/false, 1/0, yes/no, and on/off.
    scribear_session_cookie_secure: bool = False
    # Queued and processing jobs across all users; past it, new videos wait.
    scribear_max_unfinished_jobs: PositiveInt = DEFAULT_MAX_UNFINISHED_JOBS
    scribear_recent_jobs_limit: Annotated[
        PositiveInt, Field(le=MAX_RECENT_JOBS_LIMIT)
    ] = DEFAULT_RECENT_JOBS_LIMIT
    scribear_log_level: LogLevel = "INFO"
