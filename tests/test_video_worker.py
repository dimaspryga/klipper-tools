import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.video_worker import (
    ProcessingCancelled,
    active_intervals,
    choose_clip_windows,
    download_source,
    parse_silence_intervals,
    run_command,
)


class VideoWorkerTests(unittest.TestCase):
    def test_silence_parser_handles_closed_and_trailing_intervals(self):
        output = (
            "silence_start: 2.5\n"
            "silence_end: 5.0 | silence_duration: 2.5\n"
            "silence_start: 9.0\n"
        )

        self.assertEqual(
            parse_silence_intervals(output, 12.0),
            [(2.5, 5.0), (9.0, 12.0)],
        )

    def test_active_intervals_exclude_detected_silence(self):
        self.assertEqual(
            active_intervals(10, [(2, 4), (7, 9)]),
            [(0.0, 2), (4, 7), (9, 10)],
        )

    def test_audio_activity_ranks_windows_without_overlap(self):
        clips = choose_clip_windows(
            duration=120,
            active=[(48, 76)],
            scene_times=[],
            target_count=2,
            duration_range="15-30s",
            has_audio=True,
        )

        self.assertEqual(len(clips), 2)
        best_active_overlap = max(
            min(clip["end"], 76) - max(clip["start"], 48)
            for clip in clips
        )
        self.assertGreaterEqual(best_active_overlap, 20)
        self.assertLessEqual(clips[0]["end"], clips[1]["start"])

    def test_scene_activity_can_select_clips_without_audio(self):
        clips = choose_clip_windows(
            duration=120,
            active=[],
            scene_times=[45, 50, 55, 60],
            target_count=1,
            duration_range="15-30s",
            has_audio=False,
        )

        self.assertEqual(len(clips), 1)
        self.assertLessEqual(clips[0]["start"], 45)
        self.assertGreaterEqual(clips[0]["end"], 60)

    def test_cancel_file_terminates_running_media_command(self):
        with tempfile.TemporaryDirectory() as folder:
            cancel_file = Path(folder) / "cancel_requested"
            timer = threading.Timer(0.1, cancel_file.touch)
            timer.start()
            try:
                with patch("scripts.video_worker.CANCEL_FILE", cancel_file):
                    with self.assertRaises(ProcessingCancelled):
                        run_command(
                            [sys.executable, "-c", "import time; time.sleep(20)"],
                            timeout=30,
                        )
            finally:
                timer.cancel()

    def test_run_command_streams_output_lines_to_callback(self):
        output_lines = []
        output = run_command(
            [sys.executable, "-c", "print('first'); print('second')"],
            timeout=10,
            on_output_line=output_lines.append,
        )

        self.assertEqual(output, "first\nsecond\n")
        self.assertEqual(output_lines, ["first\n", "second\n"])

    def test_download_source_reports_yt_dlp_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            progress = []

            def fake_run_command(command, timeout, on_output_line):
                output_template = command[command.index("-o") + 1]
                Path(output_template.replace("%(ext)s", "mp4")).write_bytes(b"video")
                on_output_line("__KLIPPER_PROGRESS__25.0\n")
                return ""

            with patch("scripts.video_worker.run_command", side_effect=fake_run_command):
                download_source("https://example.test/video", Path(folder), progress.append)

            self.assertEqual(progress, [25.0])


if __name__ == "__main__":
    unittest.main()
