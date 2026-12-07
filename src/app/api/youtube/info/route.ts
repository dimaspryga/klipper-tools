import { NextRequest, NextResponse } from "next/server";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { extractYouTubeId, youtubeUrlSchema } from "@/lib/schemas/clipper.schema";

const execFileAsync = promisify(execFile);

export async function GET(request: NextRequest) {
  const url = request.nextUrl.searchParams.get("url") ?? "";
  const parsed = youtubeUrlSchema.safeParse(url);
  if (!parsed.success) return NextResponse.json({ error: "URL YouTube tidak valid" }, { status: 400 });

  const id = extractYouTubeId(url);
  if (!id) return NextResponse.json({ error: "YouTube video ID tidak ditemukan" }, { status: 400 });

  try {
    const { stdout } = await execFileAsync("py", ["-3.12", "-m", "yt_dlp", "--dump-json", "--no-playlist", url], { timeout: 30_000, maxBuffer: 10 * 1024 * 1024 });
    const metadata = JSON.parse(stdout);
    return NextResponse.json({
      id,
      title: metadata.title ?? "Video YouTube",
      channel: metadata.channel ?? metadata.uploader ?? "Unknown channel",
      duration: Number(metadata.duration ?? 0),
      thumbnail: metadata.thumbnail ?? `https://i.ytimg.com/vi/${id}/hqdefault.jpg`,
    });
  } catch {
    const response = await fetch(`https://www.youtube.com/oembed?url=${encodeURIComponent(url)}&format=json`);
    if (!response.ok) return NextResponse.json({ error: "Gagal mengambil metadata YouTube" }, { status: 502 });
    const metadata = await response.json();
    return NextResponse.json({
      id,
      title: metadata.title ?? "Video YouTube",
      channel: metadata.author_name ?? "Unknown channel",
      duration: 0,
      thumbnail: `https://i.ytimg.com/vi/${id}/hqdefault.jpg`,
    });
  }
}
