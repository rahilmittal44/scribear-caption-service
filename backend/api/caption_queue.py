import logging

from django.conf import settings
from django.db import close_old_connections, connections, transaction
from redis import Redis
from rq import Queue, Retry, get_current_job

from .caption_jobs import caption_lock, process_caption_job
from .models import Job

CAPTION_QUEUE = "captioning"
CAPTION_JOB_TIMEOUT_SECONDS = 60 * 60
CAPTION_JOB_RETRIES = 1

logger = logging.getLogger(__name__)


def caption_queue():
    return Queue(CAPTION_QUEUE, connection=Redis.from_url(settings.SCRIBEAR_REDIS_URL))


def enqueue_caption(job_id):
    return caption_queue().enqueue(
        run_caption_task,
        str(job_id),
        job_timeout=CAPTION_JOB_TIMEOUT_SECONDS,
        retry=Retry(max=CAPTION_JOB_RETRIES),
        on_failure=handle_caption_failure,
    )


def run_caption_task(job_id):
    task = get_current_job()
    return process_caption_job(
        job_id, from_queue=True, retry_pending=bool(task.retries_left)
    )


def handle_caption_failure(task, connection, exc_type, exc_value, traceback):
    _record_terminal_failure(task)


def handle_caption_process_exit(task, pid, status, resource_usage):
    logger.error(
        "Caption worker process %s exited with status %s during task %s",
        pid,
        status,
        task.id,
    )
    _record_terminal_failure(task)


def _record_terminal_failure(task):
    if task.retries_left:
        return
    close_old_connections()
    try:
        job_id = task.args[0]
        job_dir = Job.directory_for(job_id)
        if job_dir is None:
            _fail_if_captioning(job_id)
            return
        # Failure may be observed after another worker has taken over.
        with caption_lock(job_dir) as acquired:
            if acquired:
                _fail_if_captioning(job_id)
    finally:
        connections.close_all()


def _fail_if_captioning(job_id):
    with transaction.atomic():
        job = (
            Job.objects.select_for_update()
            .filter(pk=job_id, state__in=Job.CAPTIONING_STATES)
            .first()
        )
        if job is not None:
            job.fail_captioning()
