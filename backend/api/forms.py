from django import forms

from .validators import (
    INVALID_MEDIA_URL_MESSAGE,
    InvalidMediaUrlError,
    normalize_youtube_url,
)


class JobForm(forms.Form):
    media_url = forms.CharField(
        label="YouTube video link",
        # A text box, not type="url", so links pasted without https:// reach
        # the server, which accepts them.
        widget=forms.TextInput(
            attrs={"inputmode": "url", "placeholder": "https://youtu.be/…"}
        ),
        error_messages={"required": INVALID_MEDIA_URL_MESSAGE},
    )

    def clean_media_url(self) -> str:
        try:
            return normalize_youtube_url(self.cleaned_data["media_url"])
        except InvalidMediaUrlError as error:
            raise forms.ValidationError(str(error)) from error
