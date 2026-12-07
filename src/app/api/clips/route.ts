import { NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const STORAGE_BUCKET = "clips-output";
const SIGNED_URL_SECONDS = 60 * 60;

export async function GET() {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return NextResponse.json({ error: "Konfigurasi Supabase belum tersedia" }, { status: 503 });
  const { data: { user }, error: authError } = await supabase.auth.getUser();
  if (authError || !user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { data: rows, error } = await supabase
    .from("generated_clips")
    .select("id,title,hook_caption,language_mode,aspect_ratio,duration,viral_score,style_name,storage_path,caption_srt_id,caption_srt_en,favorite,created_at")
    .order("created_at", { ascending: false });
  if (error) {
    console.error("Gagal memuat klip dari Supabase:", error);
    return NextResponse.json({ error: "Gagal memuat klip" }, { status: 500 });
  }

  const clips = [];
  for (const row of rows) {
    if (!row.storage_path) {
      console.error("Clip tidak memiliki storage_path:", row.id);
      return NextResponse.json({ error: "File klip tidak terhubung ke storage" }, { status: 500 });
    }
    const { data: video, error: videoError } = await supabase.storage
      .from(STORAGE_BUCKET)
      .createSignedUrl(row.storage_path, SIGNED_URL_SECONDS);
    if (videoError) {
      console.error("Gagal membuat URL klip:", videoError);
      return NextResponse.json({ error: "Gagal menyiapkan URL klip" }, { status: 500 });
    }

    let srtIdUrl = "";
    if (row.caption_srt_id) {
      const { data, error: srtError } = await supabase.storage
        .from(STORAGE_BUCKET)
        .createSignedUrl(row.caption_srt_id, SIGNED_URL_SECONDS, { download: `${row.id}.srt` });
      if (srtError) {
        console.error("Gagal membuat URL subtitle ID:", srtError);
        return NextResponse.json({ error: "Gagal menyiapkan subtitle" }, { status: 500 });
      }
      srtIdUrl = data.signedUrl;
    }

    let srtEnUrl = "";
    if (row.caption_srt_en) {
      const { data, error: srtError } = await supabase.storage
        .from(STORAGE_BUCKET)
        .createSignedUrl(row.caption_srt_en, SIGNED_URL_SECONDS);
      if (srtError) {
        console.error("Gagal membuat URL subtitle EN:", srtError);
        return NextResponse.json({ error: "Gagal menyiapkan subtitle" }, { status: 500 });
      }
      srtEnUrl = data.signedUrl;
    }

    clips.push({
      id: row.id,
      title: row.title,
      hook: row.hook_caption || row.title,
      duration: row.duration,
      aspectRatio: row.aspect_ratio,
      languageMode: row.language_mode,
      viralScore: row.viral_score ?? 0,
      styleName: row.style_name ?? "",
      createdAt: row.created_at,
      favorite: row.favorite,
      url: video.signedUrl,
      srtUrl: srtIdUrl,
      srtId: row.caption_srt_id ?? "",
      srtEn: row.caption_srt_en ?? "",
      srtIdUrl,
      srtEnUrl,
    });
  }

  return NextResponse.json(clips);
}
