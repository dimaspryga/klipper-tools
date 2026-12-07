# Klipper

The web app runs on Vercel, authentication/job queue/file storage use Supabase, and the Python/FFmpeg worker runs on your own Windows PC or server. The worker polls Supabase over outbound HTTPS; no public port is required. Your computer/server must remain on and connected for jobs to be processed.

## 1. Configure Supabase

1. Run the single `supabase-schema.sql` file in the Supabase SQL Editor. It creates the tables and bucket, adds the archive path, and defines the service-role-only atomic queue claim function. It is safe to run again.
2. In **Project Settings > API**, copy the Project URL and Publishable key. Create the first user in **Authentication > Users**.

## 2. Configure the deployed web app

Set these variables in Vercel, then redeploy:

```env
NEXT_PUBLIC_SUPABASE_URL=https://your-project-ref.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-publishable-key
```

Use the Project URL, not the Supabase dashboard URL. Do not put a secret/service-role key in Vercel or a `NEXT_PUBLIC_` variable.

## 3. Run the worker on your own Windows computer/server

1. Clone or pull this repository onto the computer that will process clips.
2. Install Python 3.12 and FFmpeg. Make sure `ffmpeg -version` works in PowerShell, or set `FFMPEG_PATH` to the full path of `ffmpeg.exe`.
3. Install the worker dependencies:

   ```powershell
   py -3.12 -m pip install -r requirements-worker.txt
   ```

4. In PowerShell, set the Supabase Project URL and a **newly rotated** server-only secret key, then start the worker:

   ```powershell
   $env:SUPABASE_URL = "https://your-project-ref.supabase.co"
   $env:SUPABASE_SERVICE_ROLE_KEY = "your-new-server-only-secret-key"
   $env:WHISPER_MODEL = "base"
   py -3.12 scripts/supabase_worker.py
   ```

5. Keep that terminal open. The log should show `Worker aktif; polling antrean Supabase`. The Vercel website puts jobs in Supabase; this worker claims them, runs Python/FFmpeg, uploads MP4/SRT/ZIP to the private `clips-output` bucket, and stores clip metadata in `generated_clips`.

The service-role key stays only on your worker computer/server. Never commit it, share it, or add a `NEXT_PUBLIC_` prefix. Jobs will remain queued while the worker computer is off.

## Local web development

Copy `.env.example` to `.env.local`, fill in the Project URL and Publishable key, then run:

```powershell
npm install
npm run dev
```

Open `http://localhost:3000` to use the local web app. The worker can run in a separate PowerShell terminal using the same command above.
