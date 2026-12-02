import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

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
    "django.middleware.csrf.CsrfViewMiddleware",
]
CONNECT_TIMEOUT_SECONDS = 3
SECONDS_PER_DAY = 60 * 60 * 24
DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS = 14 * SECONDS_PER_DAY
DEFAULT_MAX_UNFINISHED_JOBS_PER_SESSION = 5
DEFAULT_MAX_SUBMISSIONS_PER_WINDOW = 10
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60
DEFAULT_RECENT_JOBS_LIMIT = 50
KIBIBYTE = 1024
MAX_REQUEST_BODY_BYTES = 16 * KIBIBYTE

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
SCRIBEAR_SESSION_COOKIE_NAME = os.environ.get(
    "SCRIBEAR_SESSION_COOKIE_NAME", "scribear_session"
)
SCRIBEAR_SESSION_COOKIE_MAX_AGE = int(
    os.environ.get(
        "SCRIBEAR_SESSION_COOKIE_MAX_AGE",
        str(DEFAULT_SESSION_COOKIE_MAX_AGE_SECONDS),
    )
)
SCRIBEAR_SESSION_COOKIE_SECURE = os.environ.get(
    "SCRIBEAR_SESSION_COOKIE_SECURE", ""
).lower() in {"1", "true", "yes"}
SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION = int(
    os.environ.get(
        "SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION",
        str(DEFAULT_MAX_UNFINISHED_JOBS_PER_SESSION),
    )
)
SCRIBEAR_MAX_SUBMISSIONS_PER_WINDOW = int(
    os.environ.get(
        "SCRIBEAR_MAX_SUBMISSIONS_PER_WINDOW",
        str(DEFAULT_MAX_SUBMISSIONS_PER_WINDOW),
    )
)
SCRIBEAR_RATE_LIMIT_WINDOW_SECONDS = int(
    os.environ.get(
        "SCRIBEAR_RATE_LIMIT_WINDOW_SECONDS",
        str(DEFAULT_RATE_LIMIT_WINDOW_SECONDS),
    )
)
SCRIBEAR_RECENT_JOBS_LIMIT = int(
    os.environ.get("SCRIBEAR_RECENT_JOBS_LIMIT", str(DEFAULT_RECENT_JOBS_LIMIT))
)
SCRIBEAR_MAX_BODY_BYTES = MAX_REQUEST_BODY_BYTES
