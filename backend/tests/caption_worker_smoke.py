"""Run caption jobs through Redis, including duplicate delivery and a killed job process."""

import io
import os
import signal
import tempfile
import wave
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


def make_job(data_dir, Job):
    job = Job.objects.create(session_id="worker-smoke", state=Job.State.QUEUED_CAPTIONING)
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
        assert release.wait(WORKER_WAIT_SECONDS), "First worker never received its release signal"
        return "hello [T:80]"

    enqueue(job)
    duplicate_id = enqueue(job)
    connections.close_all()
    workers = [
        context.Process(target=call_command, args=("run_caption_worker",), kwargs={"burst": True})
        for _ in range(2)
    ]
    first, second = workers
    with patch("captioning.lecture.timestamped_text", side_effect=transcription):
        try:
            first.start()
            assert started.wait(WORKER_WAIT_SECONDS), "First worker never reached transcription"
            second.start()
            second.join(WORKER_WAIT_SECONDS)
            assert second.exitcode == 0, "Duplicate worker did not finish while the first was active"
            duplicate = caption_queue().fetch_job(duplicate_id)
            assert duplicate.get_status() == JobStatus.FINISHED
            job.refresh_from_db()
            assert job.state == job.State.CAPTIONING
            assert job.captioning_attempts == 1
            release.set()
            first.join(WORKER_WAIT_SECONDS)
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
            with patch("captioning.lecture.timestamped_text", side_effect=fixed_transcription):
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
        assert failed.captioning_attempts == 2
        assert failed.caption_location is None
        assert not (data_dir / failed.relative_caption_path).exists()
        client = Client(HTTP_AUTHORIZATION=f"Bearer {sign_tracking_token(failed.pk)}")
        detail = client.get(reverse("job-detail", args=[failed.pk]))
        assert detail.status_code == 200
        assert detail.json() == {
            "job_id": str(failed.pk),
            "status": "failed",
            "result_url": None,
            "error": {
                "code": "CAPTIONING_FAILED",
                "message": "Could not generate captions for this job.",
            },
        }
        result = client.get(reverse("job-result", args=[failed.pk]))
        assert result.status_code == 409
        assert result.json()["error"]["code"] == "RESULT_NOT_AVAILABLE"
        print("RQ caption worker smoke test passed")
    finally:
        Job.objects.filter(pk__in=(regular.pk, interrupted.pk, failed.pk)).delete()


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scribear.settings")
    django.setup()
    jobs_root = Path(settings.SCRIBEAR_DATA_DIR) / "jobs"
    with tempfile.TemporaryDirectory(dir=jobs_root) as temp:
        data_dir = Path(temp)
        with override_settings(SCRIBEAR_DATA_DIR=data_dir, ALLOWED_HOSTS=["testserver"]):
            check_worker(data_dir)
