"""Convert Granite Speech's word-end timestamps into WebVTT captions."""

import html
import re

CENTISECONDS_PER_SECOND = 100
# Granite reports only the last three digits of a word's end time.
TIMESTAMP_PERIOD_CS = 10 * CENTISECONDS_PER_SECOND

# Prefer a phrase break after a pause; cap longer cues even without a pause.
MAX_CUE_CS = 6 * CENTISECONDS_PER_SECOND
PHRASE_PAUSE_CS = 45
MIN_WORDS_BEFORE_PAUSE_BREAK = 3


def _timestamp(centiseconds):
    seconds, fraction = divmod(centiseconds, CENTISECONDS_PER_SECOND)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{fraction:02}0"


def to_webvtt(transcript, *, offset_cs=0, duration_cs=None):
    """Convert timestamped words and underscore silence markers to timed cues."""
    blocks = ["WEBVTT"]
    words = []
    previous_end = cue_start = speech_end = position = 0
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

        if word != "_":
            if words and (
                end - cue_start > MAX_CUE_CS
                or (
                    previous_end - speech_end >= PHRASE_PAUSE_CS
                    and len(words) >= MIN_WORDS_BEFORE_PAUSE_BREAK
                )
            ):
                blocks.append(
                    _cue(offset_cs + cue_start, offset_cs + speech_end, words)
                )
                words = []
            if not words:
                cue_start = previous_end
            words.append(word)
            speech_end = end
        previous_end = end

    if transcript[position:].strip() or not words:
        raise ValueError("Expected a complete timestamped speech transcript")
    blocks.append(_cue(offset_cs + cue_start, offset_cs + speech_end, words))
    return "\n\n".join(blocks) + "\n"


def _cue(start, end, words):
    if end <= start:
        raise ValueError("Caption cue must have positive duration")
    return f"{_timestamp(start)} --> {_timestamp(end)}\n{html.escape(' '.join(words), quote=False)}"
