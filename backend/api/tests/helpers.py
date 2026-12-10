from procrastinate.contrib.django.models import ProcrastinateJob

VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
OTHER_VIDEO_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
SAMPLE_VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n"


def deferred_job_ids() -> list[str]:
    """The job IDs handed to the caption worker so far."""
    return [job.args["job_id"] for job in ProcrastinateJob.objects.order_by("id")]
