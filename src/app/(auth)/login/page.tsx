"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { loginSchema } from "@/lib/schemas/clipper.schema";
import { useAuth } from "@/context/AuthContext";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import { getSupabasePublicConfig } from "@/lib/supabase/config";
import { LogIn, Sparkles } from "lucide-react";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const router = useRouter();
  const { signIn } = useAuth();
  const supabaseConfig = getSupabasePublicConfig();
  const supabaseConfigured = Boolean(createSupabaseBrowserClient());

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const parsed = loginSchema.safeParse({ email, password });
    if (!parsed.success) {
      toast.error(parsed.error.issues[0]?.message ?? "Data login tidak valid");
      return;
    }
    setLoading(true);
    try {
      await signIn(email, password);
      const next = new URLSearchParams(window.location.search).get("next");
      router.replace(next?.startsWith("/") ? next : "/dashboard");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Login gagal");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="min-h-screen grid place-items-center bg-[#090a0c] studio-grid px-4">
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute left-[20%] top-[15%] h-72 w-72 rounded-full bg-violet-600/10 blur-[100px]" />
        <div className="absolute bottom-[10%] right-[15%] h-64 w-64 rounded-full bg-cyan-500/10 blur-[100px]" />
      </div>
      <form onSubmit={handleSubmit} className="relative w-full max-w-sm rounded-2xl border border-white/10 bg-[#111216]/95 p-6 shadow-2xl">
        <div className="mb-7 flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-violet-500 text-white"><Sparkles size={18} /></div>
          <div><p className="text-xs text-zinc-500">Private Studio</p><h1 className="text-xl font-semibold">Masuk ke Klipper</h1></div>
        </div>
        <label className="block text-xs font-medium text-zinc-400">Email
          <input className="mt-2 h-11 w-full rounded-lg border border-white/10 bg-black/30 px-3 text-sm outline-none focus:border-violet-500" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="owner@studio.id" />
        </label>
        <label className="mt-4 block text-xs font-medium text-zinc-400">Password
          <input className="mt-2 h-11 w-full rounded-lg border border-white/10 bg-black/30 px-3 text-sm outline-none focus:border-violet-500" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
        </label>
        {!supabaseConfigured && (
          <p className="mt-4 rounded-lg border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
            {!supabaseConfig.success && supabaseConfig.error}
          </p>
        )}
        <button disabled={loading || !supabaseConfigured} className="mt-6 flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-violet-500 text-sm font-semibold hover:bg-violet-400 disabled:opacity-50">
          <LogIn size={16} />{loading ? "Memproses..." : "Masuk"}
        </button>
      </form>
    </main>
  );
}
