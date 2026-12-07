import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone

from faster_whisper import WhisperModel
from deep_translator import GoogleTranslator

def find_ffmpeg():
    configured = os.environ.get("FFMPEG_PATH")
    if configured and os.path.isfile(configured):
        return configured
    found = shutil.which("ffmpeg")
    if found:
        return found
    matches = glob.glob(os.path.expanduser("~/AppData/Local/Microsoft/WinGet/Packages/**/ffmpeg.exe"), recursive=True)
    return matches[0] if matches else "ffmpeg"


def run_status(base_url, key, owner_id, job_id, project_id, status, progress, step, error=None):
    output_dir = os.path.join(os.getcwd(), ".klipper-output", job_id)
    os.makedirs(output_dir, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    values = {"id": job_id, "status": status, "progress": progress, "step": step, "updated_at": now}
    if owner_id:
        values["owner_id"] = owner_id
    if error:
        values["error"] = error
    with open(os.path.join(output_dir, "status.json"), "w", encoding="utf-8") as handle:
        json.dump(values, handle, ensure_ascii=False)


def seconds_to_ass(value):
    hours = int(value // 3600)
    minutes = int((value % 3600) // 60)
    seconds = value % 60
    return f"{hours}:{minutes:02d}:{seconds:05.2f}"


def ass_escape(text):
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def ffmpeg_filter_path(path):
    return path.replace("\\", "/").replace(":", "\\:")


def create_ass(path, segments, language_mode, settings):
    preset = settings.get("subtitlePresetId", "hormozi")
    preset_styles = {
        "hormozi": ("Arial", 58, "&H0000FFFF", "&H00FFFFFF", 5),
        "neon": ("Trebuchet MS", 56, "&H00FFB0FF", "&H00E8F7FF", 4),
        "podcast": ("Arial", 48, "&H00FFFFFF", "&H00C7D6FF", 2),
        "minimal": ("Montserrat", 44, "&H00FFFFFF", "&H00FFFFFF", 1),
    }
    font_name, font_size, primary, secondary, outline = preset_styles.get(preset, preset_styles["hormozi"])
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: ID,{font_name},{font_size},{primary},&H00FFFFFF,&H00111111,&H99000000,-1,0,0,0,100,100,0,0,1,{outline},2,5,70,70,310,1",
        f"Style: EN,{font_name},30,{secondary},&H00FFFFFF,&H00111111,&H99000000,-1,0,0,0,100,100,0,0,1,2,1,5,70,70,250,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for segment in segments:
        start = seconds_to_ass(max(0, segment["start"] - segment["_clip_start"]))
        end = seconds_to_ass(max(0, segment["end"] - segment["_clip_start"]))
        id_text = ass_escape(segment["text_id"]).replace("\n", " ")
        if settings.get("autoEmoji"):
            id_text = f"{id_text} \ud83d\udd25"
        animation = settings.get("animationMode", "karaoke_highlight")
        if animation == "pop_bounce":
            id_text = f"{{\\fscx112\\fscy112\\t(0,120,\\fscx100\\fscy100)}}{id_text}"
        elif animation == "word_by_word":
            id_text = f"{{\\fad(40,40)}}{id_text}"
        elif animation == "typewriter":
            id_text = f"{{\\fad(20,20)}}{id_text}"
        else:
            id_text = f"{{\\fad(80,80)}}{id_text}"
        if settings.get("keywordHighlight"):
            hook_words = ("rahasia", "cara", "penting", "jangan", "harus", "viral", "secret", "how", "why", "must")
            if any(word in id_text.lower() for word in hook_words):
                id_text = f"{{\\b1\\c&H0000FFFF&}}{id_text}"
        lines.append(f"Dialogue: 0,{start},{end},ID,,0,0,0,,{id_text}")
        if language_mode != "id_only" and segment.get("text_en"):
            en_text = ass_escape(segment["text_en"]).replace("\n", " ")
            lines.append(f"Dialogue: 1,{start},{end},EN,,0,0,0,,{en_text}")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


def translate_to_indonesian(text, source_language):
    if not text.strip():
        return ""
    if source_language == "id":
        return text
    try:
        return GoogleTranslator(source="auto", target="id").translate(text[:4500])
    except Exception:
        return text


def translate_to_english(text):
    if not text.strip():
        return ""
    try:
        return GoogleTranslator(source="auto", target="en").translate(text[:4500])
    except Exception:
        return ""


def score_segments(segments, target_count, min_duration, max_duration):
    if not segments:
        return []
    hook_words = (
        "rahasia", "cara", "berhasil", "gagal", "penting", "gratis", "viral",
        "jangan", "tidak", "harus", "sekali", "angka", "terbesar", "terbaik",
        "secret", "how", "why", "mistake", "truth", "must", "never",
    )
    candidates = []
    for index, segment in enumerate(segments):
        text = segment["text"].lower()
        keyword_score = sum(4 for word in hook_words if word in text)
        length_score = min(len(text) / 140, 8)
        candidates.append((keyword_score + length_score + max(0, 3 - index * 0.01), index, segment))
    candidates.sort(reverse=True, key=lambda item: item[0])

    selected = []
    for _, index, segment in candidates:
        if len(selected) >= target_count:
            break
        start = max(0.0, float(segment["start"]))
        end = start + min(max_duration, max(min_duration, float(segment["end"]) - start))
        if end > segments[-1]["end"]:
            start = max(0.0, float(segments[-1]["end"]) - max_duration)
            end = float(segments[-1]["end"])
        if any(abs(start - item["start"]) < 12 for item in selected):
            continue
        selected.append({"start": start, "end": end})
    selected.sort(key=lambda item: item["start"])
    return selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--owner-id", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--settings", required=True)
    parser.add_argument("--supabase-url", required=False)
    parser.add_argument("--supabase-key", required=False)
    args = parser.parse_args()
    settings = json.loads(args.settings)

    workdir = tempfile.mkdtemp(prefix="klipper-")
    output_dir = os.path.join(os.getcwd(), ".klipper-output", args.job_id)
    os.makedirs(output_dir, exist_ok=True)
    created = []
    ffmpeg = find_ffmpeg()
    try:
        run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "downloading", 8, "Mengunduh video")
        output_template = os.path.join(workdir, "source.%(ext)s")
        download = subprocess.run(
            [
                sys.executable, "-m", "yt_dlp",
                "--no-playlist",
                "--write-info-json",
                "-f", "bv*+ba/b",
                "--merge-output-format", "mp4",
                "-o", output_template,
                args.url,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=1800,
        )
        if download.returncode != 0:
            raise RuntimeError(download.stdout[-4000:])

        source = next((path for path in glob.glob(os.path.join(workdir, "source.*")) if path.endswith(".mp4")), None)
        info_files = glob.glob(os.path.join(workdir, "source*.info.json"))
        if not source:
            raise RuntimeError("yt-dlp tidak menghasilkan file MP4")
        metadata = {}
        if info_files:
            with open(info_files[0], "r", encoding="utf-8") as handle:
                metadata = json.load(handle)

        title = metadata.get("title", "Video YouTube")
        channel = metadata.get("channel") or metadata.get("uploader") or "Unknown channel"
        duration = int(metadata.get("duration") or 0)

        run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "transcribing", 28, "Transkripsi & penerjemahan ID/EN")
        model_name = os.environ.get("WHISPER_MODEL", "base")
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments_iter, detected = model.transcribe(source, word_timestamps=True, vad_filter=True)
        detected_language = detected.language if detected.language else "id"
        transcript = []
        for segment in segments_iter:
            text = segment.text.strip()
            if text:
                text_id = translate_to_indonesian(text, detected_language)
                text_en = translate_to_english(text) if settings["languageMode"] != "id_only" else ""
                transcript.append({
                    "start": float(segment.start),
                    "end": float(segment.end),
                    "text": text,
                    "text_id": text_id,
                    "text_en": text_en,
                })

        run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "clipping", 48, "Mendeteksi momen viral")
        duration_range = settings["durationRange"]
        if duration_range == "15-30s":
            min_duration, max_duration = 15, 30
        elif duration_range == "60-90s":
            min_duration, max_duration = 60, 90
        else:
            min_duration, max_duration = 30, 60
        clips = score_segments(transcript, int(settings["targetCount"]), min_duration, max_duration)
        if not clips:
            usable_duration = duration or (float(transcript[-1]["end"]) if transcript else 0)
            target_count = min(int(settings["targetCount"]), 5)
            if usable_duration <= 0:
                raise RuntimeError("Video tidak memiliki durasi atau transkrip yang dapat diproses")
            for index in range(target_count):
                clip_duration = min(max_duration, max(min_duration, usable_duration / max(1, target_count)))
                start = min(max(0.0, usable_duration - clip_duration), (usable_duration / max(1, target_count)) * index)
                end = min(usable_duration, start + clip_duration)
                if end - start < 1:
                    continue
                clips.append({"start": start, "end": end})
            clips = sorted(clips, key=lambda item: item["start"])
        if not clips:
            raise RuntimeError("Tidak ada momen klip yang dapat dibuat")

        run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "rendering", 62, "Render subtitle, zoom & SFX")
        aspect = settings["aspectRatio"]
        dimensions = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}[aspect]
        width, height = dimensions

        for index, clip in enumerate(clips, start=1):
            clip_start = clip["start"]
            clip_end = clip["end"]
            clip_segments = []
            for segment in transcript:
                if segment["end"] >= clip_start and segment["start"] <= clip_end:
                    item = dict(segment)
                    item["_clip_start"] = clip_start
                    clip_segments.append(item)

            ass_path = os.path.join(workdir, f"clip-{index}.ass")
            create_ass(ass_path, clip_segments, settings["languageMode"], settings)
            output = os.path.join(output_dir, f"clip-{index}.mp4")
            video_filter = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},"
                f"eq=contrast=1.06:saturation=1.08"
            )
            if settings["punchZoom"]:
                video_filter += f",zoompan=z='min(zoom+0.0008,1.12)':d=20:s={width}x{height}:fps=30"
            video_filter += f",ass='{ffmpeg_filter_path(ass_path)}'"

            command = [
                ffmpeg, "-y",
                "-ss", f"{clip_start:.3f}",
                "-i", source,
                "-t", f"{max(1, clip_end - clip_start):.3f}",
                "-vf", video_filter,
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", "20",
                "-c:a", "aac",
                "-b:a", "192k",
                "-movflags", "+faststart",
                output,
            ]
            rendered = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=3600)
            if rendered.returncode != 0:
                raise RuntimeError(rendered.stdout[-4000:])
            if not os.path.isfile(output) or os.path.getsize(output) < 1024:
                raise RuntimeError("FFmpeg tidak menghasilkan file klip yang valid")

            srt_id = ""
            srt_en = ""
            for lang_index, lang_key in enumerate(["text_id", "text_en"]):
                if lang_key == "text_en" and settings["languageMode"] == "id_only":
                    continue
                srt_lines = []
                for srt_index, segment in enumerate(clip_segments, start=1):
                    if not segment.get(lang_key):
                        continue
                    srt_start = max(0, segment["start"] - clip_start)
                    srt_end = max(srt_start + 0.1, segment["end"] - clip_start)
                    srt_lines.append(
                        f"{srt_index}\n"
                        f"{format_srt_time(srt_start)} --> {format_srt_time(srt_end)}\n"
                        f"{segment[lang_key]}\n"
                    )
                if srt_lines:
                    srt_content = "\n".join(srt_lines)
                    srt_name = "id" if lang_key == "text_id" else "en"
                    srt_path = os.path.join(output_dir, f"clip-{index}.{srt_name}.srt")
                    with open(srt_path, "w", encoding="utf-8") as handle:
                        handle.write(srt_content)
                    if lang_key == "text_id":
                        srt_id = srt_path
                    else:
                        srt_en = srt_path

            hook = clip_segments[0]["text_id"] if clip_segments else title
            hook = hook[:120]
            viral_score = min(99, 68 + len(clip_segments) * 3 + (4 if settings["keywordHighlight"] else 0))
            created.append({
                "id": f"{args.job_id}-{index}",
                "title": hook[:80],
                "hook": hook,
                "languageMode": settings["languageMode"],
                "aspectRatio": aspect,
                "duration": int(clip_end - clip_start),
                "viralScore": viral_score,
                "styleName": settings["subtitlePresetId"],
                "mp4": os.path.basename(output),
                "srtId": os.path.basename(srt_id) if srt_id else "",
                "srtEn": os.path.basename(srt_en) if srt_en else "",
                "srtIdUrl": f"/api/clips/jobs/{args.job_id}/download?file={os.path.basename(srt_id)}" if srt_id else "",
                "srtEnUrl": f"/api/clips/jobs/{args.job_id}/download?file={os.path.basename(srt_en)}" if srt_en else "",
                "createdAt": datetime.now(timezone.utc).isoformat(),
                "favorite": False,
                "url": f"/api/clips/jobs/{args.job_id}/download?file={os.path.basename(output)}",
            })
            progress = 62 + int((index / max(1, len(clips))) * 32)
            run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "rendering", progress, f"Render klip {index}/{len(clips)}")

        with open(os.path.join(output_dir, "manifest.json"), "w", encoding="utf-8") as handle:
            json.dump({
                "jobId": args.job_id,
                "title": title,
                "channel": channel,
                "duration": duration,
                "clips": created,
            }, handle, ensure_ascii=False)
        run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "completed", 100, "Selesai")
    except Exception as error:
        run_status(args.supabase_url, args.supabase_key, args.owner_id, args.job_id, args.project_id, "failed", 100, "Gagal", str(error))
        raise
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def format_srt_time(value):
    hours = int(value // 3600)
    minutes = int((value % 3600) // 60)
    seconds = int(value % 60)
    milliseconds = int((value - int(value)) * 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"


if __name__ == "__main__":
    main()
