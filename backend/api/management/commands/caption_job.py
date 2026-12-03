from django.core.management.base import BaseCommand, CommandError

from api.caption_jobs import CaptionJobError, process_caption_job


class Command(BaseCommand):
    help = "Generate WebVTT captions for one job with acquired local media."

    def add_arguments(self, parser):
        parser.add_argument("job_id")

    def handle(self, *args, **options):
        try:
            output = process_caption_job(options["job_id"])
        except CaptionJobError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"Saved {output}")
