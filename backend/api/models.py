import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.urls import reverse


class JobQuerySet(models.QuerySet["Job"]):
    def live(self) -> "JobQuerySet":
        """Jobs that still count for their video: every status but failed."""
        return self.exclude(status=Job.Status.FAILED)

    def unfinished(self) -> "JobQuerySet":
        return self.filter(status__in=(Job.Status.QUEUED, Job.Status.PROCESSING))


class Job(models.Model):
    """One YouTube video on its way to a downloadable WebVTT file."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Always the canonical watch link that validators.normalize_youtube_url returns.
    media_url = models.TextField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.QUEUED
    )
    # A short message for the user. Provider details stay in the worker's log.
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = JobQuerySet.as_manager()

    class Meta:
        db_table = "jobs"
        ordering = ("-created_at",)
        constraints = (
            # One live job per video, so a repeat submission reuses it. After a
            # failure the video can be submitted again.
            models.UniqueConstraint(
                fields=("media_url",),
                condition=~models.Q(status="failed"),
                name="uniq_live_job_per_video",
            ),
        )
        indexes = (models.Index(fields=("status",), name="idx_jobs_status"),)

    def __str__(self) -> str:
        return f"Job({self.id}, {self.status})"

    def get_absolute_url(self) -> str:
        return reverse("job", kwargs={"pk": self.id})

    # Every file lives in /data/jobs/<job_id>/, named after the job, so no path
    # is stored in the database.

    @property
    def directory(self) -> Path:
        return settings.SCRIBEAR_DATA_DIR / "jobs" / str(self.id)

    @property
    def caption_path(self) -> Path:
        return self.directory / f"{self.id}.vtt"

    @property
    def is_finished(self) -> bool:
        return self.status in {self.Status.COMPLETED, self.Status.FAILED}

    def start(self) -> None:
        self._move_to(self.Status.PROCESSING)

    def complete(self) -> None:
        self._move_to(self.Status.COMPLETED)

    def fail(self, error: str) -> None:
        self.error = error
        self._move_to(self.Status.FAILED, "error")

    def _move_to(self, status: Status, *fields: str) -> None:
        self.status = status
        self.save(update_fields=["status", *fields, "updated_at"])
