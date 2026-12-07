import { readFile } from "node:fs/promises";
import path from "node:path";
import { PassThrough } from "node:stream";
import { ZipArchive } from "archiver";
import { NextRequest, NextResponse } from "next/server";
import { getAuthenticatedUser } from "@/lib/supabase/server";
export async function GET(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const user = await getAuthenticatedUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  const { id } = await context.params;
  if (!/^[a-zA-Z0-9-]+$/.test(id)) return NextResponse.json({ error: "Job tidak valid" }, { status: 400 });
  const directory = path.join(process.cwd(), ".klipper-output", id);
  try {
    const status = JSON.parse(await readFile(path.join(directory, "status.json"), "utf8"));
    if (status.owner_id && status.owner_id !== user.id) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  } catch {
    return NextResponse.json({ error: "Job tidak ditemukan" }, { status: 404 });
  }
  const file = request.nextUrl.searchParams.get("file");

  if (file) {
    if (!/^[a-zA-Z0-9._-]+$/.test(file) || file === "." || file === ".." || path.basename(file) !== file) {
      return NextResponse.json({ error: "Nama file tidak valid" }, { status: 400 });
    }
    try {
      const content = await readFile(path.join(directory, file));
      const isSubtitle = file.endsWith(".srt");
      return new NextResponse(content, {
        headers: {
          "Content-Type": isSubtitle ? "application/x-subrip" : "video/mp4",
          "Content-Disposition": `attachment; filename="${file}"`,
        },
      });
    } catch {
      return NextResponse.json({ error: "File tidak ditemukan" }, { status: 404 });
    }
  }

  const archive = new ZipArchive({ zlib: { level: 9 } });
  const stream = new PassThrough();
  archive.pipe(stream);
  archive.directory(directory, false);
  void archive.finalize();

  return new NextResponse(stream as unknown as BodyInit, {
    headers: {
      "Content-Type": "application/zip",
      "Content-Disposition": `attachment; filename="klipper-${id}.zip"`,
    },
  });
}
