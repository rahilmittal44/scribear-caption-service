"""Run caption jobs through Redis, including duplicate delivery and a killed job process."""

import io
import os
import signal
import tempfile
import wave
from pathlib import Path
from unittest.mock import patch

import django

from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test import override_settings

EXPECTED_VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nhello\n"
SAMPLE_RATE_HZ = 16_000
PCM_SAMPLE_BYTES = 2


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


def check_worker(data_dir):
    from api.models import Job

    regular = make_job(data_dir, Job)
    interrupted = make_job(data_dir, Job)
    crash_marker = data_dir / "attempt-interrupted"

    def fixed_transcription(audio, key):
        if Job.objects.filter(pk=interrupted.pk, state=Job.State.CAPTIONING).exists():
            if not crash_marker.exists():
                crash_marker.touch()
                os.kill(os.getpid(), signal.SIGKILL)
        return "hello [T:80]"

    try:
        for job in (regular, regular, interrupted):
            call_command("enqueue_caption", str(job.pk), stdout=io.StringIO())
        connections.close_all()
        with (
            patch.dict(os.environ, {"LUMEN_API_KEY": "offline-worker-smoke"}),
            patch("captioning.lecture.timestamped_text", side_effect=fixed_transcription),
        ):
            call_command("run_caption_worker", burst=True)

        assert crash_marker.is_file()
        for job, attempts in ((regular, 1), (interrupted, 2)):
            job.refresh_from_db()
            assert job.state == Job.State.COMPLETED
            assert job.captioning_attempts == attempts
            assert job.caption_location == job.relative_caption_path.as_posix()
            assert (data_dir / job.caption_location).read_text() == EXPECTED_VTT
        print("RQ caption worker smoke test passed")
    finally:
        Job.objects.filter(pk__in=(regular.pk, interrupted.pk)).delete()


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scribear.settings")
    django.setup()
    jobs_root = Path(settings.SCRIBEAR_DATA_DIR) / "jobs"
    with tempfile.TemporaryDirectory(dir=jobs_root) as temp:
        data_dir = Path(temp)
        with override_settings(SCRIBEAR_DATA_DIR=data_dir):
            check_worker(data_dir)
