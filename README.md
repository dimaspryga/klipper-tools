# Klipper

Klipper makes video clips with a Python worker that runs on your own Windows PC or server. Clip selection and speech transcription run locally; no AI API, online translation, or external clip-processing service is used.

The worker analyzes audio silence/activity and video scene changes with FFmpeg, ranks fixed-duration windows, transcribes speech offline with faster-whisper, and renders subtitles and local transition effects into the selected clips. Choose automatic language detection, Indonesian, or English in the dashboard; the language setting controls transcription and does not translate speech. Choose a fire-colored glow or dark-shadow flash and apply it at clip edges, detected scene cuts, or both. Each editable `.srt` subtitle is included under `subtitles/` in the output ZIP and is also available from the clip library. Transcription can contain errors; review and edit the SRT files before publishing. Clip selection is a technical heuristic only and cannot promise a clip will be interesting or viral.

The current source input is a YouTube URL. The worker uses the open-source `yt-dlp` downloader on your machine to fetch that source; the web preview is served by YouTube. Use videos you have the right to process. Supabase stores the queue and outputs, and Vercel hosts the web app. Neither service performs the clip analysis.

## 1. Configure Supabase

1. Run the single `supabase-schema.sql` file in the Supabase SQL Editor. It creates the tables and bucket, adds the archive path, cancellation flag, activity log table, and service-role-only atomic queue claim function. It is safe to run again; rerun it after pulling updates so the activity and stop features are installed.
2. In **Project Settings > API**, copy the Project URL and Publishable key. Create the first user in **Authentication > Users**.

## 2. Configure the deployed web app

Set these variables in Vercel, then redeploy:

```env
NEXT_PUBLIC_SUPABASE_URL=https://your-project-ref.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-publishable-key
```

Use the Project URL, not the Supabase dashboard URL. Do not put a secret/service-role key in Vercel or a `NEXT_PUBLIC_` variable.

## 3. Run the local worker

1. Clone or pull this repository onto the computer that will process clips.
2. Install Python 3.12 and FFmpeg. Make sure `ffmpeg -version` and `ffprobe -version` work in PowerShell, or set `FFMPEG_PATH` to the full path of `ffmpeg.exe` (with `ffprobe.exe` beside it).
3. Install the worker dependencies:

   ```powershell
   py -3.12 -m pip install -r requirements-worker.txt
   ```

4. In PowerShell, set the Supabase Project URL and a newly rotated server-only secret key, then start the worker:

   ```powershell
   $env:SUPABASE_URL = "https://your-project-ref.supabase.co"
   $env:SUPABASE_SERVICE_ROLE_KEY = "your-new-server-only-secret-key"
   py -3.12 scripts/supabase_worker.py
   ```

5. On the first job, faster-whisper downloads the configured model (`base` by default) to the worker PC; this requires an internet connection and can take time. Later jobs reuse the local model cache. Set `WHISPER_MODEL` to another faster-whisper model name or a local model directory if needed. The worker runs transcription on CPU using int8, so processing is private to the worker but can take longer on slower PCs.
6. Keep that terminal open. The log should show `Worker aktif; polling antrean Supabase`. The Vercel website puts jobs in Supabase; the local worker claims them, downloads the source with `yt-dlp`, analyzes and transcribes it locally, renders MP4 clips with captions/effects, and uploads the results to the private `clips-output` bucket. Download progress is reported in 5% steps to the terminal and web activity panel; processing a queue remains sequential. The worker also listens on loopback port `8765` for the local File Explorer button; this port is not exposed publicly. Queued jobs can be cancelled immediately; active jobs receive a stop request that the online worker handles cooperatively.
7. If an MP4 or ZIP exceeds Supabase's Storage object-size limit, the worker still completes the job and saves a ZIP containing all rendered clips and subtitles to `D:\Downloads\Klipper` on Windows (`~/Downloads/Klipper` on other systems). An oversized MP4 is not added to the online clip library; use the local ZIP for that clip. Other clips that uploaded successfully remain available online. Set `LOCAL_ARCHIVE_DIR` before starting the worker to choose a different folder. The dashboard shows the path and a **Buka di File Explorer** button. That button requires the worker to remain running and the dashboard browser to be on the same PC; a copy-path button is also available. Existing archives in the previous `Downloads\Klipper` location are not moved automatically, but the Explorer button can still open them.

The service-role key stays only on the worker computer. Never commit or share it, and never add a `NEXT_PUBLIC_` prefix. Jobs remain queued while the worker is off. No public port is needed; the worker connects to Supabase over outbound HTTPS.

## Local web development

Copy `.env.example` to `.env.local` and fill in the Project URL and Publishable key, then run:

```powershell
npm install
npm run dev
```

Open `http://localhost:3000` to use the local web app. The worker can run in a separate PowerShell terminal using the same command above.
