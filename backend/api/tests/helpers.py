from http import HTTPStatus

from django.conf import settings
from django.test import Client

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
SAMPLE_VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n"


def start_session(client: Client):
    response = client.post("/api/session/", data={}, content_type="application/json")
    assert response.status_code == HTTPStatus.NO_CONTENT
    return response


def post_job(
    client: Client, media_url: str = VIDEO_URL, idempotency_key: str | None = None
):
    """Submit a job the way the website does: JSON body, CSRF header, optional key."""
    headers = {}
    csrf_cookie = client.cookies.get(settings.CSRF_COOKIE_NAME)
    if csrf_cookie is not None:
        headers["X-CSRFToken"] = csrf_cookie.value
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return client.post(
        "/api/jobs/",
        data={"media_url": media_url},
        content_type="application/json",
        headers=headers,
    )


def token_of(response) -> str:
    """The tracking token from a job response's shareable link."""
    return response.json()["tracking_url"].split("#token=", 1)[1]
