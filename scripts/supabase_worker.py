import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
DEFAULT_LOCAL_ARCHIVE_ROOT = (
    Path("D:/Downloads/Klipper")
    if os.name == "nt"
    else Path.home() / "Downloads" / "Klipper"
)
LOCAL_ARCHIVE_ROOT = Path(
    os.environ.get("LOCAL_ARCHIVE_DIR", str(DEFAULT_LOCAL_ARCHIVE_ROOT))
).expanduser()
LEGACY_LOCAL_ARCHIVE_ROOT = Path.home() / "Downloads" / "Klipper"
LOCAL_ARCHIVE_PORT = 8765
running = True


class JobCancelled(Exception):
    pass


def service_headers(content_type="application/json"):
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY harus diatur pada komputer worker.")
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
    try:
        response.raise_for_status()
    except requests.HTTPError as error:
        detail = response.text.strip()
        if detail:
            raise requests.HTTPError(
                f"{error}: {detail[:1000]}",
                response=response,
            ) from error
        raise
    return response


def is_storage_size_limit_error(error):
    response = error.response
    if response is None:
        return False
    if response.status_code == 413:
        return True
    try:
        payload = response.json()
    except ValueError:
        return False
    if not isinstance(payload, dict):
        return False
    return (
        str(payload.get("statusCode")) == "413"
        or payload.get("code") == "EntityTooLarge"
    )


def save_local_archive(source_path, job_id):
    LOCAL_ARCHIVE_ROOT.mkdir(parents=True, exist_ok=True)
    destination = LOCAL_ARCHIVE_ROOT / f"klipper-{job_id}.zip"
    shutil.copy2(source_path, destination)
    return destination


class LocalArchiveHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        match = re.fullmatch(
            r"/open/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
            urlparse(self.path).path,
            flags=re.IGNORECASE,
        )
        if not match:
            self.send_error(404)
            return

        archive_path = LOCAL_ARCHIVE_ROOT / f"klipper-{match.group(1)}.zip"
        if not archive_path.is_file() and LEGACY_LOCAL_ARCHIVE_ROOT != LOCAL_ARCHIVE_ROOT:
            archive_path = LEGACY_LOCAL_ARCHIVE_ROOT / f"klipper-{match.group(1)}.zip"
        if not archive_path.is_file():
            self.send_error(404, "Arsip lokal tidak ditemukan.")
            return

        try:
            if os.name == "nt":
                subprocess.Popen(["explorer.exe", "/select,", str(archive_path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(archive_path)])
            else:
                subprocess.Popen(["xdg-open", str(archive_path.parent)])
        except OSError:
            logger.exception("Gagal membuka lokasi arsip lokal %s", archive_path)
            self.send_error(500, "Gagal membuka folder arsip.")
            return

        body = f"Folder arsip dibuka: {archive_path}".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        return


def start_local_archive_server():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", LOCAL_ARCHIVE_PORT), LocalArchiveHandler)
    except OSError:
        logger.exception("Tombol buka arsip lokal tidak tersedia.")
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logger.info("Akses folder hasil lokal tersedia di http://localhost:%s", LOCAL_ARCHIVE_PORT)
    return server


def claim_job():
    response = api_request("POST", "/rest/v1/rpc/claim_next_processing_job", json={})
    return response.json()


def update_job(job_id, values, allow_cancel=False):
    values["updated_at"] = datetime.now(timezone.utc).isoformat()
    path = f"/rest/v1/processing_jobs?id=eq.{job_id}"
    if not allow_cancel:
        path += "&cancel_requested=eq.false"
    response = api_request(
        "PATCH",
        path,
        json=values,
        headers={"Prefer": "return=representation"},
    )
    if not allow_cancel and not response.json():
        raise JobCancelled("Job dibatalkan sebelum status berikutnya disimpan.")


def record_activity(job_id, owner_id, message, level="info"):
    api_request(
        "POST",
        "/rest/v1/processing_job_events",
        json={
            "job_id": job_id,
            "owner_id": owner_id,
            "level": level,
            "message": message,
        },
        headers={"Prefer": "return=minimal"},
    )


def read_job_control(job_id):
    response = api_request(
        "GET",
        f"/rest/v1/processing_jobs?id=eq.{job_id}&select=status,cancel_requested",
    )
    rows = response.json()
    if not rows:
        raise RuntimeError(f"Job {job_id} tidak ditemukan saat worker memeriksa status.")
    return rows[0]


def ensure_job_not_cancelled(job_id):
    control = read_job_control(job_id)
    if control.get("cancel_requested") or control.get("status") in {"cancelling", "cancelled"}:
        raise JobCancelled("Permintaan stop diterima.")


def stop_process(process, cancel_file):
    cancel_file.parent.mkdir(parents=True, exist_ok=True)
    cancel_file.touch()
    try:
        process.wait(timeout=45)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def update_project(project_id, values):
    values["updated_at"] = datetime.now(timezone.utc).isoformat()
    api_request("PATCH", f"/rest/v1/video_projects?id=eq.{project_id}", json=values)


def upload_file(local_path, storage_path, content_type):
    encoded_path = quote(storage_path, safe="/")
    for attempt in range(3):
        try:
            with open(local_path, "rb") as file_handle:
                api_request(
                    "POST",
                    f"/storage/v1/object/{STORAGE_BUCKET}/{encoded_path}",
                    data=file_handle,
                    content_type=content_type,
                    headers={"x-upsert": "true"},
                    timeout=(30, 600),
                )
            return
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
            delay = 2 ** attempt
            logger.warning(
                "Koneksi upload ke Supabase terputus untuk %s; mencoba ulang dalam %s detik (%s/3).",
                storage_path,
                delay,
                attempt + 1,
            )
            time.sleep(delay)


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
    cancel_file = output_dir / "cancel_requested"
    uploaded_paths = []
    clips_inserted = False
    local_archive_path = None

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
        if output_dir.exists():
            shutil.rmtree(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        record_activity(job_id, owner_id, "Worker lokal mengambil job dan memulai proses.")
        with log_path.open("w", encoding="utf-8") as worker_log:
            process = subprocess.Popen(
                command,
                cwd=WORKSPACE_ROOT,
                stdout=worker_log,
                stderr=subprocess.STDOUT,
            )
            previous_status = None
            last_heartbeat = time.monotonic()
            last_activity = last_heartbeat
            while process.poll() is None:
                control = read_job_control(job_id)
                if control.get("cancel_requested") or control.get("status") in {"cancelling", "cancelled"}:
                    record_activity(job_id, owner_id, "Worker menerima permintaan stop dan menghentikan proses.", "warning")
                    stop_process(process, cancel_file)
                    raise JobCancelled("Job dibatalkan oleh pengguna.")

                status = read_local_status(status_path)
                if status:
                    current = (status.get("status"), status.get("progress"), status.get("step"))
                    if current != previous_status and status.get("status") not in {"completed", "failed"}:
                        logger.info(
                            "Job %s: %s (%s%%)",
                            job_id,
                            status.get("step", "Memproses video"),
                            int(status.get("progress", 0)),
                        )
                        update_job(job_id, {
                            "status": status.get("status", "rendering"),
                            "progress": int(status.get("progress", 0)),
                            "step": status.get("step", "Memproses video"),
                        })
                        record_activity(
                            job_id,
                            owner_id,
                            f"{status.get('step', 'Memproses video')} ({int(status.get('progress', 0))}%).",
                        )
                        previous_status = current
                        last_activity = time.monotonic()

                now = time.monotonic()
                if now - last_heartbeat >= 15:
                    update_job(job_id, {})
                    last_heartbeat = now
                if now - last_activity >= 30:
                    current_step = status.get("step", "Worker aktif") if status else "Worker aktif"
                    record_activity(job_id, owner_id, f"Masih berjalan: {current_step}.")
                    last_activity = now
                time.sleep(2)

        return_code = process.wait()
        local_status = read_local_status(status_path) or {}
        ensure_job_not_cancelled(job_id)
        if local_status.get("status") == "cancelled":
            raise JobCancelled("Job dibatalkan oleh pengguna.")
        if return_code != 0 or local_status.get("status") == "failed":
            raise RuntimeError(tail_log(log_path))

        manifest_path = output_dir / "manifest.json"
        with manifest_path.open("r", encoding="utf-8") as file_handle:
            manifest = json.load(file_handle)
        clips = manifest.get("clips")
        if not isinstance(clips, list) or not clips:
            raise RuntimeError("Worker tidak menghasilkan klip.")

        ensure_job_not_cancelled(job_id)
        update_job(job_id, {
            "status": "rendering",
            "progress": 96,
            "step": "Mengunggah hasil ke Supabase Storage",
        })
        record_activity(job_id, owner_id, "Render selesai. Mulai mengunggah file hasil.")

        clip_rows = []
        output_file_too_large = False
        archive_path = output_dir / f"klipper-{job_id}.zip"
        archive_storage_path = f"{owner_id}/{job_id}/archive.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(manifest_path, "manifest.json")
            for index, clip in enumerate(clips, start=1):
                ensure_job_not_cancelled(job_id)
                video_name = str(clip["mp4"])
                video_path = output_dir / video_name
                video_storage_path = f"{owner_id}/{job_id}/{video_name}"
                archive.write(video_path, video_name)

                subtitle_path = None
                subtitle_storage_path = None
                subtitle_name = clip.get("srt")
                if subtitle_name:
                    subtitle_path = output_dir / subtitle_name
                    if not subtitle_path.is_file():
                        raise RuntimeError(f"File subtitle tidak ditemukan: {subtitle_name}")
                    subtitle_storage_path = f"{owner_id}/{job_id}/{subtitle_name}"
                    archive.write(subtitle_path, subtitle_name)

                record_activity(job_id, owner_id, f"Mengunggah klip {index}/{len(clips)} ke Supabase Storage.")
                try:
                    upload_file(video_path, video_storage_path, "video/mp4")
                    uploaded_paths.append(video_storage_path)
                except requests.HTTPError as error:
                    if not is_storage_size_limit_error(error):
                        raise
                    output_file_too_large = True
                    record_activity(
                        job_id,
                        owner_id,
                        f"Klip {index}/{len(clips)} melewati batas ukuran Supabase; semua hasil akan disimpan dalam ZIP lokal.",
                        "warning",
                    )
                    logger.warning(
                        "Klip %s untuk job %s melewati batas ukuran Supabase; beralih ke arsip lokal.",
                        video_name,
                        job_id,
                    )
                    continue

                clip_row = {
                    "owner_id": owner_id,
                    "project_id": project_id,
                    "title": clip["title"],
                    "hook_caption": clip.get("hook", clip["title"]),
                    "language_mode": "none",
                    "aspect_ratio": clip["aspectRatio"],
                    "duration": clip["duration"],
                    "style_name": str(manifest.get("visualStyle", "vibrant")).title(),
                    "storage_path": video_storage_path,
                }

                if subtitle_name:
                    record_activity(job_id, owner_id, f"Mengunggah subtitle klip {index}/{len(clips)}.")
                    try:
                        upload_file(subtitle_path, subtitle_storage_path, "application/x-subrip")
                        uploaded_paths.append(subtitle_storage_path)
                        clip_row["caption_srt_id"] = subtitle_storage_path
                    except requests.HTTPError as error:
                        if not is_storage_size_limit_error(error):
                            raise
                        output_file_too_large = True
                        record_activity(
                            job_id,
                            owner_id,
                            f"Subtitle klip {index}/{len(clips)} melewati batas ukuran Supabase; tersedia di ZIP lokal.",
                            "warning",
                        )

                clip_rows.append(clip_row)

        ensure_job_not_cancelled(job_id)
        if output_file_too_large:
            local_archive_path = save_local_archive(archive_path, job_id)
            update_job(job_id, {"local_archive_path": str(local_archive_path)})
            record_activity(
                job_id,
                owner_id,
                f"File hasil melewati batas ukuran Supabase; ZIP lengkap tersimpan di PC worker: {local_archive_path}",
                "warning",
            )
            logger.warning("Hasil job %s disimpan dalam arsip lokal di %s karena batas ukuran Supabase.", job_id, local_archive_path)
        else:
            record_activity(job_id, owner_id, "Mengunggah arsip ZIP.")
            try:
                upload_file(archive_path, archive_storage_path, "application/zip")
                uploaded_paths.append(archive_storage_path)
            except requests.HTTPError as error:
                if not is_storage_size_limit_error(error):
                    raise
                local_archive_path = save_local_archive(archive_path, job_id)
                update_job(job_id, {"local_archive_path": str(local_archive_path)})
                record_activity(
                    job_id,
                    owner_id,
                    f"ZIP melebihi batas ukuran Supabase; tersimpan di PC worker: {local_archive_path}",
                    "warning",
                )
                logger.warning("Arsip job %s disimpan lokal di %s karena melewati batas Supabase.", job_id, local_archive_path)
        ensure_job_not_cancelled(job_id)
        if clip_rows:
            api_request(
                "POST",
                "/rest/v1/generated_clips",
                json=clip_rows,
                headers={"Prefer": "return=minimal"},
            )
            clips_inserted = True

        ensure_job_not_cancelled(job_id)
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
            "archive_path": archive_storage_path if local_archive_path is None else None,
            "local_archive_path": str(local_archive_path) if local_archive_path else None,
        })
        record_activity(
            job_id,
            owner_id,
            f"Selesai. {len(clips)} klip siap diunduh."
            if local_archive_path is None
            else f"Selesai. ZIP disimpan di PC worker: {local_archive_path}",
        )
        logger.info("Job %s selesai dengan %s klip", job_id, len(clips))
    except Exception as error:
        cancelled = isinstance(error, JobCancelled)
        if not cancelled:
            try:
                cancelled = bool(read_job_control(job_id).get("cancel_requested"))
            except requests.RequestException:
                logger.exception("Gagal memeriksa status pembatalan job %s", job_id)

        if cancelled:
            logger.info("Job %s dibatalkan", job_id)
            if "process" in locals() and process.poll() is None:
                stop_process(process, cancel_file)
        else:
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
        if local_archive_path:
            try:
                local_archive_path.unlink(missing_ok=True)
            except OSError:
                logger.exception("Gagal membersihkan arsip lokal job %s", job_id)
        try:
            remove_storage_files(uploaded_paths)
        except requests.RequestException:
            logger.exception("Gagal membersihkan file Storage job %s", job_id)
        try:
            final_status = "cancelled" if cancelled else "failed"
            update_project(project_id, {"status": final_status})
            update_job(job_id, {
                "status": final_status,
                "step": "Dibatalkan" if cancelled else "Gagal",
                "error": None if cancelled else str(error)[-4000:],
                "local_archive_path": None,
            }, allow_cancel=cancelled)
            record_activity(
                job_id,
                owner_id,
                "Job dibatalkan dan file sementara dibersihkan."
                if cancelled
                else f"Job gagal: {str(error)[-500:]}",
                "warning" if cancelled else "error",
            )
        except Exception:
            logger.exception("Gagal menyimpan status akhir untuk job %s", job_id)
    finally:
        shutil.rmtree(output_dir, ignore_errors=True)


def stop_worker(_signum, _frame):
    global running
    running = False


def main():
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Atur SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY pada komputer worker.")
    parsed_url = urlparse(SUPABASE_URL)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc or parsed_url.path.startswith("/dashboard/"):
        raise RuntimeError("SUPABASE_URL harus berupa Project URL Supabase, bukan URL dashboard.")

    signal.signal(signal.SIGTERM, stop_worker)
    signal.signal(signal.SIGINT, stop_worker)
    local_archive_server = start_local_archive_server()
    logger.info("Worker aktif; polling antrean Supabase")

    try:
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
    finally:
        if local_archive_server:
            local_archive_server.shutdown()
            local_archive_server.server_close()


if __name__ == "__main__":
    main()
