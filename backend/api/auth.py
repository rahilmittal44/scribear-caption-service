import hashlib
import hmac
import secrets
import uuid

from django.conf import settings
from django.core import signing

from .models import Job

SESSION_SIGNING_SALT = "scribear.session"
TRACKING_TOKEN_BYTES = 32


def get_session_id(request) -> str | None:
    """Read and verify the signed anonymous session cookie, if present."""
    raw_cookie = request.COOKIES.get(settings.SCRIBEAR_SESSION_COOKIE_NAME)
    if not raw_cookie:
        return None
    try:
        value = signing.loads(
            raw_cookie,
            salt=SESSION_SIGNING_SALT,
            max_age=settings.SCRIBEAR_SESSION_COOKIE_MAX_AGE,
        )
    except (signing.BadSignature, signing.SignatureExpired):
        return None
    if not isinstance(value, str) or not value:
        return None
    return value


def get_or_create_session_id(request) -> tuple[str, bool]:
    """Return the existing session ID or generate a new one."""
    existing = get_session_id(request)
    if existing:
        return existing, False
    return uuid.uuid4().hex, True


def attach_session_cookie(response, session_id: str) -> None:
    """Sign and attach the anonymous session cookie to an HTTP response."""
    signed_value = signing.dumps(session_id, salt=SESSION_SIGNING_SALT)
    response.set_cookie(
        settings.SCRIBEAR_SESSION_COOKIE_NAME,
        signed_value,
        max_age=settings.SCRIBEAR_SESSION_COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=settings.SCRIBEAR_SESSION_COOKIE_SECURE,
        path="/",
    )


def hash_tracking_token(token: str) -> str:
    """Return the SHA-256 hex digest for a job tracking token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_tracking_token() -> tuple[str, str]:
    """Generate a random tracking token and its SHA-256 hash."""
    token = secrets.token_urlsafe(TRACKING_TOKEN_BYTES)
    return token, hash_tracking_token(token)


def authorize_job_access(request, job: Job) -> bool:
    """Authorize access via Bearer tracking token or matching session cookie."""
    auth_header = request.headers.get("Authorization")
    if auth_header is not None:
        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
            return False
        return hmac.compare_digest(
            hash_tracking_token(parts[1]),
            job.tracking_token_hash,
        )

    session_id = get_session_id(request)
    if session_id is None:
        return False
    return hmac.compare_digest(session_id, job.session_id)
