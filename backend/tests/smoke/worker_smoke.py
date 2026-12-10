"""Run real Procrastinate workers on PostgreSQL, with YouTube and Lumen stubbed.

Run inside the caption-worker container:
    python worker_smoke.py            # caption a job, then recover a killed worker
    python worker_smoke.py hang       # (internal) a worker that hangs mid-job
"""

import asyncio
import os
import secrets
import signal
import string
import subprocess
import sys
import time
import wave
from contextlib import AbstractContextManager
from pathlib import Path
from unittest.mock import Mock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scribear.settings")
django.setup()

from api.models import Job  # noqa: E402  # Django must be set up first.
from api.tasks import retry_stalled_jobs, submit  # noqa: E402
from procrastinate.contrib.django import app  # noqa: E402
from procrastinate.contrib.django.django_connector import DjangoConnector  # noqa: E402

SAMPLE_RATE_HZ = 16_000
# Procrastinate treats a worker as dead 30 s after its last heartbeat.
STALLED_AFTER_SECONDS = 35
WAIT_SECONDS = 60
# Longer than the test runs, so the worker is killed mid-job.
HANG_SECONDS = 3600
EXPECTED_VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nhello\n"
ID_CHARACTERS = string.ascii_letters + string.digits
VIDEO_ID_LENGTH = 11


def new_video_url() -> str:
    video_id = "".join(secrets.choice(ID_CHARACTERS) for _ in range(VIDEO_ID_LENGTH))
    return f"https://www.youtube.com/watch?v={video_id}"


def fake_download(_url: str, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    media = directory / "media.wav"
    with wave.open(str(media), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE_HZ)
        out.writeframes(bytes(2 * SAMPLE_RATE_HZ))
    return media


def worker_connection() -> AbstractContextManager[object]:
    """Swap in the worker's own PostgreSQL connection, as `manage.py procrastinate`
    does: the Django connector can defer jobs but cannot run a worker."""
    assert isinstance(app.connector, DjangoConnector)
    return app.replace_connector(app.connector.get_worker_connector())


def run_worker() -> None:
    """Work until the queue is empty, as `manage.py procrastinate worker` would."""
    with (
        worker_connection(),
        patch("api.tasks.download_audio", fake_download),
        patch("captioning.lecture.timestamped_text", Mock(return_value="hello [T:80]")),
        patch.dict(os.environ, {"LUMEN_API_KEY": "offline-smoke-test"}),
    ):
        app.run_worker(wait=False, install_signal_handlers=False, listen_notify=False)


def wait_for(job: Job, status: Job.Status) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        job.refresh_from_db()
        if job.status == status:
            return
        time.sleep(1)
    raise AssertionError(f"{job} never reached {status}")


def assert_captioned(job: Job) -> None:
    job.refresh_from_db()
    assert job.status == Job.Status.COMPLETED, job
    assert job.caption_path.read_text() == EXPECTED_VTT


def caption_a_job() -> None:
    job = submit(new_video_url())
    assert job is not None
    run_worker()
    assert_captioned(job)
    print("Worker captioned a queued job")


def recover_a_killed_worker() -> None:
    job = submit(new_video_url())
    assert job is not None
    hung = subprocess.Popen([sys.executable, __file__, "hang"])  # noqa: S603  # This script, with a fixed argument.
    wait_for(job, Job.Status.PROCESSING)
    hung.send_signal(signal.SIGKILL)
    hung.wait()
    time.sleep(STALLED_AFTER_SECONDS)

    with worker_connection():
        asyncio.run(retry_stalled())
    run_worker()
    assert_captioned(job)
    print("A killed worker's job was retried and captioned")


async def retry_stalled() -> None:
    async with app.open_async():
        await retry_stalled_jobs(Mock(app=app), timestamp=0)


def hang() -> None:
    with (
        worker_connection(),
        patch(
            "api.tasks.download_audio",
            Mock(side_effect=lambda *_: time.sleep(HANG_SECONDS)),
        ),
    ):
        app.run_worker(wait=False, install_signal_handlers=False, listen_notify=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["hang"]:
        hang()
    else:
        caption_a_job()
        recover_a_killed_worker()
