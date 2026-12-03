import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


def _data_root() -> Path:
    return Path(settings.SCRIBEAR_DATA_DIR).resolve()


def _is_real(path: Path) -> bool:
    """Reject paths that pass through a symlink, which could reach another job's files."""
    return path.resolve() == path


class JobQuerySet(models.QuerySet):
    def for_session(self, session_id: str) -> "JobQuerySet":
        return self.filter(session_id=session_id)

    def unfinished(self) -> "JobQuerySet":
        return self.filter(state__in=Job.UNFINISHED_STATES)


class Job(models.Model):
    """Durable record for a submitted YouTube-to-WebVTT captioning job."""

    class State(models.TextChoices):
        QUEUED_ACQUISITION = "QUEUED_ACQUISITION", "Queued for acquisition"
        ACQUIRING = "ACQUIRING", "Acquiring media"
        RETRY_WAIT_ACQUISITION = (
            "RETRY_WAIT_ACQUISITION",
            "Waiting to retry acquisition",
        )
        QUEUED_CAPTIONING = "QUEUED_CAPTIONING", "Queued for captioning"
        CAPTIONING = "CAPTIONING", "Generating captions"
        RETRY_WAIT_CAPTIONING = "RETRY_WAIT_CAPTIONING", "Waiting to retry captioning"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    class Stage(models.TextChoices):
        ACQUISITION = "ACQUISITION", "Acquisition"
        CAPTIONING = "CAPTIONING", "Captioning"

    UNFINISHED_STATES = (
        State.QUEUED_ACQUISITION,
        State.ACQUIRING,
        State.RETRY_WAIT_ACQUISITION,
        State.QUEUED_CAPTIONING,
        State.CAPTIONING,
        State.RETRY_WAIT_CAPTIONING,
    )

    CAPTIONING_STATES = (
        State.QUEUED_CAPTIONING,
        State.CAPTIONING,
        State.RETRY_WAIT_CAPTIONING,
    )

    CAPTION_FAILURE_CODE = "CAPTIONING_FAILED"
    CAPTION_FAILURE_MESSAGE = "Could not generate captions for this job."

    PUBLIC_STATUS_MAP = {
        State.QUEUED_ACQUISITION: "queued",
        State.COMPLETED: "completed",
        State.FAILED: "failed",
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_id = models.CharField(max_length=64)

    media_url = models.TextField()
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)

    state = models.CharField(
        max_length=32,
        choices=State.choices,
        default=State.QUEUED_ACQUISITION,
    )
    acquisition_attempts = models.PositiveSmallIntegerField(default=0)
    captioning_attempts = models.PositiveSmallIntegerField(default=0)

    media_location = models.TextField(null=True, blank=True)
    caption_location = models.TextField(null=True, blank=True)

    failed_stage = models.CharField(
        max_length=16,
        choices=Stage.choices,
        null=True,
        blank=True,
    )
    error_code = models.CharField(max_length=64, null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    objects = JobQuerySet.as_manager()

    class Meta:
        db_table = "jobs"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["session_id", "idempotency_key"],
                condition=models.Q(idempotency_key__isnull=False),
                name="uniq_job_session_idempotency_key",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(acquisition_attempts__gte=0)
                    & models.Q(captioning_attempts__gte=0)
                ),
                name="chk_job_attempts_non_negative",
            ),
        ]
        indexes = [
            models.Index(
                fields=["session_id", "-created_at"],
                name="idx_jobs_session_created",
            ),
            models.Index(
                fields=["session_id", "state"],
                name="idx_jobs_session_state",
            ),
            models.Index(
                fields=["state", "created_at"],
                name="idx_jobs_state_created",
            ),
        ]

    def __str__(self) -> str:
        return f"Job({self.id}, state={self.state})"

    # Files live under /data/jobs/<job_id>/. The database stores paths relative
    # to /data so the storage directory can move without rewriting rows.

    @property
    def relative_job_dir(self) -> Path:
        return Path("jobs") / str(self.id)

    @property
    def relative_caption_path(self) -> Path:
        # Use the submission ID as the VTT filename for both writing and downloading.
        return self.relative_job_dir / f"{self.id}.vtt"

    @staticmethod
    def directory_for(job_id) -> Path | None:
        """Return a job's directory if it exists and is not reached through a symlink."""
        path = _data_root() / "jobs" / str(job_id)
        return path if _is_real(path) and path.is_dir() else None

    def media_path(self) -> Path | None:
        """Return the acquired media file if it is a real file in this job's directory."""
        if not self.media_location or Path(self.media_location).is_absolute():
            return None
        root = _data_root()
        path = root / self.media_location
        if (
            not path.is_relative_to(root / self.relative_job_dir)
            or path == root / self.relative_caption_path
            or not _is_real(path)
            or not path.is_file()
        ):
            return None
        return path

    def caption_output_path(self) -> Path | None:
        """Return where captioning writes the VTT, unless a symlink already sits there."""
        path = _data_root() / self.relative_caption_path
        return None if path.is_symlink() else path

    def caption_path(self) -> Path | None:
        """Return the finished VTT for download, or None if it is unavailable."""
        if (
            self.state != self.State.COMPLETED
            or self.caption_location != self.relative_caption_path.as_posix()
        ):
            return None
        path = _data_root() / self.relative_caption_path
        return path if _is_real(path) and path.is_file() else None

    # Public API views

    @property
    def public_status(self) -> str:
        """Map the internal job state to the public API status label."""
        return self.PUBLIC_STATUS_MAP.get(self.state, "processing")

    @property
    def tracking_path(self) -> str:
        """Frontend page for this job. Nginx serves it, so it has no Django route."""
        return f"/jobs/{self.id}"

    @property
    def result_url(self) -> str | None:
        if self.state == self.State.COMPLETED and self.caption_location:
            return reverse("job-result", kwargs={"job_id": self.id})
        return None

    # Captioning state changes. Callers hold the job's caption lock.

    def start_captioning(self) -> None:
        self.state = self.State.CAPTIONING
        self.captioning_attempts += 1
        self.failed_stage = self.error_code = self.error_message = None
        self.caption_location = None
        self.finished_at = None
        self.save(
            update_fields=[
                "state",
                "captioning_attempts",
                "failed_stage",
                "error_code",
                "error_message",
                "caption_location",
                "finished_at",
                "updated_at",
            ]
        )

    def wait_to_retry_captioning(self) -> None:
        self.state = self.State.RETRY_WAIT_CAPTIONING
        self.save(update_fields=["state", "updated_at"])

    def complete_captioning(self) -> None:
        self.state = self.State.COMPLETED
        self.caption_location = self.relative_caption_path.as_posix()
        self.finished_at = timezone.now()
        self.save(
            update_fields=["state", "caption_location", "finished_at", "updated_at"]
        )

    def fail_captioning(self) -> None:
        # Store only a generic message. Provider details stay in server logs.
        self.state = self.State.FAILED
        self.failed_stage = self.Stage.CAPTIONING
        self.error_code = self.CAPTION_FAILURE_CODE
        self.error_message = self.CAPTION_FAILURE_MESSAGE
        self.finished_at = timezone.now()
        self.save(
            update_fields=[
                "state",
                "failed_stage",
                "error_code",
                "error_message",
                "finished_at",
                "updated_at",
            ]
        )
