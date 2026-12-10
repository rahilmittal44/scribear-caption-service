import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("api", "0004_remove_duplicate_attempts_check")]
AFTER = [("api", "0005_one_status_per_job")]
URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.mark.django_db(transaction=True)
def test_old_jobs_map_to_the_four_statuses_with_one_live_job_per_video():
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    old_job = executor.loader.project_state(BEFORE).apps.get_model("api", "Job")
    older, newer = (
        old_job.objects.create(session_id="s", media_url=URL, state="COMPLETED")
        for _ in range(2)
    )
    stuck = old_job.objects.create(session_id="s", media_url=URL, state="ACQUIRING")

    executor = MigrationExecutor(connection)
    executor.migrate(AFTER)
    job = executor.loader.project_state(AFTER).apps.get_model("api", "Job")

    assert job.objects.get(pk=newer.pk).status == "completed"
    for pk in (older.pk, stuck.pk):
        assert job.objects.get(pk=pk).status == "failed"
        assert "Submit the video again" in job.objects.get(pk=pk).error
