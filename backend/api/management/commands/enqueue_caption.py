from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from redis.exceptions import RedisError

from api.caption_queue import enqueue_caption
from api.models import Job


class Command(BaseCommand):
    help = "Enqueue a caption job whose local media is already available."

    def add_arguments(self, parser):
        parser.add_argument("job_id", type=UUID)

    def handle(self, *args, **options):
        job_id = options["job_id"]
        if not Job.objects.filter(
            pk=job_id,
            state__in=(Job.State.QUEUED_CAPTIONING, Job.State.CAPTIONING),
        ).exists():
            raise CommandError("Job is not queued for captioning or awaiting recovery.")
        try:
            task = enqueue_caption(job_id)
        except RedisError:
            raise CommandError("Caption queue is unavailable.") from None
        self.stdout.write(task.id)
