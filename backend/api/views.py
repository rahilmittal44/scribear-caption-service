import json
from functools import wraps
from http import HTTPStatus
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db import connection, transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views import View

# The session bootstrap must run before the browser has a CSRF cookie.
from django.views.decorators.csrf import csrf_exempt  # noqa: TID251
from django.views.decorators.http import require_POST, require_safe

from .auth import (
    authorize_job_access,
    ensure_job_session,
    get_session_id,
    sign_tracking_token,
)
from .forms import JobSubmissionForm
from .models import Job


class ApiError(Exception):
    """An error the API reports to the client as {"error": {"code", "message"}}."""

    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def as_response(self) -> JsonResponse:
        return JsonResponse(
            {"error": {"code": self.code, "message": self.message}},
            status=self.status,
        )


def api_errors(view):
    """Turn an ApiError raised anywhere in the view into its JSON response."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        try:
            return view(*args, **kwargs)
        except ApiError as error:
            return error.as_response()

    return wrapper


def _require_json(request) -> None:
    # Cross-origin JSON requests need a CORS preflight, so another site's plain
    # HTML form cannot post to these endpoints.
    if request.content_type != "application/json":
        raise ApiError(
            "UNSUPPORTED_MEDIA_TYPE",
            "Content-Type must be application/json.",
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
        )


def _read_json_object(request) -> dict:
    _require_json(request)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except RequestDataTooBig:
        raise ApiError(
            "PAYLOAD_TOO_LARGE",
            "Request body is too large.",
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        ) from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(
            "INVALID_JSON", "Request body must be valid JSON.", HTTPStatus.BAD_REQUEST
        ) from None
    if not isinstance(payload, dict):
        raise ApiError(
            "INVALID_JSON",
            "Request body must be a JSON object.",
            HTTPStatus.BAD_REQUEST,
        )
    return payload


def _submission_form(request) -> JobSubmissionForm:
    payload = _read_json_object(request)
    form = JobSubmissionForm(
        {
            "media_url": payload.get("media_url"),
            "idempotency_key": request.headers.get("Idempotency-Key"),
        }
    )
    if not form.is_valid():
        field, errors = next(iter(form.errors.items()))
        raise ApiError(
            JobSubmissionForm.ERROR_CODES[field], errors[0], HTTPStatus.BAD_REQUEST
        )
    return form


def _lock_session(session_id: str) -> None:
    # Serialize submissions from one browser session until the transaction ends.
    # With this lock held, the idempotency lookup, the unfinished-job count, and
    # the insert cannot race, so a duplicate key cannot reach the unique constraint.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [session_id])


def _public_error(job: Job) -> dict[str, str] | None:
    if job.state != Job.State.FAILED:
        return None
    return {
        "code": job.error_code or "PROCESSING_FAILED",
        "message": job.error_message or "Caption processing failed.",
    }


def _tracking_url(job: Job) -> str:
    """The shareable link. The token sits in the fragment, which browsers never send."""
    return f"{job.tracking_path}#token={sign_tracking_token(job.id)}"


def _result_url(job: Job) -> str | None:
    """A download link that works on its own. The browser cannot add a header to a
    plain link, so the token goes in the query string."""
    if job.result_url is None:
        return None
    return f"{job.result_url}?{urlencode({'token': sign_tracking_token(job.id)})}"


def _job_detail(job: Job) -> dict:
    # Only someone already allowed to see the job receives these links.
    return {
        "job_id": str(job.id),
        "status": job.public_status,
        "tracking_url": _tracking_url(job),
        "result_url": _result_url(job),
        "error": _public_error(job),
    }


def _job_summary(job: Job) -> dict:
    return {
        **_job_detail(job),
        "media_url": job.media_url,
        "created_at": job.created_at.isoformat(),
    }


def _accepted(job: Job) -> JsonResponse:
    return JsonResponse(
        {
            "job_id": str(job.id),
            "status": job.public_status,
            "tracking_url": _tracking_url(job),
        },
        status=HTTPStatus.ACCEPTED,
    )


def _get_accessible_job(request, job_id) -> Job:
    job = Job.objects.filter(id=job_id).first()
    if job is None:
        raise ApiError("JOB_NOT_FOUND", "Job not found.", HTTPStatus.NOT_FOUND)
    if not authorize_job_access(request, job):
        raise ApiError(
            "FORBIDDEN",
            "Missing or invalid tracking access for this job.",
            HTTPStatus.FORBIDDEN,
        )
    return job


def csrf_failure(request, reason=""):
    return ApiError(
        "CSRF_FAILED", "Missing or invalid CSRF token.", HTTPStatus.FORBIDDEN
    ).as_response()


@csrf_exempt
@require_POST
@api_errors
def start_session(request):
    """Set the session cookie before a submission can write a job."""
    _require_json(request)
    ensure_job_session(request)
    get_token(request)  # Ask Django's middleware to send the CSRF cookie.
    return HttpResponse(
        status=HTTPStatus.NO_CONTENT, headers={"Cache-Control": "no-store"}
    )


@method_decorator(api_errors, name="dispatch")
class JobCollectionView(View):
    """List the browser session's recent jobs or submit a new one."""

    http_method_names = ["get", "post"]

    def get(self, request):
        session_id = get_session_id(request)
        if session_id is None:
            return JsonResponse({"jobs": []})
        jobs = Job.objects.for_session(session_id)[
            : settings.SCRIBEAR_RECENT_JOBS_LIMIT
        ]
        return JsonResponse({"jobs": [_job_summary(job) for job in jobs]})

    def post(self, request):
        form = _submission_form(request)
        media_url = form.cleaned_data["media_url"]
        idempotency_key = form.cleaned_data["idempotency_key"]

        session_id = get_session_id(request)
        if session_id is None:
            raise ApiError(
                "SESSION_REQUIRED",
                "Start a browser session before submitting a job.",
                HTTPStatus.BAD_REQUEST,
            )

        with transaction.atomic():
            _lock_session(session_id)
            session_jobs = Job.objects.for_session(session_id)

            if idempotency_key is not None:
                existing = session_jobs.filter(idempotency_key=idempotency_key).first()
                if existing is not None:
                    if existing.media_url != media_url:
                        raise ApiError(
                            "IDEMPOTENCY_KEY_CONFLICT",
                            "Idempotency-Key was already used with a different media_url.",
                            HTTPStatus.CONFLICT,
                        )
                    return _accepted(existing)

            if (
                session_jobs.unfinished().count()
                >= settings.SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION
            ):
                raise ApiError(
                    "TOO_MANY_UNFINISHED_JOBS",
                    "Too many active jobs for this browser session. "
                    "Wait for a job to finish before submitting another.",
                    HTTPStatus.TOO_MANY_REQUESTS,
                )

            job = Job.objects.create(
                session_id=session_id,
                media_url=media_url,
                idempotency_key=idempotency_key,
            )
        return _accepted(job)


@require_safe
@api_errors
def job_detail(request, job_id):
    """Return the current status and metadata for a single job."""
    return JsonResponse(_job_detail(_get_accessible_job(request, job_id)))


@require_safe
@api_errors
def job_result(request, job_id):
    """Download the generated WebVTT file for a completed job."""
    job = _get_accessible_job(request, job_id)
    caption_path = job.caption_path()
    if caption_path is None:
        raise ApiError(
            "RESULT_NOT_AVAILABLE",
            "Captions are not available for this job.",
            HTTPStatus.CONFLICT,
        )
    return FileResponse(
        caption_path.open("rb"),
        content_type="text/vtt; charset=utf-8",
        as_attachment=True,
        filename=f"{job.id}.vtt",
    )
