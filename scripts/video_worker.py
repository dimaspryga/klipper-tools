import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from queue import Empty, Queue
from threading import Thread
from datetime import datetime, timezone
from pathlib import Path


WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ROOT = WORKSPACE_ROOT / ".klipper-output"
SILENCE_EVENT = re.compile(r"silence_(start|end):\s*(-?\d+(?:\.\d+)?)")
SCENE_TIME = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
DOWNLOAD_PROGRESS = re.compile(r"__KLIPPER_PROGRESS__\s*([0-9]+(?:\.[0-9]+)?)")
CANCEL_FILE = None


class ProcessingCancelled(Exception):
    pass


def find_executable(environment_name, executable_name):
    configured = os.environ.get(environment_name)
    if configured:
        if not os.path.isfile(configured):
            raise RuntimeError(f"{environment_name} bukan file yang valid: {configured}")
        return configured
    return shutil.which(executable_name) or executable_name


def run_command(command, timeout, on_output_line=None):
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    deadline = time.monotonic() + timeout
    output = ""

    if on_output_line is not None:
        output_queue = Queue()

        def enqueue_output():
            try:
                for line in process.stdout:
                    output_queue.put(line)
            finally:
                process.stdout.close()
                output_queue.put(None)

        reader = Thread(target=enqueue_output, daemon=True)
        reader.start()
        stream_closed = False

        def stop_and_collect():
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            reader.join(timeout=10)
            if reader.is_alive():
                process.kill()
                process.wait()
                reader.join()
            while True:
                try:
                    line = output_queue.get_nowait()
                except Empty:
                    break
                if line is not None:
                    output_chunks.append(line)
            return "".join(output_chunks)

        output_chunks = []
        try:
            while process.poll() is None or not stream_closed:
                if CANCEL_FILE and CANCEL_FILE.exists():
                    stop_and_collect()
                    raise ProcessingCancelled("Permintaan stop diterima saat menjalankan proses media.")

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    collected = stop_and_collect()
                    raise subprocess.TimeoutExpired(command, timeout, output=collected)

                try:
                    line = output_queue.get(timeout=min(0.1, remaining))
                except Empty:
                    continue
                if line is None:
                    stream_closed = True
                    continue
                output_chunks.append(line)
                on_output_line(line)

            output = "".join(output_chunks)
        except Exception:
            if process.poll() is None:
                process.kill()
                process.wait()
            reader.join(timeout=10)
            raise

        if CANCEL_FILE and CANCEL_FILE.exists():
            raise ProcessingCancelled("Permintaan stop diterima saat proses media selesai.")
        if process.returncode:
            raise RuntimeError(output[-4000:] or f"Perintah gagal: {command[0]}")
        return output

    try:
        while True:
            if CANCEL_FILE and CANCEL_FILE.exists():
                process.terminate()
                try:
                    output, _ = process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    output, _ = process.communicate()
                raise ProcessingCancelled("Permintaan stop diterima saat menjalankan proses media.")

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.terminate()
                try:
                    output, _ = process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    output, _ = process.communicate()
                raise subprocess.TimeoutExpired(command, timeout, output=output)

            try:
                output, _ = process.communicate(timeout=min(1, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    except Exception:
        if process.poll() is None:
            process.kill()
            process.wait()
        raise

    if CANCEL_FILE and CANCEL_FILE.exists():
        raise ProcessingCancelled("Permintaan stop diterima saat proses media selesai.")
    if process.returncode:
        raise RuntimeError(output[-4000:] or f"Perintah gagal: {command[0]}")
    return output


def write_status(job_id, owner_id, project_id, status, progress, step, error=None):
    output_dir = OUTPUT_ROOT / job_id
    output_dir.mkdir(parents=True, exist_ok=True)
    values = {
        "id": job_id,
        "owner_id": owner_id,
        "project_id": project_id,
        "status": status,
        "progress": progress,
        "step": step,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if error:
        values["error"] = error
    with (output_dir / "status.json").open("w", encoding="utf-8") as file_handle:
        json.dump(values, file_handle, ensure_ascii=False)


def check_cancelled():
    if CANCEL_FILE and CANCEL_FILE.exists():
        raise ProcessingCancelled("Job dibatalkan oleh pengguna.")


def ffprobe_path(ffmpeg_path):
    executable_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    ffmpeg_file = Path(ffmpeg_path)
    if ffmpeg_file.is_file():
        sibling = ffmpeg_file.with_name(executable_name)
        if sibling.is_file():
            return str(sibling)
    return shutil.which("ffprobe") or "ffprobe"


def probe_media(source, ffprobe):
    output = run_command(
        [
            ffprobe,
            "-v", "error",
            "-show_entries", "format=duration:stream=codec_type",
            "-of", "json",
            str(source),
        ],
        timeout=120,
    )
    try:
        metadata = json.loads(output)
        duration = float(metadata.get("format", {}).get("duration") or 0)
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeError("FFprobe tidak dapat membaca metadata video.") from error
    streams = metadata.get("streams", [])
    has_video = any(stream.get("codec_type") == "video" for stream in streams)
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    if not has_video:
        raise RuntimeError("Sumber tidak memiliki stream video yang dapat diproses.")
    if duration <= 0:
        raise RuntimeError("Durasi video tidak valid atau tidak dapat dibaca.")
    return duration, has_audio


def parse_silence_intervals(output, duration):
    intervals = []
    pending_start = None
    for event in SILENCE_EVENT.finditer(output):
        event_type = event.group(1)
        timestamp = min(duration, max(0.0, float(event.group(2))))
        if event_type == "start":
            pending_start = timestamp
        elif pending_start is not None:
            if timestamp > pending_start:
                intervals.append((pending_start, timestamp))
            pending_start = None
    if pending_start is not None and duration > pending_start:
        intervals.append((pending_start, duration))
    return intervals


def active_intervals(duration, silence_intervals):
    active = []
    cursor = 0.0
    for silence_start, silence_end in sorted(silence_intervals):
        silence_start = min(duration, max(cursor, silence_start))
        silence_end = min(duration, max(silence_start, silence_end))
        if silence_start > cursor:
            active.append((cursor, silence_start))
        cursor = silence_end
    if cursor < duration:
        active.append((cursor, duration))
    return active


def analyze_media(source, ffmpeg, duration, has_audio):
    command = [ffmpeg, "-hide_banner", "-i", str(source)]
    if has_audio:
        command.extend(["-af", "silencedetect=noise=-35dB:d=0.4"])
    command.extend([
        "-vf", "fps=1,scale=320:-2,select='gt(scene,0.25)',showinfo",
        "-sn",
        "-dn",
        "-f", "null",
        "-",
    ])
    output = run_command(command, timeout=max(900, int(duration * 2)))
    silence = parse_silence_intervals(output, duration) if has_audio else []
    active = active_intervals(duration, silence) if has_audio else []
    scene_times = sorted({
        float(match.group(1))
        for match in SCENE_TIME.finditer(output)
        if 0 < float(match.group(1)) < duration
    })
    return active, scene_times


def active_duration(start, end, intervals):
    return sum(
        max(0.0, min(end, interval_end) - max(start, interval_start))
        for interval_start, interval_end in intervals
    )


def choose_clip_windows(duration, active, scene_times, target_count, duration_range, has_audio):
    duration_limits = {
        "15-30s": (15.0, 30.0),
        "30-60s": (30.0, 60.0),
        "60-90s": (60.0, 90.0),
    }
    if duration_range not in duration_limits:
        raise ValueError(f"Rentang durasi tidak didukung: {duration_range}")
    if target_count < 1 or target_count > 5:
        raise ValueError("Jumlah klip harus antara 1 dan 5.")

    minimum, maximum = duration_limits[duration_range]
    window_length = min(duration, (minimum + maximum) / 2)
    if window_length <= 0:
        return []

    final_start = max(0.0, duration - window_length)
    stride = max(1.0, min(5.0, window_length / 10))
    starts = [index * stride for index in range(int(final_start / stride) + 1)]
    if not starts or final_start - starts[-1] > 0.01:
        starts.append(final_start)

    candidates = []
    for start in starts:
        end = min(duration, start + window_length)
        length = end - start
        if length <= 0:
            continue
        active_ratio = active_duration(start, end, active) / length if has_audio else 0.0
        scene_count = sum(start <= scene_time < end for scene_time in scene_times)
        candidates.append((active_ratio, scene_count, start, end))

    maximum_scene_count = max((candidate[1] for candidate in candidates), default=0)
    ranked_candidates = []
    for active_ratio, scene_count, start, end in candidates:
        scene_ratio = scene_count / maximum_scene_count if maximum_scene_count else 0.0
        score = 0.75 * active_ratio + 0.25 * scene_ratio if has_audio else scene_ratio
        ranked_candidates.append((score, start, end))
    ranked_candidates.sort(key=lambda item: (-item[0], item[1]))
    selected = []
    for _, start, end in ranked_candidates:
        if any(start < selected_end and end > selected_start for selected_start, selected_end in selected):
            continue
        selected.append((start, end))
        if len(selected) == target_count:
            break
    selected.sort(key=lambda item: item[0])
    return [{"start": start, "end": end} for start, end in selected]


def format_time(value):
    total_seconds = max(0, int(value))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def format_srt_timestamp(value):
    milliseconds = max(0, round(value * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"


def write_clip_srt(segments, start, end, output_path):
    cues = []
    for segment in segments:
        text = segment["text"].strip()
        segment_start = max(start, segment["start"])
        segment_end = min(end, segment["end"])
        if not text or segment_end <= segment_start:
            continue
        cues.append(
            (
                segment_start - start,
                segment_end - start,
                text,
            )
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="\n") as file_handle:
        for index, (cue_start, cue_end, text) in enumerate(cues, start=1):
            file_handle.write(
                f"{index}\n"
                f"{format_srt_timestamp(cue_start)} --> {format_srt_timestamp(cue_end)}\n"
                f"{text}\n\n"
            )

    return bool(cues)


def transcribe_source(source, language="auto"):
    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        raise RuntimeError(
            "Subtitle otomatis memerlukan faster-whisper. Jalankan "
            "'py -3.12 -m pip install -r requirements-worker.txt' pada PC worker."
        ) from error

    model_name = os.environ.get("WHISPER_MODEL", "base").strip() or "base"
    try:
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        transcribe_options = {
            "vad_filter": True,
            "word_timestamps": False,
        }
        if language != "auto":
            transcribe_options["language"] = language
        segments, info = model.transcribe(str(source), **transcribe_options)
        transcript = []
        for segment in segments:
            check_cancelled()
            transcript.append({
                "start": float(segment.start),
                "end": float(segment.end),
                "text": segment.text,
            })
    except ProcessingCancelled:
        raise
    except Exception as error:
        raise RuntimeError(
            f"Transkripsi lokal gagal memakai model '{model_name}': {error}"
        ) from error
    return transcript, getattr(info, "language", None)


def escape_filter_path(path):
    return (
        Path(path).resolve().as_posix()
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace(",", "\\,")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def transition_intervals(duration, placement, transition_points):
    if placement not in {"clip_edges", "scene_cuts", "both"}:
        raise ValueError(f"Lokasi transisi tidak didukung: {placement}")

    intervals = []
    if placement in {"clip_edges", "both"}:
        edge_duration = min(1.0, duration)
        intervals.extend([
            (0.0, edge_duration),
            (duration - edge_duration, duration),
        ])
    if placement in {"scene_cuts", "both"}:
        intervals.extend(
            (max(0.0, point - 0.35), min(duration, point + 0.35))
            for point in transition_points
            if 0 < point < duration
        )

    merged = []
    for interval_start, interval_end in sorted(intervals):
        if merged and interval_start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], interval_end))
        else:
            merged.append((interval_start, interval_end))
    return merged


def build_video_filter(dimensions, settings, subtitle_path=None, duration=None, transition_points=None):
    width, height = dimensions
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )
    if settings.get("punchZoom", False):
        video_filter += f",zoompan=z='min(zoom+0.001,1.08)':d=1:s={width}x{height}:fps=30"

    visual_style = settings.get("visualStyle", "vibrant")
    if visual_style == "vibrant":
        video_filter += ",eq=contrast=1.08:saturation=1.18,vignette=PI/5"
    elif visual_style == "clean":
        video_filter += ",eq=contrast=1.03:saturation=1.05"

    transition_effect = settings.get("transitionEffect", "none")
    if transition_effect not in {"none", "fire", "shadow"}:
        raise ValueError(f"Efek transisi tidak didukung: {transition_effect}")
    if transition_effect != "none" and duration is not None:
        placement = settings.get("transitionPlacement", "clip_edges")
        intervals = transition_intervals(duration, placement, transition_points or [])
        if intervals:
            expression = "+".join(
                f"between(t,{interval_start:.3f},{interval_end:.3f})"
                for interval_start, interval_end in intervals
            )
            if transition_effect == "fire":
                video_filter += (
                    ",colorbalance=rs=0.95:gs=0.35:bs=-0.45:"
                    f"enable='{expression}'"
                    ",eq=brightness=0.22:saturation=1.85:"
                    f"enable='{expression}'"
                )
            else:
                video_filter += (
                    ",eq=brightness=-0.55:contrast=1.28:"
                    f"enable='{expression}'"
                    ",vignette=PI/4:"
                    f"enable='{expression}'"
                )

    if subtitle_path:
        font_size = max(16, min(16, round(height * 0.008333)))
        subtitle_position = settings.get("subtitlePosition", "bottom")
        alignment_by_position = {"top": 8, "center": 5, "bottom": 2}
        if subtitle_position not in alignment_by_position:
            raise ValueError(f"Posisi subtitle tidak didukung: {subtitle_position}")
        vertical_margin = round(height * 0.082) if subtitle_position != "center" else 0
        horizontal_margin = round(width * 0.06)
        subtitle_style = (
            "FontName=Arial,"
            f"FontSize={font_size},"
            "PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H00001A70,"
            "BackColour=&H80090912,"
            "BorderStyle=1,Outline=2,Shadow=1,"
            f"Alignment={alignment_by_position[subtitle_position]},MarginV={vertical_margin},"
            f"MarginL={horizontal_margin},MarginR={horizontal_margin},Bold=1"
        )
        escaped_path = escape_filter_path(subtitle_path)
        video_filter += (
            f",subtitles=filename='{escaped_path}':"
            f"force_style='{subtitle_style}'"
        )

    return video_filter + ",format=yuv420p"


def download_source(url, workdir, on_progress=None):
    output_template = str(workdir / "source.%(ext)s")
    def handle_output_line(line):
        match = DOWNLOAD_PROGRESS.search(line)
        if match and on_progress:
            on_progress(float(match.group(1)))

    output = run_command(
        [
            sys.executable,
            "-m", "yt_dlp",
            "--no-playlist",
            "--write-info-json",
            "--newline",
            "--progress-template", "download:__KLIPPER_PROGRESS__%(progress._percent)s",
            "-f", "bv*+ba/b",
            "--merge-output-format", "mp4",
            "-o", output_template,
            url,
        ],
        timeout=1800,
        on_output_line=handle_output_line,
    )
    candidates = [
        Path(path)
        for path in glob.glob(str(workdir / "source.*"))
        if not path.endswith(".info.json")
    ]
    if not candidates:
        raise RuntimeError(output[-4000:] or "yt-dlp tidak menghasilkan file video.")
    candidates.sort(key=lambda path: (path.suffix.lower() != ".mp4", path.name))
    source = candidates[0]
    info_path = workdir / "source.info.json"
    metadata = {}
    if info_path.is_file():
        with info_path.open("r", encoding="utf-8") as file_handle:
            metadata = json.load(file_handle)
    return source, metadata


def render_clip(
    ffmpeg,
    source,
    output,
    start,
    end,
    settings,
    dimensions,
    subtitle_path=None,
    transition_points=None,
):
    video_filter = build_video_filter(
        dimensions,
        settings,
        subtitle_path,
        end - start,
        transition_points,
    )
    output_text = run_command(
        [
            ffmpeg,
            "-y",
            "-ss", f"{start:.3f}",
            "-i", str(source),
            "-t", f"{max(0.1, end - start):.3f}",
            "-map", "0:v:0",
            "-map", "0:a?",
            "-vf", video_filter,
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "20",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            str(output),
        ],
        timeout=3600,
    )
    if not output.is_file() or output.stat().st_size < 1024:
        raise RuntimeError(output_text[-4000:] or "FFmpeg tidak menghasilkan file klip yang valid.")


def main():
    global CANCEL_FILE

    parser = argparse.ArgumentParser(description="Pemotong klip lokal berbasis analisis sinyal FFmpeg.")
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--owner-id", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--settings", required=True)
    args = parser.parse_args()

    try:
        settings = json.loads(args.settings)
    except json.JSONDecodeError as error:
        raise ValueError("Pengaturan job bukan JSON yang valid.") from error
    if not isinstance(settings, dict):
        raise ValueError("Pengaturan job harus berupa objek JSON.")

    dimensions_by_ratio = {
        "9:16": (1080, 1920),
        "1:1": (1080, 1080),
        "16:9": (1920, 1080),
    }
    aspect_ratio = settings.get("aspectRatio")
    if aspect_ratio not in dimensions_by_ratio:
        raise ValueError(f"Rasio video tidak didukung: {aspect_ratio}")

    target_count = settings.get("targetCount")
    duration_range = settings.get("durationRange")
    if not isinstance(target_count, int) or isinstance(target_count, bool):
        raise ValueError("Jumlah klip tidak valid.")
    visual_style = settings.get("visualStyle", "vibrant")
    if visual_style not in {"clean", "vibrant", "none"}:
        raise ValueError(f"Gaya visual tidak didukung: {visual_style}")
    settings["visualStyle"] = visual_style
    subtitle_enabled = settings.get("subtitleEnabled", True)
    if not isinstance(subtitle_enabled, bool):
        raise ValueError("Opsi subtitle tidak valid.")
    settings["subtitleEnabled"] = subtitle_enabled
    subtitle_language = settings.get("subtitleLanguage", "auto")
    if subtitle_language not in {"auto", "id", "en"}:
        raise ValueError(f"Bahasa subtitle tidak didukung: {subtitle_language}")
    settings["subtitleLanguage"] = subtitle_language
    subtitle_position = settings.get("subtitlePosition", "bottom")
    if subtitle_position not in {"top", "center", "bottom"}:
        raise ValueError(f"Posisi subtitle tidak didukung: {subtitle_position}")
    settings["subtitlePosition"] = subtitle_position
    transition_effect = settings.get("transitionEffect", "shadow")
    if transition_effect not in {"none", "fire", "shadow"}:
        raise ValueError(f"Efek transisi tidak didukung: {transition_effect}")
    settings["transitionEffect"] = transition_effect
    transition_placement = settings.get("transitionPlacement", "clip_edges")
    if transition_placement not in {"clip_edges", "scene_cuts", "both"}:
        raise ValueError(f"Lokasi transisi tidak didukung: {transition_placement}")
    settings["transitionPlacement"] = transition_placement

    ffmpeg = find_executable("FFMPEG_PATH", "ffmpeg")
    ffprobe = ffprobe_path(ffmpeg)
    output_dir = OUTPUT_ROOT / args.job_id
    output_dir.mkdir(parents=True, exist_ok=True)
    CANCEL_FILE = output_dir / "cancel_requested"
    workdir = Path(tempfile.mkdtemp(prefix="klipper-"))
    try:
        write_status(args.job_id, args.owner_id, args.project_id, "downloading", 8, "Mengunduh video")
        last_download_bucket = -1

        def report_download_progress(percent):
            nonlocal last_download_bucket
            bucket = min(100, max(0, int(percent // 5) * 5))
            if bucket == last_download_bucket:
                return
            last_download_bucket = bucket
            progress = 8 + round(bucket * 0.17)
            write_status(
                args.job_id,
                args.owner_id,
                args.project_id,
                "downloading",
                progress,
                f"Mengunduh video ({bucket}%)",
            )

        source, metadata = download_source(args.url, workdir, report_download_progress)
        check_cancelled()
        duration, has_audio = probe_media(source, ffprobe)

        write_status(
            args.job_id,
            args.owner_id,
            args.project_id,
            "analyzing",
            28,
            "Menganalisis aktivitas audio dan pergantian adegan",
        )
        active, scene_times = analyze_media(source, ffmpeg, duration, has_audio)
        check_cancelled()

        write_status(
            args.job_id,
            args.owner_id,
            args.project_id,
            "clipping",
            45,
            "Memilih segmen berdasarkan sinyal video",
        )
        clips = choose_clip_windows(
            duration,
            active,
            scene_times,
            target_count,
            duration_range,
            has_audio,
        )
        if not clips:
            raise RuntimeError("Tidak ada segmen video yang dapat dibuat menjadi klip.")

        transcript = []
        transcript_language = None
        if subtitle_enabled and has_audio:
            write_status(
                args.job_id,
                args.owner_id,
                args.project_id,
                "analyzing",
                54,
                "Mentranskripsikan ucapan secara lokal",
            )
            transcript, transcript_language = transcribe_source(source, subtitle_language)

        dimensions = dimensions_by_ratio[aspect_ratio]
        created = []
        subtitles_dir = output_dir / "subtitles"
        title = metadata.get("title") or "Video"
        channel = metadata.get("channel") or metadata.get("uploader") or "Unknown channel"
        for index, clip in enumerate(clips, start=1):
            check_cancelled()
            start = clip["start"]
            end = clip["end"]
            time_range = f"{format_time(start)}–{format_time(end)}"
            filename = f"clip-{index}.mp4"
            output = output_dir / filename
            subtitle_filename = f"clip-{index}.srt"
            subtitle_path = subtitles_dir / subtitle_filename
            if subtitle_enabled and has_audio:
                write_clip_srt(transcript, start, end, subtitle_path)

            write_status(
                args.job_id,
                args.owner_id,
                args.project_id,
                "rendering",
                62 + int((index - 1) / max(1, len(clips)) * 32),
                f"Merender klip {index}/{len(clips)}",
            )
            render_clip(
                ffmpeg,
                source,
                output,
                start,
                end,
                settings,
                dimensions,
                subtitle_path if subtitle_enabled and has_audio else None,
                [
                    scene_time - start
                    for scene_time in scene_times
                    if start < scene_time < end
                ],
            )
            check_cancelled()
            created.append({
                "id": f"{args.job_id}-{index}",
                "title": f"{title} · Klip {index}",
                "hook": f"Waktu sumber: {time_range}",
                "aspectRatio": aspect_ratio,
                "duration": round(end - start),
                "sourceStart": round(start, 3),
                "sourceEnd": round(end, 3),
                "mp4": filename,
                "srt": f"subtitles/{subtitle_filename}" if subtitle_enabled and has_audio else None,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            })

        with (output_dir / "manifest.json").open("w", encoding="utf-8") as file_handle:
            json.dump({
                "jobId": args.job_id,
                "title": title,
                "channel": channel,
                "duration": round(duration),
                "analysis": "rule-based-audio-activity-and-scene-changes",
                "transcriptionLanguage": transcript_language,
                "subtitleEnabled": subtitle_enabled,
                "subtitleLanguage": subtitle_language,
                "subtitlePosition": subtitle_position,
                "visualStyle": visual_style,
                "transitionEffect": transition_effect,
                "transitionPlacement": transition_placement,
                "clips": created,
            }, file_handle, ensure_ascii=False)
        write_status(args.job_id, args.owner_id, args.project_id, "completed", 100, "Selesai")
    except ProcessingCancelled as error:
        write_status(args.job_id, args.owner_id, args.project_id, "cancelled", 0, "Dibatalkan", str(error))
        raise
    except Exception as error:
        write_status(args.job_id, args.owner_id, args.project_id, "failed", 100, "Gagal", str(error))
        raise
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
