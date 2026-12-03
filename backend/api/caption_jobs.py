import logging
import os
from contextlib import contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
from uuid import UUID

from captioning import caption_file
from django.db import transaction

from api.models import Job

MEDIA_ERROR = "Job must point to an existing media file in its job directory."
NOT_READY_ERROR = "Job is not ready for captioning."

logger = logging.getLogger(__name__)


class CaptionJobError(Exception):
    pass


def process_caption_job(job_id, *, from_queue=False, retry_pending=False):
    try:
        job_id = UUID(str(job_id))
    except ValueError:
        raise CaptionJobError("Job ID must be a UUID.") from None

    job_dir = Job.directory_for(job_id)
    if job_dir is None:
        if not Job.objects.filter(pk=job_id).exists():
            raise CaptionJobError("Job not found.")
        raise CaptionJobError(MEDIA_ERROR)

    with caption_lock(job_dir) as acquired:
        if acquired:
            return _caption_job(job_id, from_queue, retry_pending)
        if from_queue:
            return None
        raise CaptionJobError(NOT_READY_ERROR)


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


def _ready_for_captioning(job, from_queue):
    if job.state in (Job.State.QUEUED_CAPTIONING, Job.State.RETRY_WAIT_CAPTIONING):
        return True
    if job.state == Job.State.FAILED and job.failed_stage == Job.Stage.CAPTIONING:
        return True
    # A queued retry can find the job still CAPTIONING after its worker died.
    return from_queue and job.state == Job.State.CAPTIONING


def _caption_job(job_id, from_queue, retry_pending):
    with transaction.atomic():
        job = Job.objects.select_for_update().filter(pk=job_id).first()
        if job is None:
            raise CaptionJobError("Job not found.")
        if from_queue and job.state == Job.State.COMPLETED:
            return None
        if not _ready_for_captioning(job, from_queue):
            raise CaptionJobError(NOT_READY_ERROR)

        media_path = job.media_path()
        if media_path is None:
            raise CaptionJobError(MEDIA_ERROR)
        output = job.caption_output_path()
        if output is None:
            raise CaptionJobError("Job output paths must be inside the job directory.")

        # Publish the attempt before calling Lumen.
        job.start_captioning()

    try:
        caption_file(media_path, output)
    except (Exception, KeyboardInterrupt):
        # Provider and FFmpeg errors can contain details that must stay private,
        # so record them in the server log and give the user a generic message.
        logger.exception(
            "Captioning failed for job %s (attempt %s, retry pending: %s)",
            job_id,
            job.captioning_attempts,
            retry_pending,
        )
        if retry_pending:
            job.wait_to_retry_captioning()
        else:
            job.fail_captioning()
        raise CaptionJobError(Job.CAPTION_FAILURE_MESSAGE) from None

    job.complete_captioning()
    return job.caption_location
