"""Probe RQ recovery across a full worker container failure."""

import argparse
import os
from http import HTTPStatus
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch

import django
from caption_worker_smoke import (
    EXPECTED_VTT,
    MAX_CAPTIONING_ATTEMPTS,
    enqueue,
    make_job,
)
from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test import Client
from django.urls import reverse
from rq.job import JobStatus

# Leave time for RQ's default heartbeat expiry and container startup.
EXPIRY_WAIT_SECONDS = 150
START_WAIT_SECONDS = 20
POLL_INTERVAL_SECONDS = 1
PARK_SECONDS = EXPIRY_WAIT_SECONDS + START_WAIT_SECONDS
FIXED_TRANSCRIPTION = "hello [T:80]"


def wait_for(condition, timeout_seconds, message):
    deadline = monotonic() + timeout_seconds
    while monotonic() < deadline:
        if condition():
            return
        sleep(POLL_INTERVAL_SECONDS)
    raise AssertionError(message)


def run(action, job_id, task_id):
    from api.auth import sign_tracking_token
    from api.caption_queue import caption_queue
    from api.models import Job

    data_dir = Path(settings.SCRIBEAR_DATA_DIR)
    if action == "seed":
        job = make_job(data_dir, Job)
        print(job.pk, enqueue(job))
        return

    job = Job.objects.get(pk=job_id)
    queue = caption_queue()
    registry = queue.started_job_registry
    marker = data_dir / job.relative_job_dir / "waiting-at-transcription"

    if action == "wait-started":
        wait_for(
            marker.is_file, START_WAIT_SECONDS, "Worker never reached transcription"
        )
        job.refresh_from_db()
        assert job.state == Job.State.CAPTIONING and job.captioning_attempts == 1
        assert task_id in registry.get_job_ids(cleanup=False)
        print("First worker reached transcription and registered its execution")
        return

    if action == "wait-expired":
        start = monotonic()
        wait_for(
            lambda: task_id in registry.get_expired_job_ids(),
            EXPIRY_WAIT_SECONDS,
            "RQ heartbeat did not expire after the container was killed",
        )
        assert queue.fetch_job(task_id).get_status() == JobStatus.STARTED
        print(
            f"Abandoned execution became eligible for cleanup after {monotonic() - start:.1f}s"
        )
        return

    def transcription(audio, key):
        if action == "park":
            marker.touch()
            sleep(PARK_SECONDS)
            raise AssertionError("Worker container was not killed")
        return FIXED_TRANSCRIPTION

    connections.close_all()
    with (
        patch.dict(os.environ, {"LUMEN_API_KEY": "offline-worker-recovery"}),
        patch("captioning.lecture.timestamped_text", side_effect=transcription),
    ):
        call_command("run_caption_worker", burst=True)

    assert action == "recover", "The first worker should die with its container"
    job.refresh_from_db()
    assert (
        job.state == Job.State.COMPLETED
        and job.captioning_attempts == MAX_CAPTIONING_ATTEMPTS
    )
    assert queue.fetch_job(task_id).get_status() == JobStatus.FINISHED
    assert task_id not in registry.get_job_ids(cleanup=False)
    assert task_id not in queue.get_job_ids()
    vtt = data_dir / job.relative_caption_path
    assert job.caption_location == job.relative_caption_path.as_posix()
    assert list(vtt.parent.glob("*.vtt")) == [vtt]
    assert vtt.read_text() == EXPECTED_VTT

    client = Client(
        headers={
            "Host": "localhost",
            "Authorization": f"Bearer {sign_tracking_token(job.pk)}",
        }
    )
    response = client.get(reverse("job-result", args=[job.pk]))
    assert response.status_code == HTTPStatus.OK
    assert b"".join(response.streaming_content) == EXPECTED_VTT.encode()
    print(
        "Replacement worker recovered the abandoned task and published one downloadable VTT"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("seed", "park", "wait-started", "wait-expired", "recover")
    )
    parser.add_argument("job_id", nargs="?")
    parser.add_argument("task_id", nargs="?")
    args = parser.parse_args()
    if args.action != "seed" and not (args.job_id and args.task_id):
        parser.error("job_id and task_id are required for this action")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scribear.settings")
    django.setup()
    run(args.action, args.job_id, args.task_id)
