import uuid

from django.db import models


class Job(models.Model):
    """Durable record for a submitted YouTube-to-WebVTT captioning job."""

    class State(models.TextChoices):
        QUEUED_ACQUISITION = "QUEUED_ACQUISITION", "Queued for acquisition"
        ACQUIRING = "ACQUIRING", "Acquiring media"
        RETRY_WAIT_ACQUISITION = "RETRY_WAIT_ACQUISITION", "Waiting to retry acquisition"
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

    PUBLIC_STATUS_MAP = {
        State.QUEUED_ACQUISITION: "queued",
        State.ACQUIRING: "processing",
        State.RETRY_WAIT_ACQUISITION: "processing",
        State.QUEUED_CAPTIONING: "processing",
        State.CAPTIONING: "processing",
        State.RETRY_WAIT_CAPTIONING: "processing",
        State.COMPLETED: "completed",
        State.FAILED: "failed",
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_id = models.CharField(max_length=64)
    tracking_token_hash = models.CharField(max_length=64)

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
    external_execution_id = models.CharField(max_length=128, null=True, blank=True)

    failed_stage = models.CharField(
        max_length=16,
        choices=Stage.choices,
        null=True,
        blank=True,
    )
    error_code = models.CharField(max_length=64, null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)
    last_error = models.TextField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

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

    @property
    def public_status(self) -> str:
        """Map the internal job state to the public API status label."""
        return self.PUBLIC_STATUS_MAP.get(self.state, "processing")

    def __str__(self) -> str:
        return f"Job({self.id}, state={self.state})"
