from django import forms

from .models import Job
from .validators import (
    INVALID_MEDIA_URL_MESSAGE,
    InvalidMediaUrlError,
    normalize_youtube_url,
)

MAX_IDEMPOTENCY_KEY_LENGTH = Job._meta.get_field("idempotency_key").max_length
INVALID_IDEMPOTENCY_KEY_MESSAGE = (
    f"Idempotency-Key must be between 1 and {MAX_IDEMPOTENCY_KEY_LENGTH} characters."
)


class JobSubmissionForm(forms.Form):
    """Validate the JSON media_url and the Idempotency-Key header of a submission."""

    # API error code for each field, in the order the fields are checked.
    ERROR_CODES = {
        "media_url": "INVALID_MEDIA_URL",
        "idempotency_key": "INVALID_IDEMPOTENCY_KEY",
    }

    media_url = forms.CharField(error_messages={"required": INVALID_MEDIA_URL_MESSAGE})
    idempotency_key = forms.CharField(
        required=False,
        max_length=MAX_IDEMPOTENCY_KEY_LENGTH,
        empty_value=None,
        error_messages={"max_length": INVALID_IDEMPOTENCY_KEY_MESSAGE},
    )

    def clean_media_url(self):
        try:
            return normalize_youtube_url(self.cleaned_data["media_url"])
        except InvalidMediaUrlError as exc:
            raise forms.ValidationError(str(exc)) from exc

    def clean_idempotency_key(self):
        key = self.cleaned_data["idempotency_key"]
        # No header means no key. A header that is present but blank is an error.
        if key is None and self.data.get("idempotency_key") is not None:
            raise forms.ValidationError(INVALID_IDEMPOTENCY_KEY_MESSAGE)
        return key
