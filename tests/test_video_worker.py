import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from scripts.video_worker import (
    ProcessingCancelled,
    active_intervals,
    build_video_filter,
    choose_clip_windows,
    download_source,
    format_srt_timestamp,
    parse_silence_intervals,
    run_command,
    transcribe_source,
    transition_intervals,
    write_clip_srt,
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

    def test_srt_is_clipped_and_rebased_to_each_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            subtitle_path = Path(folder) / "subtitles" / "clip-1.srt"
            has_captions = write_clip_srt(
                [
                    {"start": 1.0, "end": 2.5, "text": " first line "},
                    {"start": 2.5, "end": 4.0, "text": "second line"},
                    {"start": 5.0, "end": 6.0, "text": "outside clip"},
                ],
                1.5,
                4.0,
                subtitle_path,
            )

            self.assertTrue(has_captions)
            self.assertEqual(
                subtitle_path.read_text(encoding="utf-8-sig"),
                "1\n00:00:00,000 --> 00:00:01,000\nfirst line\n\n"
                "2\n00:00:01,000 --> 00:00:02,500\nsecond line\n\n",
            )
            self.assertEqual(format_srt_timestamp(3661.234), "01:01:01,234")

    def test_vibrant_filter_adds_caption_style_and_color_effects(self):
        video_filter = build_video_filter(
            (1080, 1920),
            {"punchZoom": False, "visualStyle": "vibrant"},
            Path("captions.srt"),
        )

        self.assertIn("saturation=1.18", video_filter)
        self.assertIn("vignette=PI/5", video_filter)
        self.assertIn("subtitles=filename=", video_filter)
        self.assertIn("FontSize=16", video_filter)
        self.assertIn("Alignment=2,MarginV=157", video_filter)
        self.assertIn("MarginL=65,MarginR=65", video_filter)
        self.assertIn("force_style=", video_filter)

    def test_subtitle_position_selects_top_middle_or_bottom_alignment(self):
        for position, alignment in [("top", 8), ("center", 5), ("bottom", 2)]:
            with self.subTest(position=position):
                video_filter = build_video_filter(
                    (1080, 1920),
                    {"visualStyle": "none", "subtitlePosition": position},
                    Path("captions.srt"),
                )
                self.assertIn(f"Alignment={alignment}", video_filter)

    def test_no_subtitle_filter_skips_subtitle_rendering(self):
        video_filter = build_video_filter(
            (1080, 1920),
            {"visualStyle": "none", "subtitleEnabled": False},
        )

        self.assertNotIn("subtitles=", video_filter)

    def test_transition_intervals_cover_clip_edges_and_detected_scenes(self):
        self.assertEqual(
            transition_intervals(10, "clip_edges", [5]),
            [(0.0, 1.0), (9.0, 10)],
        )
        self.assertEqual(
            transition_intervals(10, "scene_cuts", [0, 5, 10]),
            [(4.65, 5.35)],
        )
        self.assertEqual(
            transition_intervals(10, "both", [5]),
            [(0.0, 1.0), (4.65, 5.35), (9.0, 10)],
        )

    def test_fire_and_shadow_filters_are_enabled_only_during_transitions(self):
        fire_filter = build_video_filter(
            (360, 640),
            {"transitionEffect": "fire", "transitionPlacement": "scene_cuts"},
            duration=10,
            transition_points=[5],
        )
        shadow_filter = build_video_filter(
            (360, 640),
            {"transitionEffect": "shadow", "transitionPlacement": "clip_edges"},
            duration=10,
        )

        self.assertIn("colorbalance=rs=0.95", fire_filter)
        self.assertIn("between(t,4.650,5.350)", fire_filter)
        self.assertIn("brightness=-0.55", shadow_filter)
        self.assertIn("vignette=PI/4", shadow_filter)
        self.assertIn("between(t,0.000,1.000)", shadow_filter)

    def test_transcription_accepts_auto_and_selected_language_modes(self):
        calls = {"transcribe_options": []}

        class FakeWhisperModel:
            def __init__(self, model_name, **options):
                calls["model"] = model_name
                calls["options"] = options

            def transcribe(self, source, **options):
                calls["source"] = source
                calls["transcribe_options"].append(options)
                return iter([SimpleNamespace(start=0.5, end=1.5, text=" Halo")]), SimpleNamespace(language="id")

        fake_module = ModuleType("faster_whisper")
        fake_module.WhisperModel = FakeWhisperModel
        with (
            patch.dict(sys.modules, {"faster_whisper": fake_module}),
            patch.dict(os.environ, {"WHISPER_MODEL": "small"}),
            patch("scripts.video_worker.check_cancelled"),
        ):
            transcript, language = transcribe_source(Path("source.mp4"), "id")
            transcribe_source(Path("source.mp4"), "auto")

        self.assertEqual(language, "id")
        self.assertEqual(transcript, [{"start": 0.5, "end": 1.5, "text": " Halo"}])
        self.assertEqual(calls["model"], "small")
        self.assertEqual(calls["options"], {"device": "cpu", "compute_type": "int8"})
        self.assertEqual(calls["source"], "source.mp4")
        self.assertEqual(
            calls["transcribe_options"],
            [
                {"vad_filter": True, "word_timestamps": False, "language": "id"},
                {"vad_filter": True, "word_timestamps": False},
            ],
        )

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
