import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import { NextResponse } from "next/server";
import { getAuthenticatedUser } from "@/lib/supabase/server";
export async function GET() {
  const user = await getAuthenticatedUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  const root = path.join(process.cwd(), ".klipper-output");
  let jobs: string[] = [];
  try {
    jobs = await readdir(root);
  } catch {
    return NextResponse.json([]);
  }

  const clips = [];
  for (const jobId of jobs) {
    try {
      const status = JSON.parse(await readFile(path.join(root, jobId, "status.json"), "utf8"));
      if (status.owner_id && status.owner_id !== user.id) continue;
      const manifest = JSON.parse(await readFile(path.join(root, jobId, "manifest.json"), "utf8"));
      clips.push(...manifest.clips);
    } catch {}
  }
  return NextResponse.json(clips);
}
