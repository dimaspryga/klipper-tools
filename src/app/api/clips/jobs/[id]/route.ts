import { readFile } from "node:fs/promises";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";
import { getAuthenticatedUser } from "@/lib/supabase/server";
export async function GET(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const user = await getAuthenticatedUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  const { id } = await context.params;
  if (!/^[a-zA-Z0-9-]+$/.test(id)) return NextResponse.json({ error: "Job tidak valid" }, { status: 400 });
  try {
    const status = JSON.parse(await readFile(path.join(process.cwd(), ".klipper-output", id, "status.json"), "utf8"));
    if (status.owner_id && status.owner_id !== user.id) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
    return NextResponse.json(status);
  } catch {
    return NextResponse.json({ error: "Job tidak ditemukan" }, { status: 404 });
  }
}
