"""Exercise caption delivery, recovery, and backlog draining through Redis."""

import io
import os
import signal
import tempfile
import wave
from http import HTTPStatus
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch

import django
from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test import Client, override_settings
from django.urls import reverse

EXPECTED_VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nhello\n"
SAMPLE_RATE_HZ = 16_000
PCM_SAMPLE_BYTES = 2
WORKER_WAIT_SECONDS = 15
# A burst worker exits only after RQ's Redis listener thread stops, which can
# take one full 60-second poll. Wait longer than that for any worker exit.
WORKER_SHUTDOWN_TIMEOUT_SECONDS = 90
BACKLOG_WORKERS = 2
INITIAL_BACKLOG_JOBS = 20
LATE_ARRIVAL_JOBS = 5
# The first attempt plus the caption queue's single automatic retry.
MAX_CAPTIONING_ATTEMPTS = 2


def make_job(data_dir, job_model):
    job = job_model.objects.create(
        session_id="worker-smoke", state=job_model.State.QUEUED_CAPTIONING
    )
    audio = data_dir / job.relative_job_dir / "audio.wav"
    audio.parent.mkdir(parents=True)
    with wave.open(str(audio), "wb") as wav:
        wav.setparams((1, PCM_SAMPLE_BYTES, SAMPLE_RATE_HZ, 0, "NONE", ""))
        wav.writeframes(bytes(PCM_SAMPLE_BYTES * SAMPLE_RATE_HZ))
    job.media_location = audio.relative_to(data_dir).as_posix()
    job.save(update_fields=["media_location"])
    return job


def enqueue(job):
    output = io.StringIO()
    call_command("enqueue_caption", str(job.pk), stdout=output)
    return output.getvalue().strip()


def check_duplicate_delivery(job):
    from api.caption_queue import caption_queue
    from rq.job import JobStatus

    context = get_context("fork")
    started = context.Event()
    release = context.Event()

    def transcription(audio, key):
        started.set()
        # Hold the job until the duplicate worker has fully exited.
        assert release.wait(WORKER_SHUTDOWN_TIMEOUT_SECONDS), (
            "First worker never received its release signal"
        )
        return "hello [T:80]"

    enqueue(job)
    duplicate_id = enqueue(job)
    connections.close_all()
    workers = [
        context.Process(
            target=call_command, args=("run_caption_worker",), kwargs={"burst": True}
        )
        for _ in range(2)
    ]
    first, second = workers
    with patch("captioning.lecture.timestamped_text", side_effect=transcription):
        try:
            first.start()
            assert started.wait(WORKER_WAIT_SECONDS), (
                "First worker never reached transcription"
            )
            second.start()
            second.join(WORKER_SHUTDOWN_TIMEOUT_SECONDS)
            assert second.exitcode == 0, (
                "Duplicate worker did not finish while the first was active"
            )
            duplicate = caption_queue().fetch_job(duplicate_id)
            assert duplicate.get_status() == JobStatus.FINISHED
            job.refresh_from_db()
            assert job.state == job.State.CAPTIONING
            assert job.captioning_attempts == 1
            release.set()
            first.join(WORKER_SHUTDOWN_TIMEOUT_SECONDS)
            assert first.exitcode == 0
        finally:
            release.set()
            for worker in workers:
                if worker.is_alive():
                    worker.terminate()
                    worker.join(WORKER_WAIT_SECONDS)


def check_worker(data_dir):
    from api.auth import sign_tracking_token
    from api.models import Job

    regular = make_job(data_dir, Job)
    interrupted = make_job(data_dir, Job)
    failed = make_job(data_dir, Job)
    crash_marker = data_dir / "attempt-interrupted"

    def fixed_transcription(audio, key):
        if Job.objects.filter(pk=failed.pk, state=Job.State.CAPTIONING).exists():
            raise RuntimeError("private provider diagnostics")
        if (
            Job.objects.filter(pk=interrupted.pk, state=Job.State.CAPTIONING).exists()
            and not crash_marker.exists()
        ):
            crash_marker.touch()
            os.kill(os.getpid(), signal.SIGKILL)
        return "hello [T:80]"

    try:
        with patch.dict(os.environ, {"LUMEN_API_KEY": "offline-worker-smoke"}):
            check_duplicate_delivery(regular)
            enqueue(interrupted)
            enqueue(failed)
            connections.close_all()
            with patch(
                "captioning.lecture.timestamped_text", side_effect=fixed_transcription
            ):
                call_command("run_caption_worker", burst=True)

        assert crash_marker.is_file()
        for job, attempts in ((regular, 1), (interrupted, 2)):
            job.refresh_from_db()
            assert job.state == Job.State.COMPLETED
            assert job.captioning_attempts == attempts
            assert job.caption_location == job.relative_caption_path.as_posix()
            assert (data_dir / job.caption_location).read_text() == EXPECTED_VTT

        failed.refresh_from_db()
        assert failed.state == Job.State.FAILED
        assert failed.captioning_attempts == MAX_CAPTIONING_ATTEMPTS
        assert failed.caption_location is None
        assert not (data_dir / failed.relative_caption_path).exists()
        client = Client(HTTP_AUTHORIZATION=f"Bearer {sign_tracking_token(failed.pk)}")
        detail = client.get(reverse("job-detail", args=[failed.pk]))
        assert detail.status_code == HTTPStatus.OK
        assert detail.json() == {
            "job_id": str(failed.pk),
            "status": "failed",
            "tracking_url": f"{failed.tracking_path}#token={sign_tracking_token(failed.pk)}",
            "result_url": None,
            "error": {
                "code": "CAPTIONING_FAILED",
                "message": "Could not generate captions for this job.",
            },
        }
        result = client.get(reverse("job-result", args=[failed.pk]))
        assert result.status_code == HTTPStatus.CONFLICT
        assert result.json()["error"]["code"] == "RESULT_NOT_AVAILABLE"
        print("RQ caption worker smoke test passed")
    finally:
        Job.objects.filter(pk__in=(regular.pk, interrupted.pk, failed.pk)).delete()


def check_backlog(data_dir):
    from api.caption_queue import caption_queue
    from api.models import Job
    from rq import get_current_job
    from rq.job import JobStatus

    initial = [make_job(data_dir, Job) for _ in range(INITIAL_BACKLOG_JOBS)]
    later = [make_job(data_dir, Job) for _ in range(LATE_ARRIVAL_JOBS)]
    jobs = initial + later
    retry_job = initial[-1]
    parked_jobs = {str(job.pk) for job in initial[:BACKLOG_WORKERS]}
    queue = caption_queue()
    context = get_context("fork")
    both_started = context.Event()
    release = context.Event()
    activity_lock = context.Lock()
    active = context.Value("i", 0, lock=False)
    peak = context.Value("i", 0, lock=False)

    def transcription(audio, key):
        task = get_current_job()
        job_id = task.args[0]
        with activity_lock:
            active.value += 1
            peak.value = max(peak.value, active.value)
            if active.value == BACKLOG_WORKERS:
                both_started.set()
        try:
            if job_id in parked_jobs:
                assert release.wait(WORKER_WAIT_SECONDS), "Workers were never released"
            if job_id == str(retry_job.pk) and task.retries_left:
                raise RuntimeError("Simulated temporary transcription failure")
            return f"Job [T:40] {job_id} [T:80]"
        finally:
            with activity_lock:
                active.value -= 1

    workers = [
        context.Process(
            target=call_command, args=("run_caption_worker",), kwargs={"burst": True}
        )
        for _ in range(BACKLOG_WORKERS)
    ]
    try:
        initial_tasks = [enqueue(job) for job in initial]
        connections.close_all()
        with (
            patch.dict(os.environ, {"LUMEN_API_KEY": "offline-worker-smoke"}),
            patch("captioning.lecture.timestamped_text", side_effect=transcription),
        ):
            for worker in workers:
                worker.start()

            assert both_started.wait(WORKER_WAIT_SECONDS), (
                "Both workers must reach transcription"
            )
            running = set(queue.started_job_registry.get_job_ids(cleanup=False))
            assert running == set(initial_tasks[:BACKLOG_WORKERS]), (
                "Unexpected initial active jobs"
            )
            waiting = initial_tasks[BACKLOG_WORKERS:]
            assert queue.get_job_ids() == waiting, (
                "Initial backlog is missing or out of order"
            )

            late_tasks = [enqueue(job) for job in later]
            assert set(queue.started_job_registry.get_job_ids(cleanup=False)) == running
            assert queue.get_job_ids() == waiting + late_tasks, (
                "Late arrivals must join the backlog"
            )
            release.set()

            for worker in workers:
                worker.join(WORKER_SHUTDOWN_TIMEOUT_SECONDS)
                assert worker.exitcode == 0, (
                    "Worker failed or did not drain the backlog"
                )

        assert peak.value == BACKLOG_WORKERS
        assert active.value == 0
        assert not queue.get_job_ids(), "Queue still has waiting jobs"
        assert not queue.started_job_registry.get_job_ids(cleanup=False), (
            "Queue still has active jobs"
        )
        for job, task_id in zip(jobs, initial_tasks + late_tasks, strict=True):
            assert queue.fetch_job(task_id).get_status() == JobStatus.FINISHED, task_id
            job.refresh_from_db()
            assert job.state == Job.State.COMPLETED, job.pk
            assert job.captioning_attempts == (2 if job.pk == retry_job.pk else 1), (
                job.pk
            )
            assert job.caption_location == job.relative_caption_path.as_posix(), job.pk
            output = (data_dir / job.caption_location).read_text()
            assert output.startswith("WEBVTT\n"), job.pk
            assert str(job.pk) in output, job.pk
        print(
            f"RQ backlog drained {len(jobs)} jobs with {BACKLOG_WORKERS} workers, including late arrivals and a retry"
        )
    finally:
        release.set()
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(WORKER_WAIT_SECONDS)
        Job.objects.filter(pk__in=[job.pk for job in jobs]).delete()


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scribear.settings")
    django.setup()
    jobs_root = Path(settings.SCRIBEAR_DATA_DIR) / "jobs"
    with tempfile.TemporaryDirectory(dir=jobs_root) as temp:
        data_dir = Path(temp)
        with override_settings(
            SCRIBEAR_DATA_DIR=data_dir, ALLOWED_HOSTS=["testserver"]
        ):
            check_worker(data_dir)
            check_backlog(data_dir)
