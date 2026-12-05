import os
from pathlib import Path

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = os.environ["DJANGO_ALLOWED_HOSTS"].split(",")
INSTALLED_APPS = [
    "api",
]
ROOT_URLCONF = "scribear.urls"
WSGI_APPLICATION = "scribear.wsgi.application"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TIME_ZONE = "UTC"
USE_TZ = True
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
CONNECT_TIMEOUT_SECONDS = 3
SECONDS_PER_DAY = 60 * 60 * 24
DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS = 14 * SECONDS_PER_DAY
DEFAULT_MAX_UNFINISHED_JOBS_PER_SESSION = 5
DEFAULT_RECENT_JOBS_LIMIT = 50
KIBIBYTE = 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * KIBIBYTE
CSRF_FAILURE_VIEW = "api.views.csrf_failure"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ["POSTGRES_HOST"],
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "OPTIONS": {"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    }
}

# Caption and media files live under /data/jobs/<job_id>/; DB paths are relative to /data.
SCRIBEAR_DATA_DIR = Path(os.environ.get("SCRIBEAR_DATA_DIR", "/data"))
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_NAME = os.environ.get("SCRIBEAR_SESSION_COOKIE_NAME", "scribear_session")
SESSION_COOKIE_AGE = int(
    os.environ.get(
        "SCRIBEAR_SESSION_COOKIE_MAX_AGE",
        str(DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS),
    )
)
# Renew the cookie on every response so its lifetime counts from the last visit.
# The cookie is the only way back to recent jobs once a tracking link is lost.
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_SECURE = os.environ.get(
    "SCRIBEAR_SESSION_COOKIE_SECURE", ""
).lower() in {"1", "true", "yes"}
SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION = int(
    os.environ.get(
        "SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION",
        str(DEFAULT_MAX_UNFINISHED_JOBS_PER_SESSION),
    )
)
SCRIBEAR_RECENT_JOBS_LIMIT = int(
    os.environ.get("SCRIBEAR_RECENT_JOBS_LIMIT", str(DEFAULT_RECENT_JOBS_LIMIT))
)

SCRIBEAR_REDIS_URL = os.environ.get("SCRIBEAR_REDIS_URL", "redis://redis:6379/0")

# Send logs to stderr so `docker compose logs` shows them. Users only see the
# short error stored on the job; operators see the full failure here.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    # RQ and Django keep their own handlers; configure only this project's code.
    "loggers": {
        "api": {
            "handlers": ["console"],
            "level": os.environ.get("SCRIBEAR_LOG_LEVEL", "INFO"),
            "propagate": False,
        },
    },
}
