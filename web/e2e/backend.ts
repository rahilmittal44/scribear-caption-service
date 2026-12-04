// Move a job through states the service cannot reach by itself yet: there is
// no acquisition worker, so a submitted job stays queued. These helpers run
// inside the backend container and use the same model methods as the worker.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const REPO_ROOT = fileURLToPath(new URL("../..", import.meta.url));
const COMPOSE_PROJECT = process.env.E2E_COMPOSE_PROJECT;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export const SAMPLE_VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nExample caption text.\n";

function djangoShell(jobId: string, body: string): void {
  if (!UUID.test(jobId)) throw new Error(`Not a job ID: ${jobId}`);
  const code = [
    "from pathlib import Path",
    "from django.conf import settings",
    "from api.models import Job",
    `job = Job.objects.get(pk="${jobId}")`,
    "vtt = Path(settings.SCRIBEAR_DATA_DIR) / job.relative_caption_path",
    body,
  ].join("\n");
  const project = COMPOSE_PROJECT ? ["-p", COMPOSE_PROJECT] : [];
  execFileSync(
    "docker",
    ["compose", ...project, "exec", "-T", "backend", "python", "manage.py", "shell", "-c", code],
    { cwd: REPO_ROOT, stdio: "pipe" },
  );
}

export function markProcessing(jobId: string): void {
  djangoShell(jobId, "Job.objects.filter(pk=job.pk).update(state=Job.State.CAPTIONING)");
}

export function markCompleted(jobId: string): void {
  djangoShell(
    jobId,
    [
      "vtt.parent.mkdir(parents=True, exist_ok=True)",
      `vtt.write_text(${JSON.stringify(SAMPLE_VTT)})`,
      "job.complete_captioning()",
    ].join("\n"),
  );
}

export function markFailed(jobId: string): void {
  djangoShell(jobId, "job.fail_captioning()");
}

export function deleteCaptionFile(jobId: string): void {
  djangoShell(jobId, "vtt.unlink()");
}
