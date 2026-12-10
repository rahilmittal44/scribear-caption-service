"""Caption a local recording in resumable chunks using Lumen Granite Speech."""

import base64
import hashlib
import io
import math
import re
import subprocess
import tempfile
import wave
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Literal, assert_never

from openai import APIStatusError, OpenAI
from openai.types.chat import ChatCompletion, ChatCompletionContentPartInputAudioParam
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from .config import GREEDY_TEMPERATURE, PROMPT, LumenSettings
from .webvtt import CENTISECONDS_PER_SECOND, to_webvtt

# Decode and upload the same mono, 16-bit PCM format in every chunk.
SAMPLE_RATE_HZ = 16_000
MONO_CHANNELS = 1
PCM_SAMPLE_WIDTH_BYTES = 2
FRAMES_PER_CS = SAMPLE_RATE_HZ // CENTISECONDS_PER_SECOND

HTTP_ERROR_EXCERPT_CHARS = 500
FFMPEG_ERROR_TAIL_CHARS = 1200
FFMPEG = "ffmpeg"

# All boundaries use integer centiseconds on the original audio timeline.
MAX_CHUNK_CS = 12_000
PAUSE_WINDOW_CS = 2_000
LONG_SILENCE_CS = 800
SILENCE_PADDING_CS = 20
# Stop halving a rejected span once its duration reaches this threshold.
SPLIT_STOP_CS = 15 * CENTISECONDS_PER_SECOND
SILENCE_THRESHOLD_DB = -35
MIN_SILENCE_SECONDS = 0.30

type Span = tuple[int, int]


class Transcript(BaseModel):
    """Lumen's timestamped text for one span."""

    kind: Literal["transcript"] = "transcript"
    text: str


class Split(BaseModel):
    """Lumen could not take the span whole, so it is captioned in two halves."""

    kind: Literal["split"] = "split"
    at: int


# One file per finished span, so a retried job repeats no Lumen request.
ChunkResult = TypeAdapter[Transcript | Split](
    Annotated[Transcript | Split, Field(discriminator="kind")]
)


def spans(total: int, silences: list[Span]) -> Iterator[Span]:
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


def _exceeds_capacity(error: APIStatusError) -> bool:
    """Lumen answers 413 for a large upload, or 400 naming the context limit."""
    if error.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE:
        return True
    return error.status_code == HTTPStatus.BAD_REQUEST and bool(
        re.search(
            "context length|context window|maximum context|too many tokens",
            error.message,
            re.IGNORECASE,
        )
    )


def _complete(audio: bytes, settings: LumenSettings) -> ChatCompletion:
    """Send one chunk to Lumen; an OverflowError means the chunk is too big."""
    audio_part: ChatCompletionContentPartInputAudioParam = {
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
        excerpt = error.message[:HTTP_ERROR_EXCERPT_CHARS]
        raise RuntimeError(f"Lumen HTTP {error.status_code}: {excerpt}") from error
    return completion


def timestamped_text(audio: bytes, settings: LumenSettings) -> str:
    completion = _complete(audio, settings)
    if not completion.choices:
        raise ValueError("Lumen returned no transcription choice")
    choice = completion.choices[0]
    text = choice.message.content or ""
    match choice.finish_reason:
        case "stop" if text.strip():
            return text
        case "stop":
            raise ValueError("Lumen returned an empty transcription")
        case "length":
            raise OverflowError("Timestamp transcript reached its output limit")
        case reason:
            raise RuntimeError(f"Incomplete response: {reason}")


def atomic_save(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf-8"
    ) as f:
        f.write(text)
    Path(f.name).replace(path)


def _wav_bytes(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(MONO_CHANNELS)
        out.setsampwidth(PCM_SAMPLE_WIDTH_BYTES)
        out.setframerate(SAMPLE_RATE_HZ)
        out.writeframes(pcm)
    return buf.getvalue()


def _ask_lumen(pcm: bytes, span: Span, settings: LumenSettings) -> Transcript | Split:
    start, end = span
    try:
        return Transcript(text=timestamped_text(_wav_bytes(pcm), settings))
    except OverflowError:
        if end - start <= SPLIT_STOP_CS:
            raise
        return Split(at=(start + end) // 2)


def _cues(text: str, span: Span) -> list[str]:
    """Turn one span's timestamped text into WebVTT cues on the full timeline."""
    start, end = span
    if re.fullmatch(r"(?:\s*_\s*\[T:\d{1,3}\]\s*)+", text):
        return []  # Only silence markers: no speech in this span.
    vtt = to_webvtt(text, offset_cs=start, duration_cs=end - start)
    return [vtt.removeprefix("WEBVTT\n\n")]


@dataclass(frozen=True)
class Recording:
    """Decoded audio, with the folder that caches its finished chunks."""

    wav: wave.Wave_read
    cache_dir: Path
    settings: LumenSettings

    def caption(self, span: Span) -> list[str]:
        start, end = span
        self.wav.setpos(start * FRAMES_PER_CS)
        pcm = self.wav.readframes((end - start) * FRAMES_PER_CS)
        saved = self.cache_dir / f"{start}-{end}-{hashlib.sha256(pcm).hexdigest()}.json"
        if saved.exists():
            result = ChunkResult.validate_json(saved.read_bytes())
        else:
            result = _ask_lumen(pcm, span, self.settings)
            atomic_save(saved, result.model_dump_json())
        match result:
            case Split(at=mid) if start < mid < end:
                return self.caption((start, mid)) + self.caption((mid, end))
            case Split():
                raise ValueError("Invalid cached chunk boundary")
            case Transcript(text=text):
                return _cues(text, span)
            case unreachable:
                assert_never(unreachable)


def _settings_from_environment() -> LumenSettings:
    try:
        return LumenSettings()
    except ValidationError as error:
        # Name the variables only. Their values could include the API key.
        names = ", ".join(f"LUMEN_{e['loc'][0]}".upper() for e in error.errors())
        raise ValueError(f"Check the Lumen settings: {names}") from None


def _decode(audio: Path, wav_path: Path) -> list[Span]:
    """Decode audio to 16 kHz mono WAV and return its long silences."""
    # A fixed argument list with no shell; the caller checks the exit code.
    result = subprocess.run(  # noqa: S603
        [
            FFMPEG,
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
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-FFMPEG_ERROR_TAIL_CHARS:])
    return [
        (
            max(0, round((float(end) - float(duration)) * CENTISECONDS_PER_SECOND)),
            round(float(end) * CENTISECONDS_PER_SECOND),
        )
        for end, duration in re.findall(
            r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", result.stderr
        )
    ]


def caption_file(
    audio: Path,
    output: Path,
    settings: LumenSettings | None = None,
) -> Path:
    """Transcribe a recording and atomically publish its WebVTT file.

    Finished chunks are cached beside output, so a retry resumes where the
    last attempt stopped. Without settings, the LUMEN_* environment variables
    configure the Lumen client.
    """
    settings = settings or _settings_from_environment()
    cache_dir = output.parent / f"{output.stem}.lumen-cache-v2"
    cache_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "audio.wav"
        silences = _decode(audio, wav_path)
        with wave.open(str(wav_path), "rb") as wav:
            recording = Recording(wav, cache_dir, settings)
            total_cs = math.ceil(wav.getnframes() / FRAMES_PER_CS)
            cues = [
                cue
                for span in spans(total_cs, silences)
                for cue in recording.caption(span)
            ]
    if not cues:
        raise ValueError("No speech cues returned")
    atomic_save(output, "WEBVTT\n\n" + "\n".join(cues))
    return output
