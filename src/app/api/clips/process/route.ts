import { NextRequest, NextResponse } from "next/server";
import { youtubeUrlSchema, clipSettingsSchema } from "@/lib/schemas/clipper.schema";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export async function POST(request: NextRequest) {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return NextResponse.json({ error: "Konfigurasi Supabase belum tersedia" }, { status: 503 });
  const { data: { user }, error: authError } = await supabase.auth.getUser();
  if (authError || !user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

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

  const { data: project, error: projectError } = await supabase
    .from("video_projects")
    .insert({
      owner_id: user.id,
      source_url: urlResult.data,
      status: "queued",
      settings: settingsResult.data,
    })
    .select("id")
    .single();
  if (projectError) {
    console.error("Gagal membuat project klip di Supabase:", projectError);
    return NextResponse.json({ error: "Gagal membuat project klip" }, { status: 500 });
  }

  const { data: job, error: jobError } = await supabase
    .from("processing_jobs")
    .insert({ owner_id: user.id, project_id: project.id })
    .select("id")
    .single();
  if (jobError) {
    console.error("Gagal memasukkan job ke antrean Supabase:", jobError);
    const { error: cleanupError } = await supabase.from("video_projects").delete().eq("id", project.id);
    if (cleanupError) console.error("Gagal membersihkan project yang tidak memiliki job:", cleanupError);
    return NextResponse.json({ error: "Gagal memasukkan job ke antrean" }, { status: 500 });
  }

  const { error: activityError } = await supabase.from("processing_job_events").insert({
    job_id: job.id,
    owner_id: user.id,
    level: "info",
    message: "Job masuk antrean. Menunggu worker lokal mengambil video.",
  });
  if (activityError) {
    console.error("Gagal mencatat activity awal job:", activityError);
    const { error: cleanupError } = await supabase.from("video_projects").delete().eq("id", project.id);
    if (cleanupError) console.error("Gagal membersihkan project tanpa activity:", cleanupError);
    const message =
      activityError.code === "PGRST205" || activityError.code === "42P01"
        ? "Supabase API tidak menemukan tabel log activity. Pastikan skema dijalankan pada project yang sama dengan aplikasi, lalu muat ulang schema cache."
        : activityError.code === "42501"
          ? "Supabase menolak akses ke log activity. Jalankan ulang supabase-schema.sql untuk memperbarui izin dan kebijakan RLS."
          : "Gagal menyiapkan log activity job. Periksa detail error Supabase di log deployment.";
    return NextResponse.json({ error: message }, { status: 500 });
  }

  return NextResponse.json({ jobId: job.id, status: "queued" }, { status: 202 });
}
