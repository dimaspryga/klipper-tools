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

    def test_api_request_includes_http_error_body(self):
        response = Mock(text='{"message":"MIME type application/zip is not allowed"}')
        response.raise_for_status.side_effect = supabase_worker.requests.HTTPError("400 Client Error")
        with (
            patch.object(supabase_worker, "service_headers", return_value={}),
            patch.object(supabase_worker.requests, "request", return_value=response),
            self.assertRaisesRegex(supabase_worker.requests.HTTPError, "MIME type application/zip is not allowed"),
        ):
            supabase_worker.api_request("POST", "/storage/v1/object/clips-output/test.zip")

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
            return Mock(poll=Mock(return_value=0), wait=Mock(return_value=0))

        return start

    def test_completed_job_uploads_outputs_and_persists_clips(self):
        clip = {
            "mp4": "clip-1.mp4",
            "title": "Clip title",
            "hook": "Clip hook",
            "aspectRatio": "9:16",
            "duration": 20,
        }
        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([clip])),
            patch.object(supabase_worker, "upload_file") as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request") as api_request,
            patch.object(supabase_worker, "record_activity") as record_activity,
            patch.object(supabase_worker, "read_job_control", return_value={"status": "rendering", "cancel_requested": False}),
        ):
            supabase_worker.process_job(self.job)

        self.assertEqual(upload_file.call_count, 2)
        self.assertEqual(api_request.call_args.args[:2], ("POST", "/rest/v1/generated_clips"))
        self.assertEqual(api_request.call_args.kwargs["json"][0]["storage_path"], "owner-id/job-id/clip-1.mp4")
        self.assertEqual(api_request.call_args.kwargs["json"][0]["language_mode"], "none")
        self.assertEqual(update_project.call_args.args[1]["status"], "completed")
        self.assertEqual(update_job.call_args.args[1]["status"], "completed")
        record_activity.assert_any_call("job-id", "owner-id", "Selesai. 1 klip siap diunduh.")
        self.assertFalse((self.output_root / "job-id").exists())

    def test_empty_manifest_marks_job_failed_without_uploading(self):
        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([])),
            patch.object(supabase_worker, "upload_file") as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request"),
            patch.object(supabase_worker, "record_activity"),
            patch.object(supabase_worker, "read_job_control", return_value={"status": "rendering", "cancel_requested": False}),
            self.assertLogs("klipper-worker", level="ERROR"),
        ):
            supabase_worker.process_job(self.job)

        upload_file.assert_not_called()
        self.assertEqual(update_project.call_args.args[1]["status"], "failed")
        self.assertEqual(update_job.call_args.args[1]["status"], "failed")

    def test_cancel_request_stops_child_and_marks_job_cancelled(self):
        process = Mock()
        process.poll.side_effect = [None, 0]
        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker.subprocess, "Popen", return_value=process),
            patch.object(supabase_worker, "upload_file") as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request"),
            patch.object(supabase_worker, "record_activity"),
            patch.object(supabase_worker, "read_job_control", return_value={"status": "cancelling", "cancel_requested": True}),
        ):
            supabase_worker.process_job(self.job)

        process.wait.assert_called_once_with(timeout=45)
        upload_file.assert_not_called()
        self.assertEqual(update_project.call_args.args[1]["status"], "cancelled")
        self.assertEqual(update_job.call_args.args[1]["status"], "cancelled")
        self.assertTrue(update_job.call_args.kwargs["allow_cancel"])

    def test_upload_file_retries_transient_ssl_errors_with_fresh_file_handle(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            video.write_bytes(b"video")
            with (
                patch.object(
                    supabase_worker,
                    "api_request",
                    side_effect=[
                        supabase_worker.requests.exceptions.SSLError("connection closed"),
                        None,
                    ],
                ) as api_request,
                patch.object(supabase_worker.time, "sleep") as sleep,
            ):
                supabase_worker.upload_file(str(video), "owner/job/clip.mp4", "video/mp4")

        self.assertEqual(api_request.call_count, 2)
        first_handle = api_request.call_args_list[0].kwargs["data"]
        second_handle = api_request.call_args_list[1].kwargs["data"]
        self.assertIsNot(first_handle, second_handle)
        sleep.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
