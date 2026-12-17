"""Background work, run by `manage.py procrastinate worker`.

Procrastinate keeps its queue in PostgreSQL, so a job is deferred in the same
transaction that creates its row, and a crashed worker's job is retried.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from captioning import MediaRejectedError, caption_file, download_audio
from django.conf import settings
from django.db import transaction
from procrastinate import JobContext, RetryStrategy
from procrastinate.contrib.django import app

from .models import Job

# Lumen and YouTube fail now and then. Cached chunks and the finished download
# survive a failure, so a retry repeats no finished work.
CAPTION_RETRIES = 2
RETRY_WAIT_SECONDS = 60
STALLED_JOB_CHECK_CRON = "*/5 * * * *"

DOWNLOAD_FAILED = "Could not download this video. It may be private or removed."
CAPTIONING_FAILED = "Could not generate captions for this video."


def submit(media_url: str) -> Job | None:
    """Return the video's live job, or queue a new one. None means the queue is full."""
    live = Job.objects.live()
    if (
        not live.filter(media_url=media_url).exists()
        and Job.objects.unfinished().count() >= settings.SCRIBEAR_MAX_UNFINISHED_JOBS
    ):
        return None
    with transaction.atomic():
        # get_or_create retries the lookup if a concurrent request won the insert.
        job, created = live.get_or_create(media_url=media_url)
        if created:
            caption_video.defer(job_id=str(job.id))
    return job


@contextmanager
def _failing_as(job: Job, message: str, *, last_attempt: bool) -> Iterator[None]:
    """Record message on the job if the last attempt fails, then re-raise."""
    try:
        yield
    except Exception:
        if last_attempt:
            job.fail(message)
        raise


@app.task(
    queue="captions",
    pass_context=True,
    retry=RetryStrategy(max_attempts=CAPTION_RETRIES, wait=RETRY_WAIT_SECONDS),
)
def caption_video(context: JobContext, job_id: str) -> None:
    job = Job.objects.get(pk=job_id)
    if job.is_finished:
        return
    # Retrying a stalled job counts as an attempt, so a job whose worker keeps
    # crashing also stops here.
    if context.job.attempts > CAPTION_RETRIES:
        job.fail(CAPTIONING_FAILED)
        return
    job.start()
    last_attempt = context.job.attempts == CAPTION_RETRIES
    with _failing_as(job, DOWNLOAD_FAILED, last_attempt=last_attempt):
        try:
            media = download_audio(job.media_url, job.directory)
        except MediaRejectedError as error:
            job.fail(str(error))
            return
    with _failing_as(job, CAPTIONING_FAILED, last_attempt=last_attempt):
        caption_file(media, job.caption_path)
    job.complete()


@app.periodic(cron=STALLED_JOB_CHECK_CRON)
@app.task(queueing_lock="retry_stalled_jobs", pass_context=True)
# Procrastinate passes every periodic task its scheduled time.
async def retry_stalled_jobs(context: JobContext, timestamp: int) -> None:  # noqa: ARG001
    """Requeue jobs whose worker stopped sending heartbeats, such as a killed container."""
    for job in await context.app.job_manager.get_stalled_jobs():
        await context.app.job_manager.retry_job(job)
