import logging
from http import HTTPStatus
from io import StringIO
from unittest.mock import Mock

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from api.auth import sign_tracking_token
from api.caption_jobs import process_caption_job
from api.models import Job
from api.tests.helpers import SAMPLE_VTT

pytestmark = pytest.mark.django_db

FAILURE_MESSAGE = "Could not generate captions for this job."


@pytest.fixture
def job(data_dir):
    """A job whose media is in place and which is waiting for captioning."""
    job = Job.objects.create(
        session_id="caption-test",
        media_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        state=Job.State.QUEUED_CAPTIONING,
    )
    media = data_dir / "jobs" / str(job.id) / "audio.wav"
    media.parent.mkdir(parents=True)
    media.touch()
    job.media_location = media.relative_to(data_dir).as_posix()
    job.save(update_fields=["media_location"])
    return job


@pytest.fixture
def caption_file(monkeypatch):
    """Stand in for Lumen, so no test calls the real service."""
    fake = Mock()
    monkeypatch.setattr("api.caption_jobs.caption_file", fake)
    return fake


def run_command(job):
    call_command("caption_job", str(job.id), stdout=StringIO())
    job.refresh_from_db()


def test_completes_job_and_serves_vtt(job, data_dir, caption_file, client):
    job_dir = data_dir / "jobs" / str(job.id)
    output = job_dir / f"{job.id}.vtt"

    def write_vtt(_media, vtt_path):
        job.refresh_from_db()
        assert job.state == Job.State.CAPTIONING
        assert job.caption_location is None
        # A queued retry finds this run holding the job's lock and steps aside.
        assert process_caption_job(job.id, from_queue=True) is None
        vtt_path.write_text(SAMPLE_VTT)
        return vtt_path

    caption_file.side_effect = write_vtt
    run_command(job)

    caption_file.assert_called_once_with(job_dir / "audio.wav", output)
    assert job.state == Job.State.COMPLETED
    assert job.captioning_attempts == 1
    assert job.caption_location == output.relative_to(data_dir).as_posix()
    assert job.finished_at is not None
    response = client.get(
        reverse("job-result", args=[job.id]),
        headers={"Authorization": f"Bearer {sign_tracking_token(job.id)}"},
    )
    assert response.status_code == HTTPStatus.OK
    assert b"".join(response.streaming_content) == SAMPLE_VTT.encode()


def test_captioning_failure_can_be_retried(job, caption_file, caplog, monkeypatch):
    # The "api" logger does not propagate to the root logger, where caplog listens.
    monkeypatch.setattr(logging.getLogger("api"), "propagate", True)
    caption_file.side_effect = RuntimeError("provider details")

    with pytest.raises(CommandError, match=FAILURE_MESSAGE):
        run_command(job)

    # Operators get the provider error in the log; the job keeps a generic one.
    assert str(job.id) in caplog.text
    assert "provider details" in caplog.text
    job.refresh_from_db()
    assert job.state == Job.State.FAILED
    assert job.failed_stage == Job.Stage.CAPTIONING
    assert job.error_code == "CAPTIONING_FAILED"
    assert job.error_message == FAILURE_MESSAGE
    assert job.caption_location is None
    assert job.finished_at is not None

    caption_file.side_effect = lambda _media, vtt_path: vtt_path.write_text(SAMPLE_VTT)
    run_command(job)

    assert job.state == Job.State.COMPLETED
    assert job.captioning_attempts == 2
    assert job.failed_stage is None
    assert job.error_message is None


def test_rejects_job_already_captioning(job, caption_file):
    job.state = Job.State.CAPTIONING
    job.save(update_fields=["state"])

    with pytest.raises(CommandError, match="Job is not ready for captioning."):
        run_command(job)

    caption_file.assert_not_called()


@pytest.mark.parametrize("absolute", [False, True], ids=["missing", "absolute"])
def test_rejects_missing_or_absolute_media_location(
    job, data_dir, caption_file, absolute
):
    # Stored paths are relative to /data, so an absolute one is never trusted.
    job.media_location = str(data_dir / job.media_location) if absolute else ""
    job.save(update_fields=["media_location"])

    with pytest.raises(CommandError, match="Job must point to an existing media file"):
        run_command(job)

    caption_file.assert_not_called()


def test_rejects_media_outside_job_directory(job, data_dir, caption_file):
    other_media = data_dir / "other.wav"
    other_media.touch()
    media = data_dir / job.media_location
    media.unlink()
    media.symlink_to(other_media)

    with pytest.raises(CommandError, match="Job must point to an existing media file"):
        run_command(job)

    job.refresh_from_db()
    assert job.state == Job.State.QUEUED_CAPTIONING
    caption_file.assert_not_called()
