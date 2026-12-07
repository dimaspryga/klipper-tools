# Klipper

Production setup: Next.js web app on Vercel, Supabase for authentication/database/private file storage, and the Python video worker on Railway. Supabase stores and queues jobs but does not execute this Python/FFmpeg worker.

## 1. Configure Supabase

1. Run the single `supabase-schema.sql` file in the Supabase SQL Editor. It creates the tables and bucket, adds the archive path, and defines the service-role-only atomic queue claim function. It is safe to run again.
2. In **Project Settings > API**, copy the Project URL and Publishable key. Create the first user in **Authentication > Users**.

## 2. Deploy the web app

Set these variables in Vercel for the required environments, then redeploy:

```env
NEXT_PUBLIC_SUPABASE_URL=https://your-project-ref.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-publishable-key
```

Use the Project URL, not the Supabase dashboard URL. Never add the secret/service-role key to a `NEXT_PUBLIC_` variable or the Vercel web app.

## 3. Deploy the Railway worker

1. Create a Railway service from this repository.
2. In the service build settings, select **Dockerfile** and set the Dockerfile path to `Dockerfile.worker`.
3. Set these Railway variables:

   ```env
   SUPABASE_URL=https://your-project-ref.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=your-rotated-server-only-secret-key
   WHISPER_MODEL=base
   JOB_POLL_SECONDS=3
   ```

4. Deploy and check the Railway logs for `Railway worker aktif; polling antrean Supabase`.

The worker claims jobs from `processing_jobs`, runs Python/FFmpeg, uploads MP4/SRT/ZIP files to the private `clips-output` bucket, and writes clip metadata back to `generated_clips`. Keep only one worker replica unless you have checked the Railway resource limits for concurrent Whisper jobs.

## Local development

Install Node.js, Python 3.12, and FFmpeg. Make sure `ffmpeg -version` works, then run:

```powershell
npm install
py -3.12 -m pip install -r requirements-worker.txt
Copy-Item .env.example .env.local
npm run dev
```

For local web development, put the Supabase Project URL and Publishable key in `.env.local`, then open `http://localhost:3000`. To process local jobs, start the worker in a second PowerShell terminal:

```powershell
$env:SUPABASE_URL = "https://your-project-ref.supabase.co"
$env:SUPABASE_SERVICE_ROLE_KEY = "your-new-server-only-secret-key"
py -3.12 scripts/railway_worker.py
```

Set the worker secret in Railway's service variables for production; do not commit it or put it in a `NEXT_PUBLIC_` variable.
