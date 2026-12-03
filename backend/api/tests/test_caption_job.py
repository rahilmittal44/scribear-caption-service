from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from api.auth import sign_tracking_token
from api.caption_jobs import process_caption_job
from api.models import Job


class CaptionJobTests(TestCase):
    def setUp(self):
        self.data_dir = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(self.settings(SCRIBEAR_DATA_DIR=self.data_dir))
        self.job = Job.objects.create(
            session_id="caption-test",
            media_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            state=Job.State.QUEUED_CAPTIONING,
        )
        job_dir = self.data_dir / "jobs" / str(self.job.id)
        job_dir.mkdir(parents=True)
        self.media = job_dir / "audio.wav"
        self.media.touch()
        self.output = job_dir / f"{self.job.id}.vtt"
        self.job.media_location = self.media.relative_to(self.data_dir).as_posix()
        self.job.save(update_fields=["media_location"])
        self.caption = self.enterContext(patch("api.caption_jobs.caption_file"))

    def run_command(self):
        call_command("caption_job", str(self.job.id), stdout=StringIO())
        self.job.refresh_from_db()

    def test_completes_job_and_serves_vtt(self):
        vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n"

        def write_vtt(media, output):
            self.job.refresh_from_db()
            self.assertEqual(self.job.state, Job.State.CAPTIONING)
            self.assertIsNone(self.job.caption_location)
            self.assertIsNone(process_caption_job(self.job.id, from_queue=True))
            output.write_text(vtt)
            return output

        self.caption.side_effect = write_vtt
        self.run_command()

        self.caption.assert_called_once_with(self.media, self.output)
        self.assertEqual(self.job.state, Job.State.COMPLETED)
        self.assertEqual(self.job.captioning_attempts, 1)
        self.assertEqual(
            self.job.caption_location, self.output.relative_to(self.data_dir).as_posix()
        )
        self.assertIsNotNone(self.job.finished_at)
        response = self.client.get(
            reverse("job-result", args=[self.job.id]),
            headers={"Authorization": f"Bearer {sign_tracking_token(self.job.id)}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), vtt.encode())

    def test_captioning_failure_can_be_retried(self):
        self.caption.side_effect = RuntimeError("provider details")
        with (
            self.assertLogs("api.caption_jobs", level="ERROR") as logs,
            self.assertRaisesMessage(
                CommandError, "Could not generate captions for this job."
            ),
        ):
            self.run_command()
        # Operators get the provider error in the log; the job keeps a generic one.
        self.assertIn(str(self.job.id), logs.output[0])
        self.assertIn("provider details", logs.output[0])
        self.job.refresh_from_db()
        self.assertEqual(self.job.state, Job.State.FAILED)
        self.assertEqual(self.job.failed_stage, Job.Stage.CAPTIONING)
        self.assertEqual(self.job.error_code, "CAPTIONING_FAILED")
        self.assertEqual(
            self.job.error_message, "Could not generate captions for this job."
        )
        self.assertIsNone(self.job.caption_location)
        self.assertIsNotNone(self.job.finished_at)

        self.caption.side_effect = lambda media, output: output.write_text("WEBVTT\n")
        self.run_command()
        self.assertEqual(self.job.state, Job.State.COMPLETED)
        self.assertEqual(self.job.captioning_attempts, 2)
        self.assertIsNone(self.job.failed_stage)
        self.assertIsNone(self.job.error_message)

    def test_rejects_job_already_captioning(self):
        self.job.state = Job.State.CAPTIONING
        self.job.save(update_fields=["state"])
        with self.assertRaisesMessage(CommandError, "Job is not ready for captioning."):
            self.run_command()
        self.caption.assert_not_called()

    def test_rejects_media_outside_job_directory(self):
        other_media = self.data_dir / "other.wav"
        other_media.touch()
        self.media.unlink()
        self.media.symlink_to(other_media)

        with self.assertRaisesMessage(
            CommandError, "Job must point to an existing media file"
        ):
            self.run_command()
        self.job.refresh_from_db()
        self.assertEqual(self.job.state, Job.State.QUEUED_CAPTIONING)
        self.caption.assert_not_called()
