import hashlib
import json
import os
import wave
from functools import partial
from http import HTTPStatus
from unittest.mock import Mock

import httpx2
import pytest
from captioning import LumenSettings, caption_file
from captioning.lecture import (
    Recording,
    Split,
    _lumen,
    spans,
    timestamped_text,
)
from captioning.webvtt import to_webvtt
from openai import OpenAI


@pytest.fixture(autouse=True)
def no_lumen_environment(monkeypatch):
    """Keep a developer's own LUMEN_* variables out of the tests."""
    for name in os.environ:
        if name.startswith("LUMEN_"):
            monkeypatch.delenv(name)


@pytest.fixture
def settings():
    return LumenSettings(api_key="test-key")


def test_short_and_variable_length():
    assert list(spans(1100, [])) == [(0, 1100)]
    assert list(spans(31000, [(11680, 11720)])) == [
        (0, 11700),
        (11700, 23700),
        (23700, 31000),
    ]


def test_long_silence_preserves_absolute_time():
    assert list(spans(6000, [(500, 3000)])) == [(0, 520), (2980, 6000)]
    vtt = to_webvtt("_ [T:20] hello [T:75]", offset_cs=2980)
    assert "00:00:30.000 --> 00:00:30.550" in vtt


def test_rollover_and_invalid_timing():
    assert "00:00:10.110" in to_webvtt("first [T:968] last [T:11]")
    with pytest.raises(ValueError, match="exceeds audio duration"):
        to_webvtt("first [T:968] last [T:11]", duration_cs=990)


@pytest.fixture
def two_seconds_of_audio(tmp_path):
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(bytes(64000))
    with wave.open(str(path), "rb") as audio:
        yield audio


def test_resume_reuses_audio(tmp_path, monkeypatch, settings, two_seconds_of_audio):
    lumen = Mock(return_value="hello [T:99]")
    monkeypatch.setattr("captioning.lecture.timestamped_text", lumen)

    first = Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 100))

    assert (
        Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 100)) == first
    )
    lumen.assert_called_once()


def test_splits_a_span_lumen_cannot_take_and_remembers_the_split(
    tmp_path, monkeypatch, settings, two_seconds_of_audio
):
    # The whole span overflows; each half then succeeds.
    lumen = Mock(side_effect=[OverflowError, "hello [T:50]", "world [T:50]"])
    monkeypatch.setattr("captioning.lecture.timestamped_text", lumen)
    monkeypatch.setattr("captioning.lecture.SPLIT_STOP_CS", 50)

    cues = Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 200))

    assert cues == [
        "00:00:00.000 --> 00:00:00.500\nhello\n",
        "00:00:01.000 --> 00:00:01.500\nworld\n",
    ]
    # A retry finds all three cached results and asks Lumen nothing.
    lumen.reset_mock()
    assert Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 200)) == cues
    lumen.assert_not_called()


def test_gives_up_on_a_short_span_lumen_cannot_take(
    tmp_path, monkeypatch, settings, two_seconds_of_audio
):
    monkeypatch.setattr(
        "captioning.lecture.timestamped_text", Mock(side_effect=OverflowError)
    )

    with pytest.raises(OverflowError):
        Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 200))


def test_a_span_of_silence_has_no_cues(
    tmp_path, monkeypatch, settings, two_seconds_of_audio
):
    monkeypatch.setattr(
        "captioning.lecture.timestamped_text", Mock(return_value="_ [T:50] _ [T:99]")
    )

    assert Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 100)) == []


def test_rejects_a_cached_split_outside_its_span(
    tmp_path, settings, two_seconds_of_audio
):
    silence = bytes(2 * 16000 * 2)  # Two seconds of 16-bit samples.
    cached = tmp_path / f"0-200-{hashlib.sha256(silence).hexdigest()}.json"
    cached.write_text(Split(at=500).model_dump_json())

    with pytest.raises(ValueError, match="Invalid cached chunk boundary"):
        Recording(two_seconds_of_audio, tmp_path, settings).caption((0, 200))


# Lumen requests, answered by fixed responses instead of the real service.

TRANSCRIPT = "hello [T:45]"


def completion(content=TRANSCRIPT, finish_reason="stop"):
    return {
        "id": "test",
        "object": "chat.completion",
        "created": 0,
        "model": "granite-speech",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
    }


@pytest.fixture
def lumen(monkeypatch):
    """Answer Lumen requests with the given responses, in order, and record them."""
    requests: list[httpx2.Request] = []
    replies: list[httpx2.Response] = []

    def answer(request):
        requests.append(request)
        return replies.pop(0)

    # Build the client from the real settings, sending its requests to answer().
    transport = httpx2.MockTransport(answer)
    monkeypatch.setattr(
        "captioning.lecture.OpenAI",
        partial(OpenAI, http_client=httpx2.Client(transport=transport)),
    )
    _lumen.cache_clear()
    yield replies, requests
    _lumen.cache_clear()


def reply(status, body=None, **kwargs):
    # A 1 ms Retry-After keeps the client's backoff out of the test's run time.
    headers = {"retry-after-ms": "1"}
    if body is None:
        return httpx2.Response(status, headers=headers, **kwargs)
    return httpx2.Response(status, headers=headers, json=body, **kwargs)


def test_sends_audio_to_lumen_and_returns_transcript(lumen, settings):
    replies, requests = lumen
    replies.append(reply(HTTPStatus.OK, completion()))

    assert timestamped_text(b"RIFF", settings) == TRANSCRIPT

    sent = json.loads(requests[0].content)
    assert requests[0].url == f"{settings.base_url}/chat/completions"
    assert requests[0].headers["Authorization"] == "Bearer test-key"
    assert sent["model"] == settings.model
    assert sent["max_tokens"] == settings.max_output_tokens
    assert sent["messages"][0]["content"][1]["input_audio"]["format"] == "wav"


def test_retries_a_busy_lumen(lumen, settings):
    replies, requests = lumen
    replies.extend(
        [reply(HTTPStatus.SERVICE_UNAVAILABLE), reply(HTTPStatus.OK, completion())]
    )

    assert timestamped_text(b"RIFF", settings) == TRANSCRIPT
    assert len(requests) == 2


@pytest.mark.parametrize(
    ("response", "error"),
    [
        pytest.param(
            reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, text="too big"),
            OverflowError,
            id="upload too large",
        ),
        pytest.param(
            reply(
                HTTPStatus.BAD_REQUEST,
                {"error": {"message": "maximum context length is 4096"}},
            ),
            OverflowError,
            id="context limit",
        ),
        pytest.param(
            reply(HTTPStatus.OK, completion(finish_reason="length")),
            OverflowError,
            id="output limit",
        ),
        pytest.param(
            reply(HTTPStatus.BAD_REQUEST, {"error": {"message": "bad audio"}}),
            RuntimeError,
            id="other client error",
        ),
        pytest.param(
            reply(HTTPStatus.OK, completion(finish_reason="content_filter")),
            RuntimeError,
            id="incomplete",
        ),
        pytest.param(
            reply(HTTPStatus.OK, completion(content="  ")), ValueError, id="empty"
        ),
        pytest.param(
            reply(HTTPStatus.OK, {**completion(), "choices": []}),
            ValueError,
            id="no choice",
        ),
    ],
)
def test_classifies_lumen_failures(lumen, settings, response, error):
    # OverflowError makes Recording.caption split the chunk; the others fail the job.
    replies, _ = lumen
    replies.append(response)

    with pytest.raises(error):
        timestamped_text(b"RIFF", settings)


def test_gives_up_after_the_retries(lumen, settings):
    replies, requests = lumen
    attempts = settings.max_retries + 1
    replies.extend(reply(HTTPStatus.INTERNAL_SERVER_ERROR) for _ in range(attempts))

    with pytest.raises(RuntimeError, match="Lumen HTTP 500"):
        timestamped_text(b"RIFF", settings)
    assert len(requests) == attempts


# Settings


def test_environment_overrides_the_defaults(monkeypatch):
    monkeypatch.setenv("LUMEN_API_KEY", "env-key")
    monkeypatch.setenv("LUMEN_MODEL", "other-model")
    monkeypatch.setenv("LUMEN_TIMEOUT_SECONDS", "30")
    # Compose passes unset variables through as empty strings.
    monkeypatch.setenv("LUMEN_BASE_URL", "")

    settings = LumenSettings()

    assert settings.model == "other-model"
    assert settings.timeout_seconds == 30
    assert settings.base_url == LumenSettings.model_fields["base_url"].default


def test_settings_never_show_the_key():
    settings = LumenSettings(api_key="very-secret")

    assert "very-secret" not in repr(settings)
    assert "very-secret" not in str(settings)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        pytest.param("LUMEN_API_KEY", "", id="missing key"),
        pytest.param("LUMEN_MAX_RETRIES", "lots", id="not a number"),
    ],
)
def test_bad_settings_name_the_variable_but_not_its_value(
    tmp_path, monkeypatch, variable, value
):
    monkeypatch.setenv("LUMEN_API_KEY", "very-secret")
    monkeypatch.setenv(variable, value)

    with pytest.raises(ValueError, match=variable) as refused:
        caption_file(tmp_path / "audio.wav", tmp_path / "out.vtt")

    assert "very-secret" not in str(refused.value)
