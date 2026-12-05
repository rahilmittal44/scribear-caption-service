import hmac
import uuid

from django.core.signing import BadSignature, Signer

from .models import Job

JOB_SESSION_ID = "job_session_id"
# Public namespace that separates tracking signatures from other Django signatures.
TRACKING_TOKEN_SALT = "scribear.tracking-token.v1"  # noqa: S105


def get_session_id(request) -> str | None:
    return request.session.get(JOB_SESSION_ID)


def ensure_job_session(request) -> None:
    if get_session_id(request) is None:
        request.session[JOB_SESSION_ID] = uuid.uuid4().hex


def sign_tracking_token(job_id: uuid.UUID) -> str:
    """Sign the job ID so a submission retry can reproduce its link."""
    return Signer(salt=TRACKING_TOKEN_SALT).sign(str(job_id))


def _tracking_token(request) -> str | None:
    """Read the token from an Authorization: Bearer header, or from ?token= in a
    download link, where the browser cannot send a header."""
    match request.headers.get("Authorization", "").split():
        case [scheme, token] if scheme.lower() == "bearer":
            return token
    return request.GET.get("token")


def _token_matches(token: str, job: Job) -> bool:
    try:
        return Signer(salt=TRACKING_TOKEN_SALT).unsign(token) == str(job.id)
    except BadSignature:
        return False


def authorize_job_access(request, job: Job) -> bool:
    """Allow a valid tracking token for this job, or the session that submitted it.

    A wrong token does not lock out the submitting browser: its session cookie
    already grants access on its own.
    """
    token = _tracking_token(request)
    if token is not None and _token_matches(token, job):
        return True
    session_id = get_session_id(request)
    return session_id is not None and hmac.compare_digest(session_id, job.session_id)
