"""Caption a local recording in resumable chunks using Lumen Granite Speech."""

import base64
import hashlib
import io
import json
import re
import subprocess
import tempfile
import wave
from functools import cache
from http import HTTPStatus
from pathlib import Path

from openai import APIStatusError, OpenAI
from pydantic import ValidationError

from .config import GREEDY_TEMPERATURE, PROMPT, LumenSettings
from .webvtt import CENTISECONDS_PER_SECOND, to_webvtt

# Decode and upload the same mono, 16-bit PCM format in every chunk.
SAMPLE_RATE_HZ = 16_000
MONO_CHANNELS = 1
PCM_SAMPLE_WIDTH_BYTES = 2
FRAMES_PER_CS = SAMPLE_RATE_HZ // CENTISECONDS_PER_SECOND

HTTP_ERROR_EXCERPT_CHARS = 500
FFMPEG_ERROR_TAIL_CHARS = 1200

# All boundaries use integer centiseconds on the original audio timeline.
MAX_CHUNK_CS = 12_000
PAUSE_WINDOW_CS = 2_000
LONG_SILENCE_CS = 800
SILENCE_PADDING_CS = 20
# Stop halving a rejected span once its duration reaches this threshold.
SPLIT_STOP_CS = 15 * CENTISECONDS_PER_SECOND
SILENCE_THRESHOLD_DB = -35
MIN_SILENCE_SECONDS = 0.30


def spans(total, silences):
    """Yield absolute ranges, retaining a little quiet audio around speech."""
    pauses = [(a + b) // 2 for a, b in silences]
    start = 0
    # Remove the middle of detected long silences. Otherwise Granite's
    # modulo-10-second timestamps can lose an entire cycle inside a pause.
    for left, right in [*silences, (total, total)]:
        if right - left < LONG_SILENCE_CS and left != total:
            continue
        stop = min(total, left + SILENCE_PADDING_CS)
        while start < stop:
            end = min(start + MAX_CHUNK_CS, stop)
            if end < stop:
                end = max(
                    (p for p in pauses if end - PAUSE_WINDOW_CS <= p <= end),
                    default=end,
                )
            yield start, end
            start = end
        start = max(stop, right - SILENCE_PADDING_CS)


@cache
def _lumen(settings: LumenSettings) -> OpenAI:
    """One client per settings, so chunks reuse the same HTTPS connection."""
    return OpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=settings.base_url,
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )


def _exceeds_capacity(error):
    """Lumen answers 413 for a large upload, or 400 naming the context limit."""
    if error.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE:
        return True
    return error.status_code == HTTPStatus.BAD_REQUEST and bool(
        re.search(
            "context length|context window|maximum context|too many tokens",
            str(error.message),
            re.IGNORECASE,
        )
    )


def timestamped_text(audio, settings: LumenSettings):
    audio_part = {
        "type": "input_audio",
        "input_audio": {"data": base64.b64encode(audio).decode(), "format": "wav"},
    }
    try:
        completion = _lumen(settings).chat.completions.create(
            model=settings.model,
            temperature=GREEDY_TEMPERATURE,
            max_tokens=settings.max_output_tokens,
            messages=[
                {
                    "role": "user",
                    "content": [{"type": "text", "text": PROMPT}, audio_part],
                }
            ],
        )
    except APIStatusError as error:
        if _exceeds_capacity(error):
            raise OverflowError("Chunk exceeds Lumen's request capacity") from error
        excerpt = str(error.message)[:HTTP_ERROR_EXCERPT_CHARS]
        raise RuntimeError(f"Lumen HTTP {error.status_code}: {excerpt}") from error
    if not completion.choices:
        raise ValueError("Lumen returned no transcription choice")
    choice = completion.choices[0]
    if choice.finish_reason == "length":
        raise OverflowError("Timestamp transcript reached its output limit")
    if choice.finish_reason != "stop":
        raise RuntimeError(f"Incomplete response: {choice.finish_reason}")
    text = choice.message.content
    if not text or not text.strip():
        raise ValueError("Lumen returned an empty transcription")
    return text


def atomic_save(path, text):
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf-8"
    ) as f:
        f.write(text)
    Path(f.name).replace(path)


def caption_span(wav, start, end, cache, settings):
    wav.setpos(start * FRAMES_PER_CS)
    pcm = wav.readframes((end - start) * FRAMES_PER_CS)
    digest = hashlib.sha256(pcm).hexdigest()
    saved = cache / f"{start}-{end}-{digest}.json"
    cached = saved.exists()
    if cached:
        entry = json.loads(saved.read_text())
    else:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setnchannels(MONO_CHANNELS)
            out.setsampwidth(PCM_SAMPLE_WIDTH_BYTES)
            out.setframerate(SAMPLE_RATE_HZ)
            out.writeframes(pcm)
        try:
            entry = {"text": timestamped_text(buf.getvalue(), settings)}
        except OverflowError:
            if end - start <= SPLIT_STOP_CS:
                raise
            entry = {"split": (start + end) // 2}
    if "split" in entry:
        mid = entry["split"]
        if not start < mid < end:
            raise ValueError("Invalid cached chunk boundary")
        if not cached:
            atomic_save(saved, json.dumps(entry))
        return caption_span(wav, start, mid, cache, settings) + caption_span(
            wav, mid, end, cache, settings
        )
    text = entry["text"]
    if re.fullmatch(r"(?:\s*_\s*\[T:\d{1,3}\]\s*)+", text):
        cues = ""
    else:
        cues = to_webvtt(text, offset_cs=start, duration_cs=end - start).removeprefix(
            "WEBVTT\n\n"
        )
    if not cached:
        atomic_save(saved, json.dumps(entry))
    return [cues] if cues else []


def _settings_from_environment() -> LumenSettings:
    try:
        return LumenSettings()
    except ValidationError as error:
        # Name the variables only. Their values could include the API key.
        names = ", ".join(
            f"LUMEN_{error['loc'][0]}".upper() for error in error.errors()
        )
        raise ValueError(f"Check the Lumen settings: {names}") from None


def caption_file(
    audio: Path,
    output: Path,
    *,
    settings: LumenSettings | None = None,
    ffmpeg="ffmpeg",
) -> Path:
    """Transcribe a recording and atomically publish its WebVTT file.

    The job worker supplies output as job_dir / f"{job_id}.vtt", using the
    same job ID returned to the user when the video was submitted. Without
    settings, the LUMEN_* environment variables configure the Lumen client.
    """
    settings = settings or _settings_from_environment()
    if not audio.is_file():
        raise ValueError(f"Audio file does not exist: {audio}")
    if output.suffix.lower() != ".vtt" or output.resolve() == audio.resolve():
        raise ValueError("Choose a separate .vtt output file")
    cache = output.parent / (output.stem + ".lumen-cache-v1")
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        decoded = Path(tmp) / "audio.wav"
        # A fixed argument list with no shell; the caller checks the exit code.
        result = subprocess.run(  # noqa: S603
            [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-nostats",
                "-i",
                str(audio),
                "-vn",
                "-ac",
                str(MONO_CHANNELS),
                "-ar",
                str(SAMPLE_RATE_HZ),
                "-af",
                f"silencedetect=n={SILENCE_THRESHOLD_DB}dB:d={MIN_SILENCE_SECONDS}",
                "-c:a",
                "pcm_s16le",
                str(decoded),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(result.stderr[-FFMPEG_ERROR_TAIL_CHARS:])
        silences = [
            (
                max(0, round((float(end) - float(duration)) * CENTISECONDS_PER_SECOND)),
                round(float(end) * CENTISECONDS_PER_SECOND),
            )
            for end, duration in re.findall(
                r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", result.stderr
            )
        ]
        with wave.open(str(decoded), "rb") as wav:
            total_cs = (wav.getnframes() + FRAMES_PER_CS - 1) // FRAMES_PER_CS
            cues = []
            for start, end in spans(total_cs, silences):
                cues.extend(caption_span(wav, start, end, cache, settings))
    if not cues:
        raise ValueError("No speech cues returned")
    atomic_save(output, "WEBVTT\n\n" + "\n".join(cues))
    return output
