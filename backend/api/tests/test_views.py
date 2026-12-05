import uuid
from http import HTTPStatus

import pytest
from django.conf import settings as django_settings
from django.test import Client

from api.auth import sign_tracking_token
from api.models import Job
from api.tests.helpers import SAMPLE_VTT, VIDEO_URL, post_job, start_session, token_of

pytestmark = pytest.mark.django_db

CANONICAL_VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
OTHER_VIDEO_URL = "https://youtu.be/9bZkp7q19f0"
THIRD_VIDEO_URL = "https://youtu.be/3JZ_D3ELwOQ"
MAX_KEY_LENGTH = Job._meta.get_field("idempotency_key").max_length


def listed_ids(client: Client) -> list[str]:
    return [job["job_id"] for job in client.get("/api/jobs/").json()["jobs"]]


def content(response) -> bytes:
    return b"".join(response.streaming_content)


# Submission


def test_create_job_stores_canonical_url(browser):
    response = post_job(browser)

    assert response.status_code == HTTPStatus.ACCEPTED
    assert response.json()["status"] == "queued"
    assert "#token=" in response.json()["tracking_url"]
    job = Job.objects.get(id=response.json()["job_id"])
    assert job.media_url == CANONICAL_VIDEO_URL
    assert job.state == Job.State.QUEUED_ACQUISITION


def test_submission_requires_django_csrf_token():
    browser = Client(enforce_csrf_checks=True)
    assert django_settings.CSRF_COOKIE_NAME in start_session(browser).cookies

    blocked = browser.post(
        "/api/jobs/", data={"media_url": VIDEO_URL}, content_type="application/json"
    )

    assert blocked.status_code == HTTPStatus.FORBIDDEN
    assert blocked.json()["error"]["code"] == "CSRF_FAILED"
    assert not Job.objects.exists()
    assert post_job(browser).status_code == HTTPStatus.ACCEPTED


def test_session_setup_sets_cookie_without_creating_job():
    browser = Client(enforce_csrf_checks=True)

    non_json = browser.post("/api/session/", data={"example": "form"})

    assert non_json.status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    assert django_settings.SESSION_COOKIE_NAME not in browser.cookies
    assert django_settings.SESSION_COOKIE_NAME in start_session(browser).cookies
    assert not Job.objects.exists()


@pytest.mark.parametrize(
    "cookie", [None, "invalid"], ids=["no cookie", "forged cookie"]
)
def test_submit_without_session_creates_no_job(client, cookie):
    if cookie is not None:
        client.cookies[django_settings.SESSION_COOKIE_NAME] = cookie

    response = post_job(client, idempotency_key="submit-1")

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.json()["error"]["code"] == "SESSION_REQUIRED"
    assert not Job.objects.exists()


def test_retry_after_lost_first_response_returns_original_job():
    browser = Client(enforce_csrf_checks=True)
    retrying_browser = Client(enforce_csrf_checks=True)
    retrying_browser.cookies.update(start_session(browser).cookies)

    first = post_job(browser, idempotency_key="submit-1")
    # The retrying client only received the session setup response.
    retry = post_job(retrying_browser, idempotency_key="submit-1")

    assert first.status_code == retry.status_code == HTTPStatus.ACCEPTED
    assert retry.json() == first.json()
    assert Job.objects.count() == 1
    tracking_path = retry.json()["tracking_url"].split("#", 1)[0]
    tracked = Client().get(
        f"/api{tracking_path}/", headers={"Authorization": f"Bearer {token_of(retry)}"}
    )
    assert tracked.status_code == HTTPStatus.OK
    assert tracked.json()["job_id"] == retry.json()["job_id"]

    resubmission = post_job(retrying_browser, idempotency_key="submit-2")

    assert resubmission.status_code == HTTPStatus.ACCEPTED
    assert resubmission.json()["job_id"] != first.json()["job_id"]
    assert token_of(resubmission) != token_of(first)
    assert Job.objects.count() == 2
    # One job's token does not open another job.
    wrong_job = Client().get(
        f"/api/jobs/{resubmission.json()['job_id']}/",
        headers={"Authorization": f"Bearer {token_of(first)}"},
    )
    assert wrong_job.status_code == HTTPStatus.FORBIDDEN


def test_rejects_non_json_and_playlist_links(browser):
    non_json = browser.post("/api/jobs/", data={"media_url": VIDEO_URL})
    playlist = post_job(browser, "https://www.youtube.com/playlist?list=PL123")

    assert non_json.status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    assert playlist.status_code == HTTPStatus.BAD_REQUEST
    assert playlist.json()["error"]["code"] == "INVALID_MEDIA_URL"
    assert not Job.objects.exists()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param(b"\xff\xfe", "Request body must be valid JSON.", id="not utf-8"),
        pytest.param(b"{not json", "Request body must be valid JSON.", id="not json"),
        pytest.param(
            b'["x"]', "Request body must be a JSON object.", id="not an object"
        ),
    ],
)
def test_rejects_malformed_json_bodies(browser, body, message):
    response = browser.post("/api/jobs/", data=body, content_type="application/json")

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.json() == {"error": {"code": "INVALID_JSON", "message": message}}
    assert not Job.objects.exists()


def test_rejects_missing_media_url(browser):
    response = browser.post("/api/jobs/", data={}, content_type="application/json")

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.json()["error"] == {
        "code": "INVALID_MEDIA_URL",
        "message": "Enter a supported public YouTube video URL.",
    }


@pytest.mark.parametrize(
    "key", ["   ", "k" * (MAX_KEY_LENGTH + 1)], ids=["blank", "too long"]
)
def test_rejects_blank_or_oversized_idempotency_key(browser, key):
    response = post_job(browser, idempotency_key=key)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.json()["error"]["code"] == "INVALID_IDEMPOTENCY_KEY"
    assert not Job.objects.exists()


@pytest.mark.parametrize("method", ["head", "put", "delete"])
def test_jobs_collection_allows_only_get_and_post(browser, method):
    response = getattr(browser, method)("/api/jobs/")

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED


def test_oversized_body_returns_json_413(browser):
    response = browser.post(
        "/api/jobs/",
        data=b"x" * (django_settings.DATA_UPLOAD_MAX_MEMORY_SIZE + 1),
        content_type="application/json",
    )

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert not Job.objects.exists()


def test_idempotency_replay_and_conflict(browser, settings):
    settings.SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION = 1
    first = post_job(browser, CANONICAL_VIDEO_URL, "submit-1")

    # Replaying with the same key and an equivalent link succeeds even at the limit.
    replay = post_job(browser, VIDEO_URL, "submit-1")
    # Reusing the key for a different video conflicts.
    conflict = post_job(browser, OTHER_VIDEO_URL, "submit-1")

    assert first.status_code == replay.status_code == HTTPStatus.ACCEPTED
    assert replay.json()["job_id"] == first.json()["job_id"]
    assert Job.objects.count() == 1
    assert conflict.status_code == HTTPStatus.CONFLICT
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_unfinished_job_limit_and_slot_release(browser, settings):
    settings.SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION = 2
    first = post_job(browser, VIDEO_URL)
    assert post_job(browser, OTHER_VIDEO_URL).status_code == HTTPStatus.ACCEPTED

    over_limit = post_job(browser, THIRD_VIDEO_URL)

    assert over_limit.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert over_limit.json()["error"]["code"] == "TOO_MANY_UNFINISHED_JOBS"
    # Completing one job frees a slot.
    Job.objects.filter(id=first.json()["job_id"]).update(state=Job.State.COMPLETED)
    assert post_job(browser, THIRD_VIDEO_URL).status_code == HTTPStatus.ACCEPTED


def test_completed_jobs_do_not_count_toward_the_limit(browser, settings):
    jobs_past_the_limit = settings.SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION + 1
    for _ in range(jobs_past_the_limit):
        response = post_job(browser)
        assert response.status_code == HTTPStatus.ACCEPTED
        Job.objects.filter(id=response.json()["job_id"]).update(
            state=Job.State.COMPLETED
        )

    assert Job.objects.count() == jobs_past_the_limit


# Listing and session


def test_recent_jobs_are_isolated_per_session():
    client_a, client_b = Client(), Client()
    empty = client_a.get("/api/jobs/")
    start_session(client_a)
    start_session(client_b)

    job_a = post_job(client_a).json()["job_id"]
    job_b = post_job(client_b, OTHER_VIDEO_URL).json()["job_id"]

    assert empty.status_code == HTTPStatus.OK
    assert empty.json() == {"jobs": []}
    assert listed_ids(client_a) == [job_a]
    assert listed_ids(client_b) == [job_b]


def test_each_visit_renews_session_cookie_and_keeps_jobs(browser):
    job_id = post_job(browser).json()["job_id"]

    listing = browser.get("/api/jobs/")

    renewed = listing.cookies[django_settings.SESSION_COOKIE_NAME]
    assert renewed["max-age"] == django_settings.SESSION_COOKIE_AGE
    assert [job["job_id"] for job in listing.json()["jobs"]] == [job_id]


def test_session_setup_on_a_later_visit_keeps_the_jobs(browser):
    job_id = post_job(browser).json()["job_id"]

    start_session(browser)

    listed = browser.get("/api/jobs/").json()["jobs"]
    assert [job["job_id"] for job in listed] == [job_id]


def test_job_list_includes_each_shareable_tracking_link(browser):
    created = post_job(browser).json()

    listed = browser.get("/api/jobs/").json()["jobs"]

    assert listed[0]["tracking_url"] == created["tracking_url"]


# Access to one job


@pytest.mark.parametrize(
    ("same_browser", "authorization", "expected"),
    [
        pytest.param(True, None, HTTPStatus.OK, id="submitting session"),
        pytest.param(False, None, HTTPStatus.FORBIDDEN, id="other browser"),
        pytest.param(
            True, "Bearer wrong", HTTPStatus.OK, id="bad token, submitting session"
        ),
        pytest.param(
            False, "Bearer wrong", HTTPStatus.FORBIDDEN, id="bad token, other browser"
        ),
        pytest.param(False, "Bearer {token}", HTTPStatus.OK, id="token, other browser"),
        pytest.param(False, "Token {token}", HTTPStatus.FORBIDDEN, id="wrong scheme"),
        pytest.param(
            False, "Bearer {token} extra", HTTPStatus.FORBIDDEN, id="extra part"
        ),
        pytest.param(False, "Bearer", HTTPStatus.FORBIDDEN, id="scheme only"),
    ],
)
def test_job_detail_access(browser, same_browser, authorization, expected):
    created = post_job(browser)
    requester = browser if same_browser else Client()
    headers = {}
    if authorization is not None:
        headers["Authorization"] = authorization.format(token=token_of(created))

    response = requester.get(f"/api/jobs/{created.json()['job_id']}/", headers=headers)

    assert response.status_code == expected


def test_token_in_query_string_opens_job_without_cookie(browser):
    created = post_job(browser)

    response = Client().get(
        f"/api/jobs/{created.json()['job_id']}/", {"token": token_of(created)}
    )

    assert response.status_code == HTTPStatus.OK


def test_unknown_job_returns_404(browser):
    assert browser.get(f"/api/jobs/{uuid.uuid4()}/").status_code == HTTPStatus.NOT_FOUND


def test_failed_job_exposes_safe_error_only(browser):
    job = Job.objects.get(id=post_job(browser).json()["job_id"])
    job.state = Job.State.FAILED
    job.failed_stage = Job.Stage.ACQUISITION
    job.error_code = "VIDEO_UNAVAILABLE"
    job.error_message = "This video is unavailable."
    job.save()

    response = browser.get(f"/api/jobs/{job.id}/")

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {
        "job_id": str(job.id),
        "status": "failed",
        "tracking_url": f"/jobs/{job.id}#token={sign_tracking_token(job.id)}",
        "result_url": None,
        "error": {"code": "VIDEO_UNAVAILABLE", "message": "This video is unavailable."},
    }


# Caption download


@pytest.fixture
def completed(browser, data_dir):
    """A completed job with its caption file on disk, and the response that created it."""
    created = post_job(browser)
    job = Job.objects.get(id=created.json()["job_id"])
    caption = data_dir / "jobs" / str(job.id) / f"{job.id}.vtt"
    caption.parent.mkdir(parents=True)
    caption.write_text(SAMPLE_VTT)
    job.state = Job.State.COMPLETED
    job.caption_location = f"jobs/{job.id}/{job.id}.vtt"
    job.save()
    return job, created


def test_result_is_unavailable_until_completed(browser, data_dir):
    job_id = post_job(browser).json()["job_id"]

    response = browser.get(f"/api/jobs/{job_id}/result/")

    assert response.status_code == HTTPStatus.CONFLICT


def test_result_downloads_with_token_header_or_link_alone(completed):
    job, created = completed
    other_browser = Client(headers={"Authorization": f"Bearer {token_of(created)}"})

    download = other_browser.get(f"/api/jobs/{job.id}/result/")
    detail = other_browser.get(f"/api/jobs/{job.id}/").json()
    # The link alone downloads the file, with no cookie or header.
    linked = Client().get(detail["result_url"])

    assert download.status_code == HTTPStatus.OK
    assert download["Content-Type"] == "text/vtt; charset=utf-8"
    assert f'filename="{job.id}.vtt"' in download["Content-Disposition"]
    assert content(download) == SAMPLE_VTT.encode()
    assert detail["status"] == "completed"
    assert detail["tracking_url"] == created.json()["tracking_url"]
    assert detail["result_url"].startswith(f"/api/jobs/{job.id}/result/?token=")
    assert linked.status_code == HTTPStatus.OK
    assert content(linked) == SAMPLE_VTT.encode()


def _other_jobs_caption(data_dir):
    other_id = uuid.uuid4()
    caption = data_dir / "jobs" / str(other_id) / f"{other_id}.vtt"
    caption.parent.mkdir(parents=True)
    caption.write_text(SAMPLE_VTT)
    return caption


@pytest.mark.parametrize(
    "location",
    [
        pytest.param(lambda job, data_dir: "../../etc/passwd", id="parent directory"),
        pytest.param(
            lambda job, data_dir: str(
                data_dir / "jobs" / str(job.id) / f"{job.id}.vtt"
            ),
            id="absolute path",
        ),
        pytest.param(
            lambda job, data_dir: _other_jobs_caption(data_dir)
            .relative_to(data_dir)
            .as_posix(),
            id="another job's file",
        ),
    ],
)
def test_result_refuses_caption_paths_outside_the_job(
    browser, completed, data_dir, location
):
    job, _ = completed
    job.caption_location = location(job, data_dir)
    job.save()

    response = browser.get(f"/api/jobs/{job.id}/result/")

    assert response.status_code == HTTPStatus.CONFLICT


def test_result_refuses_a_symlinked_caption(browser, completed, data_dir):
    job, _ = completed
    caption = data_dir / job.caption_location
    caption.unlink()
    caption.symlink_to(_other_jobs_caption(data_dir))

    response = browser.get(f"/api/jobs/{job.id}/result/")

    assert response.status_code == HTTPStatus.CONFLICT
