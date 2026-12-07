import { NextRequest, NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const STORAGE_BUCKET = "clips-output";

export async function DELETE(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return NextResponse.json({ error: "Konfigurasi Supabase belum tersedia" }, { status: 503 });
  const { data: { user }, error: authError } = await supabase.auth.getUser();
  if (authError || !user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { id } = await context.params;
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) {
    return NextResponse.json({ error: "Klip tidak valid" }, { status: 400 });
  }

  const { data: clip, error: lookupError } = await supabase
    .from("generated_clips")
    .select("id,storage_path,caption_srt_id,caption_srt_en")
    .eq("id", id)
    .maybeSingle();
  if (lookupError) {
    console.error("Gagal mencari klip di Supabase:", lookupError);
    return NextResponse.json({ error: "Gagal mencari klip" }, { status: 500 });
  }
  if (!clip) return NextResponse.json({ error: "Klip tidak ditemukan" }, { status: 404 });

  const storagePaths = [clip.storage_path, clip.caption_srt_id, clip.caption_srt_en].filter(
    (storagePath): storagePath is string => Boolean(storagePath),
  );
  if (storagePaths.length) {
    const { error: storageError } = await supabase.storage.from(STORAGE_BUCKET).remove(storagePaths);
    if (storageError) {
      console.error("Gagal menghapus file klip dari Supabase Storage:", storageError);
      return NextResponse.json({ error: "Gagal menghapus file klip" }, { status: 500 });
    }
  }

  const { error: deleteError } = await supabase.from("generated_clips").delete().eq("id", id);
  if (deleteError) {
    console.error("Gagal menghapus data klip dari Supabase:", deleteError);
    return NextResponse.json({ error: "Gagal menghapus data klip" }, { status: 500 });
  }

  return NextResponse.json({ deleted: true });
}
