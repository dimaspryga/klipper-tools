import { NextRequest, NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const TERMINAL_STATUSES = new Set(["completed", "failed", "cancelled"]);
const ACTIVE_STATUSES = ["downloading", "analyzing", "clipping", "rendering", "processing"];

export async function POST(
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

  const { data: job, error: jobError } = await supabase
    .from("processing_jobs")
    .select("id,owner_id,project_id,status,cancel_requested")
    .eq("id", id)
    .maybeSingle();
  if (jobError) {
    console.error("Gagal membaca job sebelum membatalkan:", jobError);
    return NextResponse.json({ error: "Gagal membaca status job" }, { status: 500 });
  }
  if (!job) return NextResponse.json({ error: "Job tidak ditemukan" }, { status: 404 });
  if (job.status === "cancelled") return NextResponse.json({ status: "cancelled" });
  if (TERMINAL_STATUSES.has(job.status)) {
    return NextResponse.json({ error: `Job sudah berstatus ${job.status}` }, { status: 409 });
  }
  if (job.cancel_requested || job.status === "cancelling") {
    return NextResponse.json({ status: "cancelling", cancelRequested: true });
  }

  if (job.status === "queued") {
    const { data: cancelledJob, error: cancelQueuedError } = await supabase
      .from("processing_jobs")
      .update({
        status: "cancelled",
        cancel_requested: true,
        step: "Dibatalkan sebelum worker mengambil job",
        updated_at: new Date().toISOString(),
      })
      .eq("id", id)
      .eq("status", "queued")
      .select("id")
      .maybeSingle();
    if (cancelQueuedError) {
      console.error("Gagal membatalkan job antrean:", cancelQueuedError);
      return NextResponse.json({ error: "Gagal membatalkan job antrean" }, { status: 500 });
    }

    if (cancelledJob) {
      const { error: projectError } = await supabase
        .from("video_projects")
        .update({ status: "cancelled", updated_at: new Date().toISOString() })
        .eq("id", job.project_id)
        .eq("owner_id", user.id);
      if (projectError) {
        console.error("Gagal memperbarui project yang dibatalkan:", projectError);
        return NextResponse.json({ error: "Job dibatalkan, tetapi status project gagal diperbarui" }, { status: 500 });
      }

      const { error: eventError } = await supabase.from("processing_job_events").insert({
        job_id: id,
        owner_id: user.id,
        level: "warning",
        message: "Job dibatalkan sebelum worker mulai memproses.",
      });
      if (eventError) {
        console.error("Gagal mencatat pembatalan job:", eventError);
        return NextResponse.json({ error: "Job dibatalkan, tetapi log activity gagal disimpan" }, { status: 500 });
      }
      return NextResponse.json({ status: "cancelled" });
    }
  }

  const { data: requestedJob, error: requestError } = await supabase
    .from("processing_jobs")
    .update({
      status: "cancelling",
      cancel_requested: true,
      step: "Perintah stop dikirim; menunggu worker menghentikan proses",
      updated_at: new Date().toISOString(),
    })
    .eq("id", id)
    .eq("cancel_requested", false)
    .in("status", ACTIVE_STATUSES)
    .select("id")
    .maybeSingle();
  if (requestError) {
    console.error("Gagal mengirim permintaan stop ke worker:", requestError);
    return NextResponse.json({ error: "Gagal mengirim permintaan stop" }, { status: 500 });
  }
  if (!requestedJob) {
    const { data: latestJob, error: latestError } = await supabase
      .from("processing_jobs")
      .select("status,cancel_requested")
      .eq("id", id)
      .maybeSingle();
    if (latestError) {
      console.error("Gagal memeriksa status terbaru job:", latestError);
      return NextResponse.json({ error: "Gagal memeriksa status job" }, { status: 500 });
    }
    if (latestJob?.status === "cancelled") return NextResponse.json({ status: "cancelled" });
    if (latestJob && (latestJob.cancel_requested || latestJob.status === "cancelling")) {
      return NextResponse.json({ status: "cancelling", cancelRequested: true });
    }
    return NextResponse.json({ error: "Job sudah selesai atau tidak dapat dihentikan" }, { status: 409 });
  }

  const { error: eventError } = await supabase.from("processing_job_events").insert({
    job_id: id,
    owner_id: user.id,
    level: "warning",
    message: "Permintaan stop diterima. Worker akan menghentikan proses aktif dan membersihkan hasil sementara.",
  });
  if (eventError) {
    console.error("Gagal mencatat permintaan stop:", eventError);
    return NextResponse.json({ error: "Permintaan stop dikirim, tetapi log activity gagal disimpan" }, { status: 500 });
  }

  return NextResponse.json({ status: "cancelling", cancelRequested: true });
}
