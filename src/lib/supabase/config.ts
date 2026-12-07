type SupabasePublicConfig =
  | { success: true; url: string; key: string }
  | { success: false; error: string };

export function getSupabasePublicConfig(): SupabasePublicConfig {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim();
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY?.trim();

  if (!url || !key) {
    return {
      success: false,
      error: "Konfigurasi Supabase belum lengkap. Isi Project URL dan Publishable key.",
    };
  }

  let parsedUrl: URL;
  try {
    parsedUrl = new URL(url);
  } catch {
    return {
      success: false,
      error: "Project URL Supabase tidak valid. Gunakan URL proyek dari Project Settings → API.",
    };
  }

  if (parsedUrl.protocol !== "https:" && parsedUrl.protocol !== "http:") {
    return {
      success: false,
      error: "Project URL Supabase harus menggunakan HTTP atau HTTPS.",
    };
  }

  if (
    (parsedUrl.hostname === "supabase.com" || parsedUrl.hostname === "www.supabase.com") &&
    parsedUrl.pathname.startsWith("/dashboard/")
  ) {
    return {
      success: false,
      error: "Gunakan Project URL dari Project Settings → API, bukan URL dashboard Supabase.",
    };
  }

  return { success: true, url, key };
}
