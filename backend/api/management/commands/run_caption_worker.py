from django.core.management.base import BaseCommand
from django.db import connections
from rq import Worker

from api.caption_queue import caption_queue, handle_caption_process_exit


class Command(BaseCommand):
    help = "Run a worker for the captioning queue."

    def add_arguments(self, parser):
        parser.add_argument("--burst", action="store_true")

    def handle(self, *args, **options):
        queue = caption_queue()
        connections.close_all()
        Worker(
            [queue],
            connection=queue.connection,
            work_horse_killed_handler=handle_caption_process_exit,
        ).work(burst=options["burst"])
