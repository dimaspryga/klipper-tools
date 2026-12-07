import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { writeFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";
import { youtubeUrlSchema, clipSettingsSchema } from "@/lib/schemas/clipper.schema";
import { getAuthenticatedUser } from "@/lib/supabase/server";

export async function POST(request: NextRequest) {
  const user = await getAuthenticatedUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Permintaan JSON tidak valid" }, { status: 400 });
  }
  if (!body || typeof body !== "object") {
    return NextResponse.json({ error: "Permintaan tidak valid" }, { status: 400 });
  }
  const payload = body as { url?: unknown; settings?: unknown };
  const urlResult = youtubeUrlSchema.safeParse(payload.url);
  const settingsResult = clipSettingsSchema.safeParse(payload.settings);
  if (!urlResult.success || !settingsResult.success) {
    return NextResponse.json({ error: "URL atau konfigurasi klip tidak valid" }, { status: 400 });
  }

  const jobId = randomUUID();
  const projectId = randomUUID();
  const now = new Date().toISOString();
  const outputDir = path.join(process.cwd(), ".klipper-output", jobId);
  try {
    await mkdir(outputDir, { recursive: true });
    await writeFile(path.join(outputDir, "status.json"), JSON.stringify({
      id: jobId,
      status: "queued",
      progress: 0,
      step: "Menunggu worker",
      owner_id: user.id,
      updated_at: now,
    }));
  } catch {
    return NextResponse.json({ error: "Gagal menyiapkan direktori pemrosesan" }, { status: 500 });
  }

  const worker = spawn(
    "py",
    [
      "-3.12",
      "scripts/video_worker.py",
      "--job-id", jobId,
      "--project-id", projectId,
      "--owner-id", user.id,
      "--url", urlResult.data,
      "--settings", JSON.stringify(settingsResult.data),
    ],
    { cwd: process.cwd(), detached: true, stdio: "ignore", windowsHide: true },
  );
  worker.unref();

  return NextResponse.json({ jobId, status: "queued" }, { status: 202 });
}
