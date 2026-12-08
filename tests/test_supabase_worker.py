import json
import tempfile
import threading
import unittest
import zipfile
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
                if clip.get("srt"):
                    subtitle_path = output_dir / clip["srt"]
                    subtitle_path.parent.mkdir(parents=True, exist_ok=True)
                    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
            return Mock(poll=Mock(return_value=0), wait=Mock(return_value=0))

        return start

    def test_completed_job_uploads_outputs_and_persists_clips(self):
        clip = {
            "mp4": "clip-1.mp4",
            "title": "Clip title",
            "hook": "Clip hook",
            "aspectRatio": "9:16",
            "duration": 20,
            "srt": "subtitles/clip-1.srt",
        }
        archive_entries = []

        def capture_uploaded_archive(local_path, _storage_path, content_type):
            if content_type == "application/zip":
                with zipfile.ZipFile(local_path) as archive:
                    archive_entries.extend(archive.namelist())

        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([clip])),
            patch.object(supabase_worker, "upload_file", side_effect=capture_uploaded_archive) as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request") as api_request,
            patch.object(supabase_worker, "record_activity") as record_activity,
            patch.object(supabase_worker, "read_job_control", return_value={"status": "rendering", "cancel_requested": False}),
        ):
            supabase_worker.process_job(self.job)

        self.assertEqual(upload_file.call_count, 3)
        self.assertEqual(upload_file.call_args_list[1].args[1], "owner-id/job-id/subtitles/clip-1.srt")
        self.assertIn("subtitles/clip-1.srt", archive_entries)
        self.assertEqual(api_request.call_args.args[:2], ("POST", "/rest/v1/generated_clips"))
        self.assertEqual(api_request.call_args.kwargs["json"][0]["storage_path"], "owner-id/job-id/clip-1.mp4")
        self.assertEqual(api_request.call_args.kwargs["json"][0]["caption_srt_id"], "owner-id/job-id/subtitles/clip-1.srt")
        self.assertEqual(api_request.call_args.kwargs["json"][0]["language_mode"], "none")
        self.assertEqual(update_project.call_args.args[1]["status"], "completed")
        self.assertEqual(update_job.call_args.args[1]["status"], "completed")
        record_activity.assert_any_call("job-id", "owner-id", "Selesai. 1 klip siap diunduh.")
        self.assertFalse((self.output_root / "job-id").exists())

    def test_oversized_archive_is_saved_locally_and_job_completes(self):
        clip = {
            "mp4": "clip-1.mp4",
            "title": "Clip title",
            "hook": "Clip hook",
            "aspectRatio": "9:16",
            "duration": 20,
        }
        response = supabase_worker.requests.Response()
        response.status_code = 400
        response._content = json.dumps({
            "statusCode": "413",
            "error": "Payload too large",
            "code": "EntityTooLarge",
        }).encode("utf-8")
        upload_error = supabase_worker.requests.HTTPError("400 Client Error", response=response)
        downloads_root = self.output_root / "Downloads" / "Klipper"

        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker, "LOCAL_ARCHIVE_ROOT", downloads_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([clip])),
            patch.object(supabase_worker, "upload_file", side_effect=[None, upload_error]),
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request"),
            patch.object(supabase_worker, "record_activity") as record_activity,
            patch.object(supabase_worker, "read_job_control", return_value={"status": "rendering", "cancel_requested": False}),
        ):
            supabase_worker.process_job(self.job)

        final_job_update = update_job.call_args.args[1]
        self.assertEqual(final_job_update["status"], "completed")
        self.assertIsNone(final_job_update["archive_path"])
        self.assertEqual(final_job_update["local_archive_path"], str(downloads_root / "klipper-job-id.zip"))
        self.assertTrue((downloads_root / "klipper-job-id.zip").is_file())
        self.assertEqual(update_project.call_args.args[1]["status"], "completed")
        record_activity.assert_any_call(
            "job-id",
            "owner-id",
            f"ZIP melebihi batas ukuran Supabase; tersimpan di PC worker: {downloads_root / 'klipper-job-id.zip'}",
            "warning",
        )

    def test_oversized_archive_is_saved_locally_and_job_completes(self):
        clip = {
            "mp4": "clip-1.mp4",
            "title": "Clip title",
            "hook": "Clip hook",
            "aspectRatio": "9:16",
            "duration": 20,
        }
        response = supabase_worker.requests.Response()
        response.status_code = 400
        response._content = json.dumps({
            "statusCode": "413",
            "error": "Payload too large",
            "code": "EntityTooLarge",
        }).encode("utf-8")
        upload_error = supabase_worker.requests.HTTPError("400 Client Error", response=response)
        downloads_root = self.output_root / "Downloads" / "Klipper"

        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker, "LOCAL_ARCHIVE_ROOT", downloads_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([clip])),
            patch.object(supabase_worker, "upload_file", side_effect=[None, upload_error]),
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request"),
            patch.object(supabase_worker, "record_activity") as record_activity,
            patch.object(supabase_worker, "read_job_control", return_value={"status": "rendering", "cancel_requested": False}),
        ):
            supabase_worker.process_job(self.job)

        final_job_update = update_job.call_args.args[1]
        self.assertEqual(final_job_update["status"], "completed")
        self.assertIsNone(final_job_update["archive_path"])
        self.assertEqual(final_job_update["local_archive_path"], str(downloads_root / "klipper-job-id.zip"))
        self.assertTrue((downloads_root / "klipper-job-id.zip").is_file())
        self.assertEqual(update_project.call_args.args[1]["status"], "completed")
        record_activity.assert_any_call(
            "job-id",
            "owner-id",
            f"ZIP melebihi batas ukuran Supabase; tersimpan di PC worker: {downloads_root / 'klipper-job-id.zip'}",
            "warning",
        )

    def test_oversized_clip_is_saved_in_local_archive_without_failing_job(self):
        clip = {
            "mp4": "clip-1.mp4",
            "title": "Clip title",
            "hook": "Clip hook",
            "aspectRatio": "9:16",
            "duration": 20,
            "srt": "subtitles/clip-1.srt",
        }
        response = supabase_worker.requests.Response()
        response.status_code = 400
        response._content = json.dumps({
            "statusCode": "413",
            "error": "Payload too large",
            "code": "EntityTooLarge",
        }).encode("utf-8")
        upload_error = supabase_worker.requests.HTTPError("400 Client Error", response=response)
        downloads_root = self.output_root / "Downloads" / "Klipper"

        with (
            patch.object(supabase_worker, "OUTPUT_ROOT", self.output_root),
            patch.object(supabase_worker, "LOCAL_ARCHIVE_ROOT", downloads_root),
            patch.object(supabase_worker.subprocess, "Popen", side_effect=self.fake_process([clip])),
            patch.object(supabase_worker, "upload_file", side_effect=upload_error) as upload_file,
            patch.object(supabase_worker, "update_job") as update_job,
            patch.object(supabase_worker, "update_project") as update_project,
            patch.object(supabase_worker, "api_request") as api_request,
            patch.object(supabase_worker, "record_activity") as record_activity,
            patch.object(supabase_worker, "read_job_control", return_value={"status": "rendering", "cancel_requested": False}),
        ):
            supabase_worker.process_job(self.job)

        archive_path = downloads_root / "klipper-job-id.zip"
        with zipfile.ZipFile(archive_path) as archive:
            self.assertIn("clip-1.mp4", archive.namelist())
            self.assertIn("subtitles/clip-1.srt", archive.namelist())
        self.assertEqual(upload_file.call_count, 1)
        self.assertEqual(update_job.call_args.args[1]["status"], "completed")
        self.assertEqual(update_job.call_args.args[1]["local_archive_path"], str(archive_path))
        self.assertEqual(update_project.call_args.args[1]["status"], "completed")
        api_request.assert_not_called()
        record_activity.assert_any_call(
            "job-id",
            "owner-id",
            "Klip 1/1 melewati batas ukuran Supabase; semua hasil akan disimpan dalam ZIP lokal.",
            "warning",
        )

    def test_local_archive_open_endpoint_opens_only_saved_job_archive(self):
        job_id = "d3676280-5e29-44ac-b99f-06e01892f356"
        downloads_root = self.output_root / "Downloads" / "Klipper"
        downloads_root.mkdir(parents=True)
        archive_path = downloads_root / f"klipper-{job_id}.zip"
        archive_path.write_bytes(b"zip")
        with patch.object(supabase_worker, "LOCAL_ARCHIVE_ROOT", downloads_root):
            server = supabase_worker.ThreadingHTTPServer(
                ("127.0.0.1", 0),
                supabase_worker.LocalArchiveHandler,
            )
            server_thread = threading.Thread(target=server.serve_forever)
            server_thread.start()
            try:
                port = server.server_address[1]
                with patch.object(supabase_worker.subprocess, "Popen") as open_file:
                    response = supabase_worker.requests.get(
                        f"http://127.0.0.1:{port}/open/{job_id}",
                        timeout=5,
                    )
                self.assertEqual(response.status_code, 200)
                self.assertIn(str(archive_path), response.text)
                if supabase_worker.os.name == "nt":
                    expected_command = ["explorer.exe", "/select,", str(archive_path)]
                elif supabase_worker.sys.platform == "darwin":
                    expected_command = ["open", "-R", str(archive_path)]
                else:
                    expected_command = ["xdg-open", str(archive_path.parent)]
                open_file.assert_called_once_with(expected_command)
            finally:
                server.shutdown()
                server.server_close()
                server_thread.join()

    def test_local_archive_open_endpoint_finds_legacy_downloads_archive(self):
        job_id = "d3676280-5e29-44ac-b99f-06e01892f356"
        new_root = self.output_root / "D" / "Downloads" / "Klipper"
        legacy_root = self.output_root / "C" / "Users" / "Downloads" / "Klipper"
        legacy_root.mkdir(parents=True)
        archive_path = legacy_root / f"klipper-{job_id}.zip"
        archive_path.write_bytes(b"zip")
        with (
            patch.object(supabase_worker, "LOCAL_ARCHIVE_ROOT", new_root),
            patch.object(supabase_worker, "LEGACY_LOCAL_ARCHIVE_ROOT", legacy_root),
        ):
            server = supabase_worker.ThreadingHTTPServer(
                ("127.0.0.1", 0),
                supabase_worker.LocalArchiveHandler,
            )
            server_thread = threading.Thread(target=server.serve_forever)
            server_thread.start()
            try:
                port = server.server_address[1]
                with patch.object(supabase_worker.subprocess, "Popen"):
                    response = supabase_worker.requests.get(
                        f"http://127.0.0.1:{port}/open/{job_id}",
                        timeout=5,
                    )
                self.assertEqual(response.status_code, 200)
                self.assertIn(str(archive_path), response.text)
            finally:
                server.shutdown()
                server.server_close()
                server_thread.join()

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
