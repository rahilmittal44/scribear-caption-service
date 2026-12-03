import json
import tempfile
import uuid
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase, override_settings

from .models import Job
from .validators import InvalidMediaUrlError, normalize_youtube_url


class NormalizeYouTubeUrlTests(TestCase):
    def test_accepts_and_canonicalizes_supported_youtube_urls(self):
        expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        valid_urls = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "http://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL12345",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?si=abc",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
        ]
        for url in valid_urls:
            with self.subTest(url=url):
                self.assertEqual(normalize_youtube_url(url), expected)

    def test_rejects_invalid_and_unsupported_urls(self):
        invalid_urls = [
            "",
            None,
            123,
            "not a url",
            "ftp://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://vimeo.com/123456",
            "https://www.youtube.com/playlist?list=PL12345",
            "https://www.youtube.com/watch?v=too_short",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ%0A",
            "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ/extra",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=9bZkp7q19f0",
            "https://www.youtube.com/channel/dQw4w9WgXcQ",
        ]
        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(InvalidMediaUrlError):
                    normalize_youtube_url(url)


class JobsApiTests(TestCase):
    def setUp(self):
        self._start_session(self.client)

    def _start_session(self, client: Client):
        response = client.post(
            "/api/session/", data={}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 204)
        return response

    def _post_job(
        self,
        client: Client,
        media_url: str,
        idempotency_key: str | None = None,
    ):
        headers = {}
        csrf_cookie = client.cookies.get(settings.CSRF_COOKIE_NAME)
        if csrf_cookie is not None:
            headers["HTTP_X_CSRFTOKEN"] = csrf_cookie.value
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return client.post(
            "/api/jobs/",
            data=json.dumps({"media_url": media_url}),
            content_type="application/json",
            **headers,
        )

    def test_create_job_stores_canonical_url(self):
        response = self._post_job(
            self.client,
            "https://youtu.be/dQw4w9WgXcQ",
        )
        self.assertEqual(response.status_code, 202)
        payload = response.json()
        self.assertEqual(payload["status"], "queued")
        self.assertIn("#token=", payload["tracking_url"])

        job_id = payload["job_id"]
        job = Job.objects.get(id=job_id)
        self.assertEqual(job.media_url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(job.state, Job.State.QUEUED_ACQUISITION)

    def test_submission_requires_django_csrf_token(self):
        browser = Client(enforce_csrf_checks=True)
        setup = self._start_session(browser)
        self.assertIn(settings.CSRF_COOKIE_NAME, setup.cookies)
        media_url = "https://youtu.be/dQw4w9WgXcQ"
        blocked = browser.post(
            "/api/jobs/", data={"media_url": media_url}, content_type="application/json"
        )
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()["error"]["code"], "CSRF_FAILED")
        self.assertEqual(Job.objects.count(), 0)
        self.assertEqual(self._post_job(browser, media_url).status_code, 202)

    def test_session_setup_sets_cookie_without_creating_job(self):
        browser = Client(enforce_csrf_checks=True)
        non_json = browser.post("/api/session/", data={"example": "form"})
        self.assertEqual(non_json.status_code, 415)
        cookie_name = settings.SESSION_COOKIE_NAME
        self.assertNotIn(cookie_name, browser.cookies)
        self.assertIn(cookie_name, self._start_session(browser).cookies)
        self.assertNotIn(cookie_name, self._start_session(browser).cookies)
        self.assertEqual(Job.objects.count(), 0)

    def test_submit_without_session_creates_no_job(self):
        browser = Client()
        for cookie in (None, "invalid"):
            with self.subTest(cookie=cookie):
                if cookie is not None:
                    browser.cookies[settings.SESSION_COOKIE_NAME] = cookie
                response = self._post_job(
                    browser, "https://youtu.be/dQw4w9WgXcQ", "submit-1"
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "SESSION_REQUIRED")
                self.assertEqual(Job.objects.count(), 0)

    def test_retry_after_lost_first_response_returns_original_job(self):
        browser = Client(enforce_csrf_checks=True)
        retrying_browser = Client(enforce_csrf_checks=True)
        retrying_browser.cookies.update(self._start_session(browser).cookies)
        media_url = "https://youtu.be/dQw4w9WgXcQ"

        first = self._post_job(browser, media_url, "submit-1")
        self.assertEqual(first.status_code, 202)
        # The retrying client only received the session setup response.
        retry = self._post_job(retrying_browser, media_url, "submit-1")
        self.assertEqual(retry.status_code, 202)
        self.assertEqual(retry.json()["job_id"], first.json()["job_id"])
        self.assertEqual(retry.json()["tracking_url"], first.json()["tracking_url"])
        self.assertEqual(Job.objects.count(), 1)
        path, token = retry.json()["tracking_url"].split("#token=", 1)
        tracked_job = Client().get(f"/api{path}/", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(tracked_job.status_code, 200)
        self.assertEqual(tracked_job.json()["job_id"], retry.json()["job_id"])

        resubmission = self._post_job(retrying_browser, media_url, "submit-2")
        self.assertEqual(resubmission.status_code, 202)
        self.assertNotEqual(resubmission.json()["job_id"], first.json()["job_id"])
        self.assertNotEqual(
            resubmission.json()["tracking_url"].split("#token=", 1)[1],
            first.json()["tracking_url"].split("#token=", 1)[1],
        )
        self.assertEqual(Job.objects.count(), 2)
        other_job_id = resubmission.json()["job_id"]
        wrong_job = Client().get(
            f"/api/jobs/{other_job_id}/", HTTP_AUTHORIZATION=f"Bearer {token}"
        )
        self.assertEqual(wrong_job.status_code, 403)

    def test_create_job_rejects_invalid_url_and_non_json(self):
        non_json = self.client.post("/api/jobs/", data={"media_url": "abc"})
        self.assertEqual(non_json.status_code, 415)

        bad_url = self._post_job(
            self.client, "https://www.youtube.com/playlist?list=PL123"
        )
        self.assertEqual(bad_url.status_code, 400)
        self.assertEqual(bad_url.json()["error"]["code"], "INVALID_MEDIA_URL")
        self.assertEqual(Job.objects.count(), 0)

    def test_rejects_malformed_json_bodies(self):
        cases = {
            b"\xff\xfe": "Request body must be valid JSON.",
            b"{not json": "Request body must be valid JSON.",
            b'["https://youtu.be/dQw4w9WgXcQ"]': "Request body must be a JSON object.",
        }
        for body, message in cases.items():
            with self.subTest(body=body):
                response = self.client.post(
                    "/api/jobs/", data=body, content_type="application/json"
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json(),
                    {"error": {"code": "INVALID_JSON", "message": message}},
                )
        self.assertEqual(Job.objects.count(), 0)

    def test_rejects_missing_media_url(self):
        response = self.client.post(
            "/api/jobs/", data={}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"],
            {
                "code": "INVALID_MEDIA_URL",
                "message": "Enter a supported public YouTube video URL.",
            },
        )

    def test_rejects_blank_or_oversized_idempotency_key(self):
        too_long = "k" * (Job._meta.get_field("idempotency_key").max_length + 1)
        for key in ("   ", too_long):
            with self.subTest(key=key):
                response = self._post_job(
                    self.client, "https://youtu.be/dQw4w9WgXcQ", idempotency_key=key
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["error"]["code"], "INVALID_IDEMPOTENCY_KEY"
                )
        self.assertEqual(Job.objects.count(), 0)

    def test_jobs_collection_allows_only_get_and_post(self):
        for method in ("head", "put", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)("/api/jobs/")
                self.assertEqual(response.status_code, 405)

    def test_oversized_body_returns_json_413(self):
        response = self.client.post(
            "/api/jobs/",
            data=b"x" * (settings.DATA_UPLOAD_MAX_MEMORY_SIZE + 1),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["error"]["code"], "PAYLOAD_TOO_LARGE")
        self.assertEqual(Job.objects.count(), 0)

    @override_settings(SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION=1)
    def test_idempotency_replay_and_conflict(self):
        first = self._post_job(
            self.client,
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            idempotency_key="submit-1",
        )
        self.assertEqual(first.status_code, 202)
        job_id = first.json()["job_id"]

        # Replaying with the same key and equivalent URL succeeds even at cap.
        replay = self._post_job(
            self.client,
            "https://youtu.be/dQw4w9WgXcQ",
            idempotency_key="submit-1",
        )
        self.assertEqual(replay.status_code, 202)
        self.assertEqual(replay.json()["job_id"], job_id)
        self.assertEqual(Job.objects.count(), 1)

        # Reusing the same key with a different video conflicts.
        conflict = self._post_job(
            self.client,
            "https://www.youtube.com/watch?v=9bZkp7q19f0",
            idempotency_key="submit-1",
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["error"]["code"], "IDEMPOTENCY_KEY_CONFLICT")

    def test_recent_jobs_are_isolated_per_session(self):
        client_a = Client()
        client_b = Client()

        empty = client_a.get("/api/jobs/")
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json(), {"jobs": []})

        self._start_session(client_a)
        self._start_session(client_b)
        res_a = self._post_job(client_a, "https://youtu.be/dQw4w9WgXcQ")
        res_b = self._post_job(client_b, "https://youtu.be/9bZkp7q19f0")

        list_a = client_a.get("/api/jobs/").json()["jobs"]
        list_b = client_b.get("/api/jobs/").json()["jobs"]

        self.assertEqual([item["job_id"] for item in list_a], [res_a.json()["job_id"]])
        self.assertEqual([item["job_id"] for item in list_b], [res_b.json()["job_id"]])

    def test_job_detail_authorizes_bearer_or_session_cookie(self):
        create_res = self._post_job(self.client, "https://youtu.be/dQw4w9WgXcQ")
        job_id = create_res.json()["job_id"]
        token = create_res.json()["tracking_url"].split("#token=", 1)[1]

        # Same browser session without Authorization header is allowed.
        same_session = self.client.get(f"/api/jobs/{job_id}/")
        self.assertEqual(same_session.status_code, 200)
        self.assertEqual(same_session.json()["status"], "queued")

        # Separate browser without token or matching cookie is rejected.
        anon = Client()
        forbidden = anon.get(f"/api/jobs/{job_id}/")
        self.assertEqual(forbidden.status_code, 403)

        # Explicit bad Bearer token is rejected even on the owning session.
        bad_bearer = self.client.get(
            f"/api/jobs/{job_id}/",
            HTTP_AUTHORIZATION="Bearer wrong-token",
        )
        self.assertEqual(bad_bearer.status_code, 403)

        # Valid Bearer token works from a separate browser without cookies.
        with_bearer = anon.get(
            f"/api/jobs/{job_id}/",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(with_bearer.status_code, 200)
        self.assertEqual(with_bearer.json()["job_id"], job_id)

        # Malformed Authorization headers are rejected even on the owning session.
        for header in (f"Token {token}", f"Bearer {token} extra", "Bearer"):
            with self.subTest(header=header):
                malformed = self.client.get(
                    f"/api/jobs/{job_id}/", HTTP_AUTHORIZATION=header
                )
                self.assertEqual(malformed.status_code, 403)

        # Unknown job ID returns 404.
        missing = self.client.get(f"/api/jobs/{uuid.uuid4()}/")
        self.assertEqual(missing.status_code, 404)

    def test_failed_job_exposes_safe_error_only(self):
        create_res = self._post_job(self.client, "https://youtu.be/dQw4w9WgXcQ")
        job = Job.objects.get(id=create_res.json()["job_id"])
        job.state = Job.State.FAILED
        job.failed_stage = Job.Stage.ACQUISITION
        job.error_code = "VIDEO_UNAVAILABLE"
        job.error_message = "This video is unavailable."
        job.save()

        res = self.client.get(f"/api/jobs/{job.id}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json(),
            {
                "job_id": str(job.id),
                "status": "failed",
                "result_url": None,
                "error": {
                    "code": "VIDEO_UNAVAILABLE",
                    "message": "This video is unavailable.",
                },
            },
        )

    def test_result_download_requires_completed_and_safe_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(SCRIBEAR_DATA_DIR=Path(tmpdir)):
                create_res = self._post_job(self.client, "https://youtu.be/dQw4w9WgXcQ")
                job_id = create_res.json()["job_id"]
                token = create_res.json()["tracking_url"].split("#token=", 1)[1]

                # Queued job returns 409.
                not_ready = self.client.get(f"/api/jobs/{job_id}/result/")
                self.assertEqual(not_ready.status_code, 409)

                job = Job.objects.get(id=job_id)
                vtt_dir = Path(tmpdir) / "jobs" / str(job.id)
                vtt_dir.mkdir(parents=True, exist_ok=True)
                vtt_file = vtt_dir / f"{job.id}.vtt"
                vtt_file.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHi\n")

                job.state = Job.State.COMPLETED
                job.caption_location = f"jobs/{job.id}/{job.id}.vtt"
                job.save()

                anon = Client()
                download = anon.get(
                    f"/api/jobs/{job_id}/result/",
                    HTTP_AUTHORIZATION=f"Bearer {token}",
                )
                self.assertEqual(download.status_code, 200)
                self.assertEqual(download["Content-Type"], "text/vtt; charset=utf-8")
                self.assertIn(
                    f'filename="{job_id}.vtt"', download["Content-Disposition"]
                )
                self.assertIn(b"WEBVTT", b"".join(download.streaming_content))
                detail = anon.get(
                    f"/api/jobs/{job_id}/", HTTP_AUTHORIZATION=f"Bearer {token}"
                )
                self.assertEqual(detail.json()["status"], "completed")
                self.assertEqual(
                    detail.json()["result_url"], f"/api/jobs/{job_id}/result/"
                )

                other_job_id = uuid.uuid4()
                other_file = (
                    Path(tmpdir) / "jobs" / str(other_job_id) / f"{other_job_id}.vtt"
                )
                other_file.parent.mkdir()
                other_file.write_text("WEBVTT\n")
                for bad_path in (
                    "../../etc/passwd",
                    str(vtt_file),
                    other_file.relative_to(tmpdir).as_posix(),
                ):
                    job.caption_location = bad_path
                    job.save()
                    blocked = self.client.get(f"/api/jobs/{job_id}/result/")
                    self.assertEqual(blocked.status_code, 409)

                job.caption_location = vtt_file.relative_to(tmpdir).as_posix()
                job.save()
                vtt_file.unlink()
                vtt_file.symlink_to(other_file)
                blocked = self.client.get(f"/api/jobs/{job_id}/result/")
                self.assertEqual(blocked.status_code, 409)

    @override_settings(SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION=2)
    def test_unfinished_job_limit_and_slot_release(self):
        r1 = self._post_job(self.client, "https://youtu.be/dQw4w9WgXcQ")
        r2 = self._post_job(self.client, "https://youtu.be/9bZkp7q19f0")
        self.assertEqual(r1.status_code, 202)
        self.assertEqual(r2.status_code, 202)

        r3 = self._post_job(self.client, "https://youtu.be/3JZ_D3ELwOQ")
        self.assertEqual(r3.status_code, 429)
        self.assertEqual(r3.json()["error"]["code"], "TOO_MANY_UNFINISHED_JOBS")

        # Completing one job frees a slot.
        job = Job.objects.get(id=r1.json()["job_id"])
        job.state = Job.State.COMPLETED
        job.save()

        r4 = self._post_job(self.client, "https://youtu.be/3JZ_D3ELwOQ")
        self.assertEqual(r4.status_code, 202)

    def test_completed_jobs_do_not_reduce_capacity_for_new_submissions(self):
        for _ in range(11):
            response = self._post_job(self.client, "https://youtu.be/dQw4w9WgXcQ")
            self.assertEqual(response.status_code, 202)
            Job.objects.filter(id=response.json()["job_id"]).update(
                state=Job.State.COMPLETED
            )
        self.assertEqual(Job.objects.count(), 11)
