from .environment import Environment

# Lowercase, so Django does not expose it as a setting.
env = Environment()

SECRET_KEY = env.django_secret_key.get_secret_value()
ALLOWED_HOSTS = env.django_allowed_hosts.split(",")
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
KIBIBYTE = 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * KIBIBYTE
CSRF_FAILURE_VIEW = "api.views.csrf_failure"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": env.postgres_host,
        "NAME": env.postgres_db,
        "USER": env.postgres_user,
        "PASSWORD": env.postgres_password.get_secret_value(),
        "OPTIONS": {"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    }
}

# Caption and media files live under /data/jobs/<job_id>/; DB paths are relative to /data.
SCRIBEAR_DATA_DIR = env.scribear_data_dir
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_NAME = env.scribear_session_cookie_name
SESSION_COOKIE_AGE = env.scribear_session_cookie_max_age
# Renew the cookie on every response so its lifetime counts from the last visit.
# The cookie is the only way back to recent jobs once a tracking link is lost.
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_SECURE = env.scribear_session_cookie_secure
SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION = env.scribear_max_unfinished_jobs_per_session
SCRIBEAR_RECENT_JOBS_LIMIT = env.scribear_recent_jobs_limit

SCRIBEAR_REDIS_URL = env.scribear_redis_url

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
            "level": env.scribear_log_level,
            "propagate": False,
        },
    },
}
