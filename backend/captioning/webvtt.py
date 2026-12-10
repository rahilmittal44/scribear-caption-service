"""Convert Granite Speech's word-end timestamps into WebVTT captions."""

import html
import re
from collections.abc import Iterator

CENTISECONDS_PER_SECOND = 100
SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60
# Granite reports only the last three digits of a word's end time.
TIMESTAMP_PERIOD_CS = 10 * CENTISECONDS_PER_SECOND

# Prefer a phrase break after a pause; cap longer cues even without a pause.
MAX_CUE_CS = 6 * CENTISECONDS_PER_SECOND
PHRASE_PAUSE_CS = 45
MIN_WORDS_BEFORE_PAUSE_BREAK = 3


def _timestamp(centiseconds: int) -> str:
    seconds, fraction = divmod(centiseconds, CENTISECONDS_PER_SECOND)
    minutes, seconds = divmod(seconds, SECONDS_PER_MINUTE)
    hours, minutes = divmod(minutes, MINUTES_PER_HOUR)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{fraction:02}0"


def _timed_words(transcript: str, duration_cs: int | None) -> Iterator[tuple[str, int]]:
    """Yield each word, or "_" for silence, with its absolute end time."""
    previous_end = position = 0
    for match in re.finditer(r"\[T:(\d{1,3})\]", transcript):
        word = transcript[position : match.start()].strip()
        if not word or "[T:" in word:
            raise ValueError("Expected transcript text before each timestamp")
        position = match.end()
        end = previous_end - previous_end % TIMESTAMP_PERIOD_CS + int(match[1])
        if end < previous_end:
            end += TIMESTAMP_PERIOD_CS
        if duration_cs is not None and end > duration_cs:
            raise ValueError("Timestamp exceeds audio duration")
        yield word, end
        previous_end = end
    if transcript[position:].strip():
        raise ValueError("Expected a complete timestamped speech transcript")


def to_webvtt(
    transcript: str, *, offset_cs: int = 0, duration_cs: int | None = None
) -> str:
    """Convert timestamped words and underscore silence markers to timed cues."""
    blocks = ["WEBVTT"]
    words: list[str] = []
    previous_end = cue_start = speech_end = 0
    for word, end in _timed_words(transcript, duration_cs):
        if word != "_":
            pause_cs = previous_end - speech_end
            cue_full = end - cue_start > MAX_CUE_CS or (
                pause_cs >= PHRASE_PAUSE_CS
                and len(words) >= MIN_WORDS_BEFORE_PAUSE_BREAK
            )
            if words and cue_full:
                blocks.append(
                    _cue(offset_cs + cue_start, offset_cs + speech_end, words)
                )
                words = []
            if not words:
                cue_start = previous_end
            words.append(word)
            speech_end = end
        previous_end = end
    if not words:
        raise ValueError("Expected a complete timestamped speech transcript")
    blocks.append(_cue(offset_cs + cue_start, offset_cs + speech_end, words))
    return "\n\n".join(blocks) + "\n"


def _cue(start: int, end: int, words: list[str]) -> str:
    if end <= start:
        raise ValueError("Caption cue must have positive duration")
    return f"{_timestamp(start)} --> {_timestamp(end)}\n{html.escape(' '.join(words), quote=False)}"
