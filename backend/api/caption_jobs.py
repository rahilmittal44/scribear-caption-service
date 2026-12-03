import logging
import os
from contextlib import contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
from pathlib import Path
from uuid import UUID

from captioning import caption_file
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from api.models import Job

CAPTION_FAILURE_MESSAGE = "Could not generate captions for this job."

logger = logging.getLogger(__name__)


class CaptionJobError(Exception):
    pass


def process_caption_job(job_id, *, from_queue=False, retry_pending=False):
    try:
        job_id = UUID(str(job_id))
    except ValueError:
        raise CaptionJobError("Job ID must be a UUID.") from None

    data_dir = Path(settings.SCRIBEAR_DATA_DIR).resolve()
    job_dir = data_dir / "jobs" / str(job_id)
    if job_dir.resolve() != job_dir or not job_dir.is_dir():
        if not Job.objects.filter(pk=job_id).exists():
            raise CaptionJobError("Job not found.")
        raise CaptionJobError("Job must point to an existing media file in its job directory.")

    with caption_lock(job_dir) as acquired:
        if acquired:
            return _caption_job(job_id, data_dir, from_queue, retry_pending)
        if from_queue:
            return None
        raise CaptionJobError("Job is not ready for captioning.")


@contextmanager
def caption_lock(job_dir):
    # The shared media volume provides a lock that the OS releases on process exit.
    fd = os.open(job_dir, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            flock(fd, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)


def _caption_job(job_id, data_dir, from_queue, retry_pending):
    jobs = Job.objects.filter(pk=job_id)
    with transaction.atomic():
        job = jobs.select_for_update().first()
        if job is None:
            raise CaptionJobError("Job not found.")
        queued = job.state in (Job.State.QUEUED_CAPTIONING, Job.State.RETRY_WAIT_CAPTIONING)
        failed_captioning = (
            job.state == Job.State.FAILED and job.failed_stage == Job.Stage.CAPTIONING
        )
        if from_queue and job.state == Job.State.COMPLETED:
            return None
        interrupted = from_queue and job.state == Job.State.CAPTIONING
        if not (queued or failed_captioning or interrupted):
            raise CaptionJobError("Job is not ready for captioning.")

        media_path = data_dir / (job.media_location or "")
        job_dir = data_dir / job.relative_job_dir
        output = data_dir / job.relative_caption_path
        if (
            Path(job.media_location or "").is_absolute()
            or not media_path.is_relative_to(job_dir)
            or media_path == output
            or media_path.resolve() != media_path
            or not media_path.is_file()
        ):
            raise CaptionJobError("Job must point to an existing media file in its job directory.")
        if output.is_symlink():
            raise CaptionJobError("Job output paths must be inside the job directory.")

        # Publish the attempt before calling Lumen.
        jobs.update(
            state=Job.State.CAPTIONING,
            captioning_attempts=job.captioning_attempts + 1,
            failed_stage=None,
            error_code=None,
            error_message=None,
            caption_location=None,
            finished_at=None,
            updated_at=timezone.now(),
        )

    try:
        caption_file(media_path, output)
    except (Exception, KeyboardInterrupt):
        # Provider and FFmpeg errors can contain details that must stay private,
        # so record them in the server log and give the user a generic message.
        logger.exception(
            "Captioning failed for job %s (attempt %s, retry pending: %s)",
            job_id,
            job.captioning_attempts + 1,
            retry_pending,
        )
        if retry_pending:
            jobs.update(state=Job.State.RETRY_WAIT_CAPTIONING, updated_at=timezone.now())
        else:
            mark_caption_failed(jobs)
        raise CaptionJobError(CAPTION_FAILURE_MESSAGE) from None

    finished_at = timezone.now()
    jobs.update(
        state=Job.State.COMPLETED,
        caption_location=job.relative_caption_path.as_posix(),
        finished_at=finished_at,
        updated_at=finished_at,
    )
    return job.relative_caption_path.as_posix()


def mark_caption_failed(jobs):
    finished_at = timezone.now()
    jobs.update(
        state=Job.State.FAILED,
        failed_stage=Job.Stage.CAPTIONING,
        error_code="CAPTIONING_FAILED",
        error_message=CAPTION_FAILURE_MESSAGE,
        finished_at=finished_at,
        updated_at=finished_at,
    )
