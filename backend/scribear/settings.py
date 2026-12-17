from .environment import Environment

# Lowercase, so Django does not expose it as a setting.
env = Environment()

SECRET_KEY = env.django_secret_key.get_secret_value()
ALLOWED_HOSTS = env.django_allowed_hosts.split(",")
INSTALLED_APPS = [
    # Before api, so the Procrastinate app is ready when api's tasks load.
    "procrastinate.contrib.django",
    "api",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
    }
]
# Nginx serves backend/api/static/ here (see deploy/nginx.conf).
STATIC_URL = "/static/"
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
# SecurityMiddleware sends these on every page. A job page's address is its
# only key, so other sites never see it as a referrer. Not "no-referrer": with
# it, browsers send "Origin: null" on form posts and the CSRF check fails.
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
CONNECT_TIMEOUT_SECONDS = 3
KIBIBYTE = 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * KIBIBYTE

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

# Each job's files live in <data dir>/jobs/<job_id>/.
SCRIBEAR_DATA_DIR = env.scribear_data_dir
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_NAME = env.scribear_session_cookie_name
SESSION_COOKIE_AGE = env.scribear_session_cookie_max_age
# Renew the cookie on every response so its lifetime counts from the last visit.
# The cookie lists the browser's recent jobs, its only way back to a lost link.
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_SECURE = env.scribear_session_cookie_secure
SCRIBEAR_MAX_UNFINISHED_JOBS = env.scribear_max_unfinished_jobs
SCRIBEAR_RECENT_JOBS_LIMIT = env.scribear_recent_jobs_limit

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
    # Procrastinate logs each failed job with its traceback.
    "loggers": {
        name: {
            "handlers": ["console"],
            "level": env.scribear_log_level,
            "propagate": False,
        }
        for name in ("api", "procrastinate")
    },
}
