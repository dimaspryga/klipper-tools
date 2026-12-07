import { NextRequest, NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const STORAGE_BUCKET = "clips-output";

export async function GET(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return NextResponse.json({ error: "Konfigurasi Supabase belum tersedia" }, { status: 503 });
  const { data: { user }, error: authError } = await supabase.auth.getUser();
  if (authError || !user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { id } = await context.params;
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) {
    return NextResponse.json({ error: "Job tidak valid" }, { status: 400 });
  }

  const { data: job, error } = await supabase
    .from("processing_jobs")
    .select("status,archive_path")
    .eq("id", id)
    .maybeSingle();
  if (error) {
    console.error("Gagal membaca arsip job dari Supabase:", error);
    return NextResponse.json({ error: "Gagal menyiapkan unduhan" }, { status: 500 });
  }
  if (!job) return NextResponse.json({ error: "Job tidak ditemukan" }, { status: 404 });
  if (job.status !== "completed" || !job.archive_path) {
    return NextResponse.json({ error: "Arsip belum tersedia" }, { status: 409 });
  }

  const { data, error: signedUrlError } = await supabase.storage
    .from(STORAGE_BUCKET)
    .createSignedUrl(job.archive_path, 60);
  if (signedUrlError) {
    console.error("Gagal membuat URL unduhan arsip:", signedUrlError);
    return NextResponse.json({ error: "Gagal menyiapkan unduhan" }, { status: 500 });
  }

  return NextResponse.redirect(data.signedUrl);
}
