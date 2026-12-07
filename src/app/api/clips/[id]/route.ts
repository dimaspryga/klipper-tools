import { readdir, readFile, rm } from "node:fs/promises";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";
import { getAuthenticatedUser } from "@/lib/supabase/server";
export async function DELETE(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const user = await getAuthenticatedUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  const { id } = await context.params;
  const root = path.join(process.cwd(), ".klipper-output");
  let removed = false;
  for (const jobId of await readdir(root).catch(() => [])) {
    try {
      const status = JSON.parse(await readFile(path.join(root, jobId, "status.json"), "utf8"));
      if (status.owner_id && status.owner_id !== user.id) continue;
      const manifest = JSON.parse(await readFile(path.join(root, jobId, "manifest.json"), "utf8"));
      if (manifest.clips.some((clip: { id: string }) => clip.id === id)) {
        await rm(path.join(root, jobId), { recursive: true, force: true });
        removed = true;
        break;
      }
    } catch {}
  }
  if (!removed) return NextResponse.json({ error: "Klip tidak ditemukan" }, { status: 404 });
  return NextResponse.json({ deleted: true });
}
