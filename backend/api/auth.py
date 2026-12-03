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


def authorize_job_access(request, job: Job) -> bool:
    """Authorize access via Bearer tracking token or matching session cookie."""
    auth_header = request.headers.get("Authorization")
    if auth_header is not None:
        match auth_header.split():
            case [scheme, token] if scheme.lower() == "bearer":
                try:
                    return Signer(salt=TRACKING_TOKEN_SALT).unsign(token) == str(job.id)
                except BadSignature:
                    return False
        return False

    session_id = get_session_id(request)
    if session_id is None:
        return False
    return hmac.compare_digest(session_id, job.session_id)
