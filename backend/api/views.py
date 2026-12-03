import json
from pathlib import Path

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError, connection, transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .auth import (
    authorize_job_access,
    ensure_job_session,
    get_session_id,
    sign_tracking_token,
)
from .models import Job
from .validators import InvalidMediaUrlError, normalize_youtube_url

MAX_IDEMPOTENCY_KEY_LENGTH = 128


def _error_response(
    code: str,
    message: str,
    status: int,
) -> JsonResponse:
    return JsonResponse(
        {"error": {"code": code, "message": message}},
        status=status,
    )


def _public_error(job: Job) -> dict[str, str] | None:
    if job.state != Job.State.FAILED:
        return None
    return {
        "code": job.error_code or "PROCESSING_FAILED",
        "message": job.error_message or "Caption processing failed.",
    }


def _result_url(job: Job) -> str | None:
    if job.state == Job.State.COMPLETED and job.caption_location:
        return reverse("job-result", kwargs={"job_id": job.id})
    return None


def _serialize_job_detail(job: Job) -> dict:
    return {
        "job_id": str(job.id),
        "status": job.public_status,
        "result_url": _result_url(job),
        "error": _public_error(job),
    }


def _serialize_job_summary(job: Job) -> dict:
    return {
        **_serialize_job_detail(job),
        "media_url": job.media_url,
        "tracking_url": f"/jobs/{job.id}",
        "created_at": job.created_at.isoformat(),
    }


def _parse_submission_request(request) -> tuple[str, str | None] | JsonResponse:
    if request.content_type != "application/json":
        return _error_response(
            "UNSUPPORTED_MEDIA_TYPE",
            "Content-Type must be application/json.",
            status=415,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except RequestDataTooBig:
        return _error_response(
            "PAYLOAD_TOO_LARGE",
            "Request body is too large.",
            status=413,
        )

    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_response(
            "INVALID_JSON",
            "Request body must be valid JSON.",
            status=400,
        )

    if not isinstance(payload, dict):
        return _error_response(
            "INVALID_JSON",
            "Request body must be a JSON object.",
            status=400,
        )

    try:
        media_url = normalize_youtube_url(payload.get("media_url"))
    except InvalidMediaUrlError as exc:
        return _error_response("INVALID_MEDIA_URL", str(exc), status=400)

    raw_key = request.headers.get("Idempotency-Key")
    idempotency_key: str | None = None
    if raw_key is not None:
        idempotency_key = raw_key.strip()
        if not idempotency_key or len(idempotency_key) > MAX_IDEMPOTENCY_KEY_LENGTH:
            return _error_response(
                "INVALID_IDEMPOTENCY_KEY",
                f"Idempotency-Key must be between 1 and {MAX_IDEMPOTENCY_KEY_LENGTH} characters.",
                status=400,
            )

    return media_url, idempotency_key


def _acquire_session_lock(session_id: str) -> None:
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [session_id])


def _check_unfinished_job_limit(session_id: str) -> JsonResponse | None:
    unfinished_count = Job.objects.filter(
        session_id=session_id,
        state__in=Job.UNFINISHED_STATES,
    ).count()
    if unfinished_count >= settings.SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION:
        return _error_response(
            "TOO_MANY_UNFINISHED_JOBS",
            "Too many active jobs for this browser session. Wait for a job to finish before submitting another.",
            status=429,
        )
    return None


def _handle_list_jobs(request) -> JsonResponse:
    session_id = get_session_id(request)
    if session_id is None:
        return JsonResponse({"jobs": []}, status=200)

    jobs = Job.objects.filter(session_id=session_id)[
        : settings.SCRIBEAR_RECENT_JOBS_LIMIT
    ]
    return JsonResponse(
        {"jobs": [_serialize_job_summary(job) for job in jobs]},
        status=200,
    )


def _accepted_job_response(job: Job) -> JsonResponse:
    return JsonResponse(
        {
            "job_id": str(job.id),
            "status": job.public_status,
            "tracking_url": f"/jobs/{job.id}#token={sign_tracking_token(job.id)}",
        },
        status=202,
    )


def _idempotent_replay_response(existing: Job, media_url: str) -> JsonResponse:
    if existing.media_url != media_url:
        return _error_response(
            "IDEMPOTENCY_KEY_CONFLICT",
            "Idempotency-Key was already used with a different media_url.",
            status=409,
        )
    return _accepted_job_response(existing)


def _handle_create_job(request) -> JsonResponse:
    parsed = _parse_submission_request(request)
    if isinstance(parsed, JsonResponse):
        return parsed
    media_url, idempotency_key = parsed

    session_id = get_session_id(request)
    if session_id is None:
        return _error_response(
            "SESSION_REQUIRED",
            "Start a browser session before submitting a job.",
            status=400,
        )

    with transaction.atomic():
        _acquire_session_lock(session_id)

        if idempotency_key is not None:
            existing = (
                Job.objects.select_for_update()
                .filter(session_id=session_id, idempotency_key=idempotency_key)
                .first()
            )
            if existing is not None:
                return _idempotent_replay_response(existing, media_url)

        limit_error = _check_unfinished_job_limit(session_id)
        if limit_error is not None:
            return limit_error

        try:
            with transaction.atomic():
                job = Job.objects.create(
                    session_id=session_id,
                    media_url=media_url,
                    idempotency_key=idempotency_key,
                )
        except IntegrityError:
            if idempotency_key is None:
                raise
            existing = Job.objects.filter(
                session_id=session_id,
                idempotency_key=idempotency_key,
            ).first()
            if existing is None:
                raise
            return _idempotent_replay_response(existing, media_url)

    return _accepted_job_response(job)


@csrf_exempt
@require_POST
def start_session(request):
    """Set the session cookie before a submission can write a job."""
    # Require JSON, as job submission does, to prevent cross-origin form posts.
    if request.content_type != "application/json":
        return _error_response(
            "UNSUPPORTED_MEDIA_TYPE",
            "Content-Type must be application/json.",
            status=415,
        )
    ensure_job_session(request)
    get_token(request)  # Ask Django's middleware to send the CSRF cookie.
    return HttpResponse(status=204, headers={"Cache-Control": "no-store"})


def csrf_failure(request, reason=""):
    return _error_response("CSRF_FAILED", "Missing or invalid CSRF token.", status=403)


@require_http_methods(["GET", "POST"])
def jobs_collection(request):
    """List recent jobs for the current browser session or submit a new job."""
    if request.method == "GET":
        return _handle_list_jobs(request)
    return _handle_create_job(request)


def _get_accessible_job(request, job_id) -> Job | JsonResponse:
    job = Job.objects.filter(id=job_id).first()
    if job is None:
        return _error_response("JOB_NOT_FOUND", "Job not found.", status=404)

    if not authorize_job_access(request, job):
        return _error_response(
            "FORBIDDEN",
            "Missing or invalid tracking access for this job.",
            status=403,
        )

    return job


@require_safe
def job_detail(request, job_id):
    """Return the current status and metadata for a single job."""
    job = _get_accessible_job(request, job_id)
    if isinstance(job, JsonResponse):
        return job
    return JsonResponse(_serialize_job_detail(job), status=200)


def _resolve_caption_path(job: Job) -> Path | None:
    relative_path = Path("jobs") / str(job.id) / f"{job.id}.vtt"
    if job.caption_location != relative_path.as_posix():
        return None
    data_root = Path(settings.SCRIBEAR_DATA_DIR).resolve()
    expected_path = data_root / relative_path
    # Reject redirects to other jobs or files through symlinks.
    if expected_path.resolve() != expected_path or not expected_path.is_file():
        return None
    return expected_path


@require_safe
def job_result(request, job_id):
    """Download the generated WebVTT file for a completed job."""
    job = _get_accessible_job(request, job_id)
    if isinstance(job, JsonResponse):
        return job

    caption_path = None
    if job.state == Job.State.COMPLETED and job.caption_location:
        caption_path = _resolve_caption_path(job)
    if caption_path is None:
        return _error_response(
            "RESULT_NOT_AVAILABLE",
            "Captions are not available for this job.",
            status=409,
        )

    return FileResponse(
        caption_path.open("rb"),
        content_type="text/vtt; charset=utf-8",
        as_attachment=True,
        filename=f"{job.id}.vtt",
    )
