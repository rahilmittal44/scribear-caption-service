from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from api.models import Job
from captioning import caption_file


class Command(BaseCommand):
    help = "Generate WebVTT captions for one job with acquired local media."

    def add_arguments(self, parser):
        parser.add_argument("job_id")

    def handle(self, *args, **options):
        try:
            job_id = UUID(str(options["job_id"]))
        except ValueError:
            raise CommandError("Job ID must be a UUID.") from None

        data_dir = Path(settings.SCRIBEAR_DATA_DIR).resolve()
        jobs = Job.objects.filter(pk=job_id)
        with transaction.atomic():
            job = jobs.select_for_update().first()
            if job is None:
                raise CommandError("Job not found.")
            queued = job.state in (Job.State.QUEUED_CAPTIONING, Job.State.RETRY_WAIT_CAPTIONING)
            failed_captioning = (
                job.state == Job.State.FAILED and job.failed_stage == Job.Stage.CAPTIONING
            )
            if not (queued or failed_captioning):
                raise CommandError("Job is not ready for captioning.")

            media_path = data_dir / (job.media_location or "")
            job_dir = data_dir / job.relative_job_dir
            output = data_dir / job.relative_caption_path
            if (
                Path(job.media_location or "").is_absolute()
                or not media_path.is_relative_to(job_dir)
                or media_path == output
                or media_path.resolve() != media_path
                or not media_path.is_file()
            ):
                raise CommandError("Job must point to an existing media file in its job directory.")
            if output.is_symlink():
                raise CommandError("Job output paths must be inside the job directory.")

            # Claim the job before calling Lumen so a second command cannot run it.
            jobs.update(
                state=Job.State.CAPTIONING,
                captioning_attempts=job.captioning_attempts + 1,
                failed_stage=None,
                error_code=None,
                error_message=None,
                caption_location=None,
                finished_at=None,
                updated_at=timezone.now(),
            )

        try:
            caption_file(media_path, output)
        except (Exception, KeyboardInterrupt):
            # Provider and FFmpeg errors can contain details that must stay private.
            message = "Could not generate captions for this job."
            finished_at = timezone.now()
            jobs.update(
                state=Job.State.FAILED,
                failed_stage=Job.Stage.CAPTIONING,
                error_code="CAPTIONING_FAILED",
                error_message=message,
                finished_at=finished_at,
                updated_at=finished_at,
            )
            raise CommandError(message) from None

        finished_at = timezone.now()
        jobs.update(
            state=Job.State.COMPLETED,
            caption_location=job.relative_caption_path.as_posix(),
            finished_at=finished_at,
            updated_at=finished_at,
        )
        self.stdout.write(f"Saved {job.relative_caption_path}")
