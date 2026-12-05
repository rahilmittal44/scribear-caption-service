"""Check that queued caption jobs survive a graceful Redis restart."""

import argparse
import json
import os
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch

import django
from caption_worker_smoke import enqueue, make_job
from django.conf import settings
from django.core.management import call_command
from django.db import connections
from rq import get_current_job
from rq.job import JobStatus

QUEUED_JOB_COUNT = 4
WORKER_COUNT = 2
WORKER_SYNC_TIMEOUT_SECONDS = 20
# Allow RQ's 60-second Redis listener poll to finish during shutdown.
DRAIN_TIMEOUT_SECONDS = 90


def seed(queue, data_dir, job_model):
    assert not queue.get_job_ids(), "The persistence test needs an empty caption queue"
    assert not queue.started_job_registry.get_job_ids(cleanup=False)
    assert queue.connection.info("persistence")["aof_enabled"] == 1
    jobs = [make_job(data_dir, job_model) for _ in range(QUEUED_JOB_COUNT)]
    tasks = [enqueue(job) for job in jobs]
    assert queue.get_job_ids() == tasks
    print(
        json.dumps(
            {
                "redis_run_id": queue.connection.info("server")["run_id"],
                "job_ids": [str(job.pk) for job in jobs],
                "task_ids": tasks,
            }
        )
    )


def drain_after_restart(queue, data_dir, job_model, fixture):
    assert queue.connection.info("server")["run_id"] != fixture["redis_run_id"], (
        "Redis server process did not restart"
    )
    job_ids, task_ids = fixture["job_ids"], fixture["task_ids"]
    assert queue.get_job_ids() == task_ids, (
        "Queued task IDs or their order changed on restart"
    )
    assert not queue.started_job_registry.get_job_ids(cleanup=False)
    for job_id, task_id in zip(job_ids, task_ids, strict=True):
        task = queue.fetch_job(task_id)
        assert task.get_status() == JobStatus.QUEUED
        assert task.args == (job_id,)
    print(f"Redis retained all {len(task_ids)} queued tasks in their original order")

    context = get_context("fork")
    first_wave = set(job_ids[:WORKER_COUNT])
    both_running = context.Barrier(WORKER_COUNT, timeout=WORKER_SYNC_TIMEOUT_SECONDS)

    def fixed_transcription(audio, key):
        job_id = get_current_job().args[0]
        if job_id in first_wave:
            both_running.wait()
        return f"Job [T:40] {job_id} [T:80]"

    connections.close_all()
    workers = [
        context.Process(
            target=call_command, args=("run_caption_worker",), kwargs={"burst": True}
        )
        for _ in range(WORKER_COUNT)
    ]
    try:
        with (
            patch.dict(os.environ, {"LUMEN_API_KEY": "offline-redis-restart"}),
            patch(
                "captioning.lecture.timestamped_text", side_effect=fixed_transcription
            ),
        ):
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(DRAIN_TIMEOUT_SECONDS)
                assert worker.exitcode == 0, (
                    "A worker failed to drain the restored queue"
                )

        assert not queue.get_job_ids(), "Redis still has queued work"
        assert not queue.started_job_registry.get_job_ids(cleanup=False), (
            "Redis still has active work"
        )
        for job_id, task_id in zip(job_ids, task_ids, strict=True):
            job = job_model.objects.get(pk=job_id)
            assert job.state == job_model.State.COMPLETED, job_id
            assert job.captioning_attempts == 1, job_id
            assert queue.fetch_job(task_id).get_status() == JobStatus.FINISHED
            assert job.caption_location == job.relative_caption_path.as_posix()
            vtt = (data_dir / job.caption_location).read_text()
            assert vtt == f"WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nJob {job_id}\n", (
                job_id
            )
        print(
            f"Two workers completed all {len(job_ids)} restored jobs on their first attempt"
        )
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(WORKER_SYNC_TIMEOUT_SECONDS)
        job_model.objects.filter(pk__in=job_ids).delete()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "drain"))
    parser.add_argument("fixture", nargs="?", type=json.loads)
    args = parser.parse_args()
    if args.action == "drain" and args.fixture is None:
        parser.error("drain requires the JSON printed by seed")

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scribear.settings")
    django.setup()
    from api.caption_queue import caption_queue
    from api.models import Job

    data_dir = Path(settings.SCRIBEAR_DATA_DIR)
    queue = caption_queue()
    if args.action == "seed":
        seed(queue, data_dir, Job)
    else:
        drain_after_restart(queue, data_dir, Job, args.fixture)


if __name__ == "__main__":
    main()
