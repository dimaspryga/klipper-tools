import { NextRequest, NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";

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
    .select("id,status,progress,step,error,updated_at")
    .eq("id", id)
    .maybeSingle();
  if (error) {
    console.error("Gagal membaca status job Supabase:", error);
    return NextResponse.json({ error: "Gagal membaca status job" }, { status: 500 });
  }
  if (!job) return NextResponse.json({ error: "Job tidak ditemukan" }, { status: 404 });
  return NextResponse.json(job);
}
