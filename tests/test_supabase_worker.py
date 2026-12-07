import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import supabase_worker


class SupabaseWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.output_root = Path(self.temp_dir.name)
        self.job = {
            "id": "job-id",
            "owner_id": "owner-id",
            "project_id": "project-id",
            "source_url": "https://youtu.be/example",
            "settings": {"targetCount": 1},
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def fake_process(self, clips):
        def start(command, **_kwargs):
            output_dir = self.output_root / command[command.index("--job-id") + 1]
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "status.json").write_text(
                json.dumps({"status": "completed", "progress": 100}),
                encoding="utf-8",
            )
            (output_dir / "manifest.json").write_text(
                json.dumps({
                    "title": "Source video",
                    "channel": "Channel",
                    "duration": 120,
                    "clips": clips,
                }),
                encoding="utf-8",
            )
            for clip in clips:
                (output_dir / clip["mp4"]).write_bytes(b"video")
                if clip.get("srtId"):
                    (output_dir / clip["srtId"]).write_text("subtitle", encoding="utf-8")
                if clip.get("srtEn"):
                    (output_dir / clip["srtEn"]).write_text("subtitle", encoding="utf-8")
            return Mock(poll=Mock(return_value=0), wait=Mock(return_value=0))

        return start

    def test_completed_job_uploads_outputs_and_persists_clips(self):
        clip = {
            "mp4": "clip-1.mp4",
            "srtId": "clip-1.id.srt",
            "srtEn": "",
            "title": "Clip title",
            "hook": "Clip hook",
            "languageMode": "id_only",
            "aspectRatio": "9:16",
            "duration": 20,
            "viralScore": 80,
            "styleName": "hormozi",
        }
        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([clip])),
            patch.object(supabase_worker, "upload_file") as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request") as api_request,
        ):
            supabase_worker.process_job(self.job)

        self.assertEqual(upload_file.call_count, 3)
        self.assertEqual(api_request.call_args.args[:2], ("POST", "/rest/v1/generated_clips"))
        self.assertEqual(api_request.call_args.kwargs["json"][0]["storage_path"], "owner-id/job-id/clip-1.mp4")
        self.assertEqual(update_project.call_args.args[1]["status"], "completed")
        self.assertEqual(update_job.call_args.args[1]["status"], "completed")
        self.assertFalse((self.output_root / "job-id").exists())

    def test_empty_manifest_marks_job_failed_without_uploading(self):
        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([])),
            patch.object(supabase_worker, "upload_file") as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request"),
            self.assertLogs("klipper-worker", level="ERROR"),
        ):
            supabase_worker.process_job(self.job)

        upload_file.assert_not_called()
        self.assertEqual(update_project.call_args.args[1]["status"], "failed")
        self.assertEqual(update_job.call_args.args[1]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
