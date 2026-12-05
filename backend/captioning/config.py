"""Lumen settings for captioning.

Values that differ between deployments come from LUMEN_* environment
variables. The prompt stays in code because webvtt.py parses the exact
format it asks for, so a change to one needs a change to the other.
"""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Asks for the [T:<centiseconds>] word-end tags that webvtt.to_webvtt parses.
PROMPT = (
    "<|audio|> Timestamps: Transcribe the speech. After each word, add a timestamp "
    "tag showing the end time in centiseconds, e.g. hello [T:45] world [T:82]"
)
# Greedy decoding gives the same transcript for the same audio, so a chunk
# cached before a retry matches what a fresh request would return.
GREEDY_TEMPERATURE = 0


class LumenSettings(BaseSettings):
    """Lumen connection settings, read from LUMEN_API_KEY, LUMEN_BASE_URL, and so on.

    An empty variable counts as unset, so Compose can pass every variable
    through and the defaults below still apply.
    """

    model_config = SettingsConfigDict(
        env_prefix="LUMEN_", env_ignore_empty=True, frozen=True
    )

    # SecretStr keeps the key out of logs, reprs, and error messages.
    api_key: SecretStr
    base_url: str = "https://lumen.ncsa.illinois.edu/v1"
    model: str = "granite-speech-4.1-2b-plus"
    timeout_seconds: float = 240
    # The client retries rate limits, server errors, and dropped connections
    # with backoff. Finished chunks are cached, so a retry repeats no work.
    max_retries: int = 2
    max_output_tokens: int = 3072
