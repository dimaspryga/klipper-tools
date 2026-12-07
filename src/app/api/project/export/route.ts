import { NextResponse } from "next/server";
import { ZipArchive } from "archiver";
import { PassThrough } from "node:stream";
import { getAuthenticatedUser } from "@/lib/supabase/server";

export async function GET() {
  const user = await getAuthenticatedUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  const archive = new ZipArchive({ zlib: { level: 9 } });
  const stream = new PassThrough();
  archive.pipe(stream);
  archive.glob("**/*", {
    cwd: process.cwd(),
    ignore: ["node_modules/**", ".next/**", ".git/**", ".env", ".env.local", "npm-debug.log*", "klipper-source.zip"],
  });
  void archive.finalize();

  return new NextResponse(stream as unknown as BodyInit, {
    headers: {
      "Content-Type": "application/zip",
      "Content-Disposition": 'attachment; filename="klipper-source.zip"',
    },
  });
}
