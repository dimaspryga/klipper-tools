import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

import requests

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("klipper-worker")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
STORAGE_BUCKET = "clips-output"
POLL_SECONDS = max(1, int(os.environ.get("JOB_POLL_SECONDS", "3")))
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ROOT = WORKSPACE_ROOT / ".klipper-output"
running = True


def service_headers(content_type="application/json"):
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY harus diatur pada Railway")
    return {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": content_type,
    }


def api_request(method, path, **kwargs):
    timeout = kwargs.pop("timeout", (10, 60))
    headers = service_headers(kwargs.pop("content_type", "application/json"))
    headers.update(kwargs.pop("headers", {}))
    response = requests.request(
        method,
        f"{SUPABASE_URL}{path}",
        headers=headers,
        timeout=timeout,
        **kwargs,
    )
    response.raise_for_status()
    return response


def claim_job():
    response = api_request("POST", "/rest/v1/rpc/claim_next_processing_job", json={})
    return response.json()


def update_job(job_id, values):
    values["updated_at"] = datetime.now(timezone.utc).isoformat()
    api_request("PATCH", f"/rest/v1/processing_jobs?id=eq.{job_id}", json=values)


def update_project(project_id, values):
    values["updated_at"] = datetime.now(timezone.utc).isoformat()
    api_request("PATCH", f"/rest/v1/video_projects?id=eq.{project_id}", json=values)


def upload_file(local_path, storage_path, content_type):
    encoded_path = quote(storage_path, safe="/")
    with open(local_path, "rb") as file_handle:
        api_request(
            "POST",
            f"/storage/v1/object/{STORAGE_BUCKET}/{encoded_path}",
            data=file_handle,
            content_type=content_type,
            headers={"x-upsert": "true"},
            timeout=(30, 600),
        )


def remove_storage_files(storage_paths):
    if not storage_paths:
        return
    api_request(
        "DELETE",
        f"/storage/v1/object/{STORAGE_BUCKET}",
        json={"prefixes": storage_paths},
    )


def read_local_status(status_path):
    try:
        with status_path.open("r", encoding="utf-8") as file_handle:
            return json.load(file_handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def tail_log(log_path, limit=4000):
    try:
        with log_path.open("r", encoding="utf-8", errors="replace") as file_handle:
            file_handle.seek(0, os.SEEK_END)
            size = file_handle.tell()
            file_handle.seek(max(0, size - limit))
            return file_handle.read()
    except OSError:
        return "Worker berhenti tanpa log."


def process_job(job):
    job_id = str(job["id"])
    owner_id = str(job["owner_id"])
    project_id = str(job["project_id"])
    source_url = job["source_url"]
    settings = job["settings"]
    output_dir = OUTPUT_ROOT / job_id
    status_path = output_dir / "status.json"
    log_path = output_dir / "worker.log"
    uploaded_paths = []
    clips_inserted = False

    command = [
        sys.executable,
        "-u",
        "scripts/video_worker.py",
        "--job-id", job_id,
        "--project-id", project_id,
        "--owner-id", owner_id,
        "--url", source_url,
        "--settings", json.dumps(settings, separators=(",", ":")),
    ]

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as worker_log:
            process = subprocess.Popen(
                command,
                cwd=WORKSPACE_ROOT,
                stdout=worker_log,
                stderr=subprocess.STDOUT,
            )
            previous_status = None
            while process.poll() is None:
                status = read_local_status(status_path)
                if status:
                    current = (status.get("status"), status.get("progress"), status.get("step"))
                    if current != previous_status and status.get("status") not in {"completed", "failed"}:
                        update_job(job_id, {
                            "status": status.get("status", "rendering"),
                            "progress": int(status.get("progress", 0)),
                            "step": status.get("step", "Memproses video"),
                        })
                        previous_status = current
                time.sleep(2)

        return_code = process.wait()
        local_status = read_local_status(status_path) or {}
        if return_code != 0 or local_status.get("status") == "failed":
            raise RuntimeError(tail_log(log_path))

        manifest_path = output_dir / "manifest.json"
        with manifest_path.open("r", encoding="utf-8") as file_handle:
            manifest = json.load(file_handle)
        clips = manifest.get("clips")
        if not isinstance(clips, list) or not clips:
            raise RuntimeError("Worker tidak menghasilkan klip.")

        update_job(job_id, {
            "status": "rendering",
            "progress": 96,
            "step": "Mengunggah hasil ke Supabase Storage",
        })

        clip_rows = []
        archive_path = output_dir / f"klipper-{job_id}.zip"
        archive_storage_path = f"{owner_id}/{job_id}/archive.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(manifest_path, "manifest.json")
            for index, clip in enumerate(clips, start=1):
                video_name = str(clip["mp4"])
                video_path = output_dir / video_name
                video_storage_path = f"{owner_id}/{job_id}/{video_name}"
                upload_file(video_path, video_storage_path, "video/mp4")
                uploaded_paths.append(video_storage_path)
                archive.write(video_path, video_name)

                srt_id_path = None
                if clip.get("srtId"):
                    srt_name = str(clip["srtId"])
                    srt_id_path = f"{owner_id}/{job_id}/{srt_name}"
                    upload_file(output_dir / srt_name, srt_id_path, "application/x-subrip")
                    uploaded_paths.append(srt_id_path)
                    archive.write(output_dir / srt_name, srt_name)

                srt_en_path = None
                if clip.get("srtEn"):
                    srt_name = str(clip["srtEn"])
                    srt_en_path = f"{owner_id}/{job_id}/{srt_name}"
                    upload_file(output_dir / srt_name, srt_en_path, "application/x-subrip")
                    uploaded_paths.append(srt_en_path)
                    archive.write(output_dir / srt_name, srt_name)

                clip_rows.append({
                    "owner_id": owner_id,
                    "project_id": project_id,
                    "title": clip["title"],
                    "hook_caption": clip.get("hook", clip["title"]),
                    "language_mode": clip["languageMode"],
                    "aspect_ratio": clip["aspectRatio"],
                    "duration": clip["duration"],
                    "viral_score": clip.get("viralScore"),
                    "style_name": clip.get("styleName"),
                    "storage_path": video_storage_path,
                    "caption_srt_id": srt_id_path,
                    "caption_srt_en": srt_en_path,
                })

        upload_file(archive_path, archive_storage_path, "application/zip")
        uploaded_paths.append(archive_storage_path)
        api_request(
            "POST",
            "/rest/v1/generated_clips",
            json=clip_rows,
            headers={"Prefer": "return=minimal"},
        )
        clips_inserted = True

        update_project(project_id, {
            "title": manifest.get("title"),
            "channel": manifest.get("channel"),
            "duration": manifest.get("duration"),
            "status": "completed",
        })
        update_job(job_id, {
            "status": "completed",
            "progress": 100,
            "step": "Selesai",
            "error": None,
            "archive_path": archive_storage_path,
        })
        logger.info("Job %s selesai dengan %s klip", job_id, len(clips))
    except Exception as error:
        logger.exception("Job %s gagal", job_id)
        if "process" in locals() and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if clips_inserted:
            try:
                api_request(
                    "DELETE",
                    f"/rest/v1/generated_clips?project_id=eq.{project_id}",
                )
            except requests.RequestException:
                logger.exception("Gagal membersihkan data klip job %s", job_id)
        try:
            remove_storage_files(uploaded_paths)
        except requests.RequestException:
            logger.exception("Gagal membersihkan file Storage job %s", job_id)
        try:
            update_project(project_id, {"status": "failed"})
            update_job(job_id, {
                "status": "failed",
                "progress": 100,
                "step": "Gagal",
                "error": str(error)[-4000:],
            })
        except requests.RequestException:
            logger.exception("Gagal menyimpan status gagal untuk job %s", job_id)
    finally:
        shutil.rmtree(output_dir, ignore_errors=True)


def stop_worker(_signum, _frame):
    global running
    running = False


def main():
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Atur SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY pada environment Railway.")
    parsed_url = urlparse(SUPABASE_URL)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc or parsed_url.path.startswith("/dashboard/"):
        raise RuntimeError("SUPABASE_URL harus berupa Project URL Supabase, bukan URL dashboard.")

    signal.signal(signal.SIGTERM, stop_worker)
    signal.signal(signal.SIGINT, stop_worker)
    logger.info("Railway worker aktif; polling antrean Supabase")

    while running:
        try:
            job = claim_job()
            if job:
                process_job(job)
            else:
                time.sleep(POLL_SECONDS)
        except requests.RequestException:
            logger.exception("Gagal mengakses Supabase; mencoba kembali dalam %s detik", POLL_SECONDS)
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
