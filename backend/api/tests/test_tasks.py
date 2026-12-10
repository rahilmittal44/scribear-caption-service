import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from captioning import MediaRejectedError

from api.models import Job
from api.tasks import (
    CAPTION_RETRIES,
    CAPTIONING_FAILED,
    DOWNLOAD_FAILED,
    caption_video,
    retry_stalled_jobs,
)
from api.tests.helpers import VIDEO_URL

pytestmark = pytest.mark.django_db


@pytest.fixture
def job():
    return Job.objects.create(media_url=VIDEO_URL)


@pytest.fixture
def download(monkeypatch, job):
    media = job.directory / "media.m4a"
    mock = Mock(return_value=media)
    monkeypatch.setattr("api.tasks.download_audio", mock)
    return mock


@pytest.fixture
def caption(monkeypatch):
    mock = Mock()
    monkeypatch.setattr("api.tasks.caption_file", mock)
    return mock


def run(job: Job, attempts: int = 0) -> Job:
    """Run the task as the worker would on the given attempt."""
    caption_video(Mock(job=Mock(attempts=attempts)), str(job.id))
    job.refresh_from_db()
    return job


def test_downloads_then_captions_the_video(job, download, caption):
    assert run(job).status == Job.Status.COMPLETED
    download.assert_called_once_with(VIDEO_URL, job.directory)
    caption.assert_called_once_with(download.return_value, job.caption_path)


def test_a_rejected_video_fails_at_once_with_the_reason(job, download, caption):
    download.side_effect = MediaRejectedError("Too long.")

    failed = run(job)

    assert (failed.status, failed.error) == (Job.Status.FAILED, "Too long.")
    caption.assert_not_called()


@pytest.mark.parametrize(
    ("step", "message"),
    [("download", DOWNLOAD_FAILED), ("caption", CAPTIONING_FAILED)],
)
def test_a_failure_is_retried_and_recorded_on_the_last_attempt(
    request, job, download, caption, step, message
):
    request.getfixturevalue(step).side_effect = RuntimeError("Lumen HTTP 500")

    with pytest.raises(RuntimeError):
        run(job)
    assert Job.objects.get().status == Job.Status.PROCESSING

    with pytest.raises(RuntimeError):
        run(job, attempts=CAPTION_RETRIES)
    failed = Job.objects.get()
    assert (failed.status, failed.error) == (Job.Status.FAILED, message)


def test_a_job_whose_worker_keeps_crashing_stops(job, download):
    failed = run(job, attempts=CAPTION_RETRIES + 1)

    assert (failed.status, failed.error) == (Job.Status.FAILED, CAPTIONING_FAILED)
    download.assert_not_called()


@pytest.mark.parametrize("status", [Job.Status.COMPLETED, Job.Status.FAILED])
def test_a_finished_job_is_left_alone(job, download, status):
    job.status = status
    job.save()

    assert run(job).status == status
    download.assert_not_called()


def test_requeues_the_jobs_of_a_dead_worker():
    stalled = [object(), object()]
    manager = Mock(
        get_stalled_jobs=AsyncMock(return_value=stalled), retry_job=AsyncMock()
    )

    asyncio.run(retry_stalled_jobs(Mock(app=Mock(job_manager=manager)), timestamp=0))

    assert [call.args[0] for call in manager.retry_job.await_args_list] == stalled
