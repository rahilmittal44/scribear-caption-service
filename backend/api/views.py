from http import HTTPStatus
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from .forms import JobForm
from .models import Job
from .tasks import submit

QUEUE_FULL_MESSAGE = "Too many videos are waiting. Try again in a few minutes."
# The browser's session cookie lists the jobs it submitted, newest first.
RECENT_JOBS_KEY = "recent_jobs"


@require_http_methods(["GET", "HEAD", "POST"])
def home(request: HttpRequest) -> HttpResponse:
    form = JobForm(request.POST or None)
    if form.is_valid():
        job = submit(form.cleaned_data["media_url"])
        if job is not None:
            _remember(request, job)
            return redirect(job)
        form.add_error("media_url", QUEUE_FULL_MESSAGE)
    recent_jobs = Job.objects.filter(id__in=request.session.get(RECENT_JOBS_KEY, []))
    return render(request, "api/home.html", {"form": form, "recent_jobs": recent_jobs})


def _remember(request: HttpRequest, job: Job) -> None:
    """Put job first in the browser's recent jobs."""
    older = [i for i in request.session.get(RECENT_JOBS_KEY, []) if i != str(job.id)]
    limit = settings.SCRIBEAR_RECENT_JOBS_LIMIT
    request.session[RECENT_JOBS_KEY] = [str(job.id), *older][:limit]


@require_safe
def captions(_request: HttpRequest, pk: UUID) -> FileResponse:
    job = get_object_or_404(Job, pk=pk, status=Job.Status.COMPLETED)
    if not job.caption_path.is_file():
        raise Http404
    return FileResponse(
        job.caption_path.open("rb"),
        as_attachment=True,
        filename=job.caption_path.name,
        content_type="text/vtt; charset=utf-8",
    )


@require_safe
def health(_request: HttpRequest) -> HttpResponse:
    try:
        connection.ensure_connection()
    except DatabaseError:
        return HttpResponse("unavailable", status=HTTPStatus.SERVICE_UNAVAILABLE)
    return HttpResponse("ok")
