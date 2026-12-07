# Klipper

Klipper makes video clips with a Python worker that runs on your own Windows PC or server. The clip-selection logic is rule-based and runs locally; it does not use Whisper, AI APIs, online translation, or an external clip-processing service.

The worker analyzes audio silence/activity and video scene changes with FFmpeg, ranks fixed-duration windows, and renders the selected windows. This is a technical heuristic only: it does not understand speech or context and cannot promise a clip will be interesting or viral. Automatic transcription, subtitles, and translation are not provided.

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
3. Install the small worker dependencies:

   ```powershell
   py -3.12 -m pip install -r requirements-worker.txt
   ```

4. In PowerShell, set the Supabase Project URL and a newly rotated server-only secret key, then start the worker:

   ```powershell
   $env:SUPABASE_URL = "https://your-project-ref.supabase.co"
   $env:SUPABASE_SERVICE_ROLE_KEY = "your-new-server-only-secret-key"
   py -3.12 scripts/supabase_worker.py
   ```

5. Keep that terminal open. The log should show `Worker aktif; polling antrean Supabase`. The Vercel website puts jobs in Supabase; the local worker claims them, downloads the source with `yt-dlp`, analyzes it with FFmpeg, renders MP4 clips, and uploads them to the private `clips-output` bucket. Download progress is reported in 5% steps to the terminal and web activity panel; processing a queue remains sequential. The worker also listens on loopback port `8765` for the local File Explorer button; this port is not exposed publicly. Queued jobs can be cancelled immediately; active jobs receive a stop request that the online worker handles cooperatively.
6. If Supabase rejects the ZIP because it exceeds the Storage object-size limit, the worker still completes the job and saves `klipper-<job-id>.zip` under `Downloads\Klipper` on the worker PC. The dashboard shows the path and a **Buka di File Explorer** button. That button requires the worker to remain running and the dashboard browser to be on the same PC; a copy-path button is also available.

The service-role key stays only on the worker computer. Never commit or share it, and never add a `NEXT_PUBLIC_` prefix. Jobs remain queued while the worker is off. No public port is needed; the worker connects to Supabase over outbound HTTPS.

## Local web development

Copy `.env.example` to `.env.local` and fill in the Project URL and Publishable key, then run:

```powershell
npm install
npm run dev
```

Open `http://localhost:3000` to use the local web app. The worker can run in a separate PowerShell terminal using the same command above.
