from uuid import UUID

from django.core.signing import BadSignature, Signer
from django.urls import path, register_converter
from django.views.generic import DetailView

from . import views
from .models import Job

# Separates job-link signatures from Django's other uses of SECRET_KEY.
JOB_LINK_SALT = "scribear.job-link"


class SignedJobId:
    """A job ID with its signature, as `<uuid>:<signature>`.

    Job IDs appear in worker logs, the task queue, and file paths, so the ID
    alone does not open a job: only a link Django signed does. reverse() signs,
    and a missing or wrong signature means the URL does not match, so a 404.
    """

    regex = r"[0-9a-f-]{36}:[\w-]+"
    signer = Signer(salt=JOB_LINK_SALT)

    def to_python(self, value: str) -> UUID:
        try:
            return UUID(self.signer.unsign(value))
        except BadSignature as error:
            raise ValueError(value) from error

    def to_url(self, value: UUID) -> str:
        return self.signer.sign(str(value))


register_converter(SignedJobId, "signed_job_id")

urlpatterns = [
    path("", views.home, name="home"),
    path("jobs/<signed_job_id:pk>/", DetailView.as_view(model=Job), name="job"),
    path("jobs/<signed_job_id:pk>/captions.vtt", views.captions, name="captions"),
    path("health/", views.health, name="health"),
]
