import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Job",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("session_id", models.CharField(max_length=64)),
                ("tracking_token_hash", models.CharField(max_length=64)),
                ("media_url", models.TextField()),
                (
                    "idempotency_key",
                    models.CharField(blank=True, max_length=128, null=True),
                ),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("QUEUED_ACQUISITION", "Queued for acquisition"),
                            ("ACQUIRING", "Acquiring media"),
                            (
                                "RETRY_WAIT_ACQUISITION",
                                "Waiting to retry acquisition",
                            ),
                            ("QUEUED_CAPTIONING", "Queued for captioning"),
                            ("CAPTIONING", "Generating captions"),
                            (
                                "RETRY_WAIT_CAPTIONING",
                                "Waiting to retry captioning",
                            ),
                            ("COMPLETED", "Completed"),
                            ("FAILED", "Failed"),
                        ],
                        default="QUEUED_ACQUISITION",
                        max_length=32,
                    ),
                ),
                ("acquisition_attempts", models.PositiveSmallIntegerField(default=0)),
                ("captioning_attempts", models.PositiveSmallIntegerField(default=0)),
                ("media_location", models.TextField(blank=True, null=True)),
                ("caption_location", models.TextField(blank=True, null=True)),
                (
                    "external_execution_id",
                    models.CharField(blank=True, max_length=128, null=True),
                ),
                (
                    "failed_stage",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("ACQUISITION", "Acquisition"),
                            ("CAPTIONING", "Captioning"),
                        ],
                        max_length=16,
                        null=True,
                    ),
                ),
                ("error_code", models.CharField(blank=True, max_length=64, null=True)),
                ("error_message", models.TextField(blank=True, null=True)),
                ("last_error", models.TextField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "jobs",
                "ordering": ["-created_at"],
                "indexes": [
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
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("idempotency_key__isnull", False)),
                        fields=("session_id", "idempotency_key"),
                        name="uniq_job_session_idempotency_key",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("acquisition_attempts__gte", 0),
                            ("captioning_attempts__gte", 0),
                        ),
                        name="chk_job_attempts_non_negative",
                    ),
                ],
            },
        ),
    ]
