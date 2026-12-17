from http import HTTPStatus
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import reverse

from api.models import Job
from api.tests.helpers import OTHER_VIDEO_URL, SAMPLE_VTT, VIDEO_URL, deferred_job_ids
from api.validators import INVALID_MEDIA_URL_MESSAGE
from api.views import QUEUE_FULL_MESSAGE

pytestmark = pytest.mark.django_db


def submit(client: Client, media_url: str = VIDEO_URL):
    return client.post("/", {"media_url": media_url})


def test_home_page_shows_the_form_and_no_jobs_yet(client):
    response = client.get("/")

    assert response.status_code == HTTPStatus.OK
    assert b"Caption a YouTube video" in response.content
    assert b"csrfmiddlewaretoken" in response.content
    assert b"No jobs yet" in response.content


def test_home_page_answers_head_requests(client):
    # Uptime monitors and CI's header check send HEAD.
    assert client.head("/").status_code == HTTPStatus.OK


def test_submitting_a_video_queues_a_job_and_opens_its_page(client):
    response = submit(client, "youtu.be/dQw4w9WgXcQ")

    job = Job.objects.get()
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == job.get_absolute_url()
    assert job.media_url == VIDEO_URL
    assert job.status == Job.Status.QUEUED
    assert deferred_job_ids() == [str(job.id)]


def test_submitting_the_same_video_again_reuses_its_job(client):
    first = submit(client)
    again = submit(client, "https://www.youtube.com/embed/dQw4w9WgXcQ")

    assert again["Location"] == first["Location"]
    assert Job.objects.count() == 1
    assert len(deferred_job_ids()) == 1


def test_a_failed_video_can_be_submitted_again(client):
    failed = Job.objects.create(media_url=VIDEO_URL, status=Job.Status.FAILED)

    submit(client)

    retry = Job.objects.exclude(pk=failed.pk).get()
    assert deferred_job_ids() == [str(retry.id)]


def test_an_invalid_link_shows_the_error_and_queues_nothing(client):
    response = submit(client, "https://example.com/watch?v=dQw4w9WgXcQ")

    assert response.status_code == HTTPStatus.OK
    assert INVALID_MEDIA_URL_MESSAGE.encode() in response.content
    assert not Job.objects.exists()


def test_a_full_queue_turns_new_videos_away_but_not_queued_ones(client, settings):
    settings.SCRIBEAR_MAX_UNFINISHED_JOBS = 1
    queued = Job.objects.create(media_url=OTHER_VIDEO_URL)

    turned_away = submit(client)
    same_video = submit(client, OTHER_VIDEO_URL)

    assert QUEUE_FULL_MESSAGE.encode() in turned_away.content
    assert same_video["Location"] == queued.get_absolute_url()
    assert Job.objects.count() == 1


def test_lists_this_browsers_recent_jobs_newest_first(client, settings):
    settings.SCRIBEAR_RECENT_JOBS_LIMIT = 2
    for media_url in (VIDEO_URL, OTHER_VIDEO_URL, "https://youtu.be/9bZkp7q19f0"):
        submit(client, media_url)
    submit(client, OTHER_VIDEO_URL)  # Moves back to the top, listed once.

    listed = client.get("/").context["recent_jobs"]

    assert [job.media_url for job in listed] == [
        "https://www.youtube.com/watch?v=9bZkp7q19f0",
        OTHER_VIDEO_URL,
    ]
    assert not Client().get("/").context["recent_jobs"]


@pytest.mark.parametrize(
    ("status", "headline", "refreshes"),
    [
        (Job.Status.QUEUED, b"Waiting in line", True),
        (Job.Status.PROCESSING, b"Creating your captions", True),
        (Job.Status.COMPLETED, b"Your captions are ready", False),
        (Job.Status.FAILED, b"We couldn\xe2\x80\x99t caption this video", False),
    ],
)
def test_job_page_shows_the_status_and_refreshes_until_finished(
    client, status, headline, refreshes
):
    job = Job.objects.create(media_url=VIDEO_URL, status=status, error="Too long.")

    page = client.get(job.get_absolute_url()).content

    assert headline in page
    assert (b'http-equiv="refresh"' in page) is refreshes
    assert (b"captions.vtt" in page) is (status == Job.Status.COMPLETED)
    assert (b"Too long." in page) is (status == Job.Status.FAILED)


def test_job_links_carry_a_signature(client):
    job = Job.objects.create(media_url=VIDEO_URL)

    assert job.get_absolute_url().startswith(f"/jobs/{job.id}:")


@pytest.mark.parametrize("suffix", ["", "captions.vtt"])
@pytest.mark.parametrize("signature", ["", ":forged"])
def test_a_job_id_without_its_signature_opens_nothing(client, signature, suffix):
    job = Job.objects.create(media_url=VIDEO_URL, status=Job.Status.COMPLETED)
    job.directory.mkdir(parents=True)
    job.caption_path.write_text(SAMPLE_VTT)

    response = client.get(f"/jobs/{job.id}{signature}/{suffix}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_unknown_job_page_is_not_found(client):
    response = client.get(reverse("job", kwargs={"pk": uuid4()}))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_downloads_the_captions_of_a_completed_job(client):
    job = Job.objects.create(media_url=VIDEO_URL, status=Job.Status.COMPLETED)
    job.directory.mkdir(parents=True)
    job.caption_path.write_text(SAMPLE_VTT)

    response = client.get(reverse("captions", kwargs={"pk": job.id}))

    assert response.status_code == HTTPStatus.OK
    assert response["Content-Type"] == "text/vtt; charset=utf-8"
    assert response["Content-Disposition"] == f'attachment; filename="{job.id}.vtt"'
    assert b"".join(response.streaming_content).decode() == SAMPLE_VTT


@pytest.mark.parametrize("status", [Job.Status.PROCESSING, Job.Status.COMPLETED])
def test_no_captions_before_completion_or_without_the_file(client, status):
    job = Job.objects.create(media_url=VIDEO_URL, status=status)

    response = client.get(reverse("captions", kwargs={"pk": job.id}))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_a_submission_without_the_csrf_token_is_refused():
    response = Client(enforce_csrf_checks=True).post("/", {"media_url": VIDEO_URL})

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert b"This form has expired" in response.content
    assert not Job.objects.exists()


def test_pages_send_a_referrer_only_to_this_site(client):
    # With no-referrer, browsers send "Origin: null" on the form post and the
    # CSRF check refuses every submission.
    assert client.get("/")["Referrer-Policy"] == "same-origin"


def test_health_reports_a_reachable_database(client):
    response = client.get("/health/")

    assert response.status_code == HTTPStatus.OK
    assert response.content == b"ok"
