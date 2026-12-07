"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion, AnimatePresence } from "framer-motion";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { useClipperWorkspace } from "@/context/ClipperWorkspaceContext";
import { useVideoPreview } from "@/hooks/useVideoPreview";
import { useClipProcessor } from "@/hooks/useClipProcessor";
import { useGeneratedClips } from "@/hooks/useGeneratedClips";
import { usePresets } from "@/hooks/usePresets";
import { useDownloadProject } from "@/hooks/useDownloadProject";
import { extractYouTubeId, youtubeUrlSchema, type AspectRatio, type LanguageMode } from "@/lib/schemas/clipper.schema";
import { Archive, BrainCircuit, Check, Clipboard, Download, Film, FolderArchive, LoaderCircle, LogOut, Play, Search, Settings2, Sparkles, Trash2, WandSparkles } from "lucide-react";

type Tab = "studio" | "library" | "presets";

export default function DashboardPage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("studio");
  const { user, loading, signOut } = useAuth();
  const workspace = useClipperWorkspace();
  const preview = useVideoPreview(workspace.youtubeUrl);
  const processor = useClipProcessor();
  const clips = useGeneratedClips();
  const queryClient = useQueryClient();
  const presets = usePresets();
  const downloadProject = useDownloadProject();
  const [search, setSearch] = useState("");
  const [ratioFilter, setRatioFilter] = useState<"all" | AspectRatio>("all");
  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, router, user]);
  const validUrl = youtubeUrlSchema.safeParse(workspace.youtubeUrl).success;
  const videoId = extractYouTubeId(workspace.youtubeUrl);
  const handledJobs = useRef(new Set<string>());
  const activeJob = useQuery({
    queryKey: ["processing-job", workspace.activeJobId],
    enabled: Boolean(workspace.activeJobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status as string | undefined;
      return status && !["completed", "failed"].includes(status) ? 2000 : false;
    },
    queryFn: async () => {
      const response = await fetch(`/api/clips/jobs/${workspace.activeJobId}`);
      if (!response.ok) throw new Error((await response.json()).error ?? "Gagal memuat status job");
      return await response.json();
    },
  });

  useEffect(() => {
    const jobId = workspace.activeJobId;
    const job = activeJob.data;
    if (!jobId || !job || handledJobs.current.has(jobId)) return;
    if (job.status === "completed") {
      handledJobs.current.add(jobId);
      void queryClient.invalidateQueries({ queryKey: ["generated-clips"] });
      toast.success("Klip selesai. Mengunduh hasil...");
      void downloadJobArchive(jobId).catch((error: unknown) => {
        toast.error(error instanceof Error ? `Auto-download gagal: ${error.message}` : "Auto-download gagal");
      });
    } else if (job.status === "failed") {
      handledJobs.current.add(jobId);
      toast.error(job.error ?? "Pemrosesan klip gagal");
    }
  }, [activeJob.data, workspace.activeJobId, queryClient]);

  const filteredClips = useMemo(() => (clips.data ?? []).filter((clip) =>
    (ratioFilter === "all" || clip.aspectRatio === ratioFilter) &&
    (clip.title.toLowerCase().includes(search.toLowerCase()) || clip.hook.toLowerCase().includes(search.toLowerCase())),
  ), [clips.data, search, ratioFilter]);
  const completedCount = clips.data?.length ?? 0;

  async function pasteClipboard() {
    try {
      workspace.setYoutubeUrl(await navigator.clipboard.readText());
    } catch {
      toast.error("Akses clipboard ditolak");
    }
  }

  async function processVideo() {
    if (!validUrl) return toast.error("Masukkan URL YouTube yang valid");
    try {
      const result = await processor.mutateAsync({ url: workspace.youtubeUrl, settings: workspace.settings });
      workspace.setActiveJobId(result.jobId);
      toast.success("Pemrosesan klip dimulai");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Pemrosesan gagal");
    }
  }

  function updateSetting<K extends keyof typeof workspace.settings>(key: K, value: (typeof workspace.settings)[K]) {
    const next = { ...workspace.settings, [key]: value };
    workspace.setSettings(next);
  }

  return (
    <div className="min-h-screen h-screen flex flex-col bg-[#090a0c]">
      <header className="h-14 shrink-0 border-b border-white/[0.07] px-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-violet-500"><Sparkles size={16} /></div>
          <div><h1 className="text-sm font-semibold leading-4">Klipper</h1><p className="text-[10px] text-zinc-500">AI Video Studio</p></div>
        </div>
        <div className="hidden md:flex items-center gap-2">
          <span className="rounded-full border border-white/10 px-2.5 py-1 text-[11px] text-zinc-400">{completedCount} klip</span>
          <span className="rounded-full border border-emerald-500/20 bg-emerald-500/5 px-2.5 py-1 text-[11px] text-emerald-400">{processor.isPending ? "Job aktif" : "Siap"}</span>
        </div>
        <button onClick={() => signOut()} className="flex h-8 items-center gap-2 rounded-lg border border-white/10 px-3 text-xs text-zinc-300 hover:bg-white/5"><span className="grid h-5 w-5 place-items-center rounded-full bg-violet-500/30 text-[9px]">KO</span><LogOut size={13} /></button>
      </header>

      <nav className="h-12 shrink-0 border-b border-white/[0.07] px-4 flex items-end">
        {([
          ["studio", "Studio Clipper", Film],
          ["library", `Clips Library (${completedCount})`, Archive],
          ["presets", "Style & SFX Presets", Settings2],
        ] as const).map(([value, label, Icon]) => (
          <button key={value} onClick={() => setTab(value)} className="relative h-12 px-4 flex items-center gap-2 text-xs text-zinc-400">
            <Icon size={14} /><span>{label}</span>
            {tab === value && <motion.div layoutId="tab-indicator" className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-violet-500" />}
          </button>
        ))}
      </nav>

      <main className="min-h-0 flex-1">
        <AnimatePresence mode="wait">
          {tab === "studio" && (
            <motion.section key="studio" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="h-full grid grid-cols-1 lg:grid-cols-[60%_40%]">
              <div className="studio-grid min-h-0 p-4 border-r border-white/[0.07] flex flex-col">
                <div className="relative min-h-0 flex-1 overflow-hidden rounded-xl border border-white/10 bg-black">
                  {videoId ? (
                    <iframe className="absolute inset-0 h-full w-full" src={`https://www.youtube-nocookie.com/embed/${videoId}`} allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope" allowFullScreen />
                  ) : (
                    <div className="absolute inset-0 grid place-items-center text-zinc-600"><div className="text-center"><Play className="mx-auto mb-3" /><p className="text-xs">Tempel URL YouTube untuk preview</p></div></div>
                  )}
                  {videoId && (
                    <div className="pointer-events-none absolute inset-y-3 left-1/2 w-[min(36%,220px)] -translate-x-1/2 rounded border border-dashed border-violet-400/60">
                      <div className="absolute bottom-[18%] inset-x-3 text-center">
                        <p className="mx-auto max-w-[92%] rounded-lg bg-black/70 px-2 py-1 text-[clamp(10px,1.2vw,18px)] font-black text-white shadow-lg">RAHASIA YANG TIDAK DIBAHAS</p>
                        {workspace.languageMode !== "id_only" && <p className="mt-1 text-[clamp(7px,.8vw,12px)] text-zinc-200">The secret nobody explains</p>}
                      </div>
                    </div>
                  )}
                </div>
                {preview.data && <div className="mt-2 flex items-center justify-between text-xs"><div className="min-w-0"><p className="truncate font-medium">{preview.data.title}</p><p className="text-zinc-500">{preview.data.channel} · {Math.floor(preview.data.duration / 60)}:{String(preview.data.duration % 60).padStart(2, "0")}</p></div></div>}
                <div className="mt-3 flex gap-2">
                  <div className="relative flex-1">
                    <input value={workspace.youtubeUrl} onChange={(e) => workspace.setYoutubeUrl(e.target.value)} className={`h-11 w-full rounded-lg border bg-[#111216] px-3 pr-20 text-sm outline-none ${workspace.youtubeUrl && !validUrl ? "border-red-500/60" : "border-white/10 focus:border-violet-500"}`} placeholder="https://youtube.com/watch?v=..." />
                    {workspace.youtubeUrl && <button onClick={() => workspace.setYoutubeUrl("")} className="absolute right-10 top-0 h-11 px-2 text-xs text-zinc-500">Bersihkan</button>}
                    <button onClick={pasteClipboard} className="absolute right-1 top-1 h-9 w-8 rounded-md text-zinc-400 hover:bg-white/5" title="Tempel dari clipboard"><Clipboard size={14} /></button>
                  </div>
                </div>
                <button onClick={processVideo} disabled={processor.isPending} className="mt-2 h-11 shrink-0 rounded-lg bg-violet-500 text-sm font-semibold hover:bg-violet-400 disabled:opacity-60 flex items-center justify-center gap-2">
                  {processor.isPending ? <><span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />Memproses video...</> : <><WandSparkles size={16} />Proses & Generate Klip Otomatis</>}
                </button>
              </div>

              <aside className="studio-grid min-h-0 overflow-y-auto p-4">
                <ControlSection title="Clip Settings">
                  <div className="grid grid-cols-3 gap-2">
                    <NumberControl label="Jumlah klip" value={workspace.settings.targetCount} onChange={(value) => updateSetting("targetCount", value)} min={1} max={5} />
                    <SelectControl label="Durasi" value={workspace.settings.durationRange} onChange={(value) => updateSetting("durationRange", value as "15-30s" | "30-60s" | "60-90s")} options={["15-30s", "30-60s", "60-90s"]} />
                    <SelectControl label="Aspect ratio" value={workspace.settings.aspectRatio} onChange={(value) => { updateSetting("aspectRatio", value as AspectRatio); workspace.setAspectRatio(value as AspectRatio); }} options={["9:16", "1:1", "16:9"]} />
                  </div>
                </ControlSection>
                <ControlSection title="Bahasa & Subtitle">
                  <SelectControl label="Mode bahasa" value={workspace.settings.languageMode} onChange={(value) => { updateSetting("languageMode", value as LanguageMode); workspace.setLanguageMode(value as LanguageMode); }} options={["id_only", "id_primary_en_sub", "bilingual_stacked"]} />
                  <SelectControl label="Preset subtitle" value={workspace.settings.subtitlePresetId} onChange={(value) => updateSetting("subtitlePresetId", value)} options={(presets.data?.subtitle ?? []).map((preset) => preset.id)} />
                  <SelectControl label="Animasi" value={workspace.settings.animationMode} onChange={(value) => updateSetting("animationMode", value as typeof workspace.settings.animationMode)} options={["karaoke_highlight", "pop_bounce", "word_by_word", "typewriter"]} />
                  <div className="grid grid-cols-2 gap-2">
                    <Toggle label="Auto Emoji" checked={workspace.settings.autoEmoji} onChange={(value) => updateSetting("autoEmoji", value)} />
                    <Toggle label="Keyword Highlight" checked={workspace.settings.keywordHighlight} onChange={(value) => updateSetting("keywordHighlight", value)} />
                  </div>
                </ControlSection>
                <ControlSection title="Efek Kreatif & SFX">
                  <SelectControl label="Preset efek" value={workspace.settings.effectPresetId} onChange={(value) => updateSetting("effectPresetId", value)} options={(presets.data?.effect ?? []).map((preset) => preset.id)} />
                  <SelectControl label="Transition" value={workspace.settings.transition} onChange={(value) => updateSetting("transition", value as typeof workspace.settings.transition)} options={["whip_pan", "crossfade", "glitch"]} />
                  <div className="grid grid-cols-2 gap-2">
                    <Toggle label="Auto Punch-Zoom" checked={workspace.settings.punchZoom} onChange={(value) => updateSetting("punchZoom", value)} />
                    <Toggle label="Whoosh & Pop SFX" checked={workspace.settings.sfx} onChange={(value) => updateSetting("sfx", value)} />
                  </div>
                </ControlSection>
              </aside>
            </motion.section>
          )}

          {tab === "library" && (
            <motion.section key="library" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="h-full overflow-y-auto p-4 studio-grid">
              <div className="mb-3 flex gap-2">
                <div className="relative flex-1"><Search className="absolute left-3 top-3 text-zinc-500" size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} className="h-10 w-full rounded-lg border border-white/10 bg-[#111216] pl-9 pr-3 text-xs outline-none focus:border-violet-500" placeholder="Cari judul atau hook..." /></div>
                <select value={ratioFilter} onChange={(event) => setRatioFilter(event.target.value as "all" | AspectRatio)} className="h-10 rounded-lg border border-white/10 bg-[#111216] px-3 text-xs">
                  <option value="all">Semua rasio</option>
                  <option value="9:16">9:16</option>
                  <option value="1:1">1:1</option>
                  <option value="16:9">16:9</option>
                </select>
                {workspace.activeJobId && <button onClick={() => window.open(`/api/clips/jobs/${workspace.activeJobId}/download`, "_blank", "noopener,noreferrer")} className="h-10 rounded-lg bg-violet-500 px-3 text-xs font-semibold">Download Semua (.ZIP)</button>}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-3">
                {filteredClips.map((clip) => (
                  <article key={clip.id} className="overflow-hidden rounded-xl border border-white/[0.08] bg-[#111216]">
                    <div className="relative aspect-[9/10] bg-gradient-to-br from-violet-950 via-black to-cyan-950 flex items-center justify-center">
                      {clip.url ? (
                        <video src={clip.url} controls preload="metadata" className="absolute inset-0 h-full w-full object-cover" />
                      ) : (
                        <button className="grid h-10 w-10 place-items-center rounded-full bg-white/90 text-black"><Play size={16} fill="currentColor" /></button>
                      )}
                      <span className="absolute left-2 top-2 rounded bg-black/70 px-2 py-1 text-[10px]">{clip.aspectRatio}</span>
                      <span className="absolute right-2 top-2 rounded bg-emerald-500 px-2 py-1 text-[10px] font-bold text-black">{clip.viralScore}</span>
                      <p className="absolute bottom-[20%] inset-x-5 text-center text-lg font-black text-white drop-shadow-lg">{clip.hook}</p>
                    </div>
                    <div className="p-3"><h3 className="truncate text-sm font-semibold">{clip.title}</h3><p className="mt-1 text-[11px] text-zinc-500">{clip.duration}s · {clip.languageMode} · {clip.styleName}</p>
                      <div className="mt-3 grid grid-cols-4 gap-1">
                        <ActionButton icon={<Download size={13} />} label="MP4" onClick={() => clip.url && window.open(clip.url, "_blank", "noopener,noreferrer")} />
                        <ActionButton icon={<Clipboard size={13} />} label="Caption" onClick={() => navigator.clipboard.writeText(`${clip.title}\n\n${clip.hook}`).then(() => toast.success("Caption disalin"))} />
                        <ActionButton icon={<FolderArchive size={13} />} label="SRT" onClick={() => {
                          const url = clip.srtIdUrl || clip.srtEnUrl;
                          if (url) window.open(url, "_blank", "noopener,noreferrer");
                        }} />
                        <ActionButton icon={<Trash2 size={13} />} label="Hapus" onClick={async () => {
                          const response = await fetch(`/api/clips/${clip.id}`, { method: "DELETE" });
                          if (!response.ok) {
                            toast.error("Gagal menghapus klip");
                            return;
                          }
                          clips.refetch();
                          toast.success("Klip dihapus");
                        }} />
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </motion.section>
          )}

          {tab === "presets" && (
            <motion.section key="presets" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="h-full overflow-y-auto p-4 studio-grid">
              <div className="grid md:grid-cols-2 gap-4">
                <PresetList title="Subtitle Presets" items={presets.data?.subtitle ?? []} />
                <PresetList title="Effect & SFX Presets" items={presets.data?.effect ?? []} />
              </div>
            </motion.section>
          )}
        </AnimatePresence>
      </main>

      <footer className="h-12 shrink-0 border-t border-white/[0.07] px-4 flex items-center justify-between text-[11px] text-zinc-500">
        <div className="flex gap-4"><span className="text-emerald-400">● FFmpeg ready</span><span className="text-emerald-400">● Supabase ready</span></div>
        <button onClick={() => downloadProject().catch((error) => toast.error(error instanceof Error ? error.message : "Export gagal"))} className="h-8 flex items-center gap-2 rounded-lg border border-white/10 px-3 text-zinc-300 hover:bg-white/5"><FolderArchive size={13} />Download Project Source (.ZIP)</button>
      </footer>
      {workspace.activeJobId && activeJob.data && !["completed", "failed"].includes(activeJob.data.status) && (
        <AiProcessingLoader
          progress={Number(activeJob.data.progress ?? 0)}
          status={String(activeJob.data.status)}
          step={String(activeJob.data.step ?? "Menyiapkan worker")}
        />
      )}
    </div>
  );
}

async function downloadJobArchive(jobId: string) {
  const response = await fetch(`/api/clips/jobs/${jobId}/download`);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error ?? "Tidak dapat menyiapkan file ZIP");
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = `klipper-${jobId}.zip`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}

function AiProcessingLoader({ progress, status, step }: { progress: number; status: string; step: string }) {
  const stages = [
    { key: "downloading", label: "Mengambil video" },
    { key: "transcribing", label: "AI transkripsi & bahasa" },
    { key: "clipping", label: "Menganalisis momen terbaik" },
    { key: "rendering", label: "Merender klip & subtitle" },
  ];
  const activeStage = stages.findIndex((stage) => stage.key === status);

  return (
    <motion.div
      className="fixed inset-0 z-50 grid place-items-center bg-black/75 p-4 backdrop-blur-md"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      role="dialog"
      aria-modal="true"
      aria-label="Proses AI sedang berjalan"
    >
      <motion.section
        initial={{ opacity: 0, scale: 0.96, y: 12 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        className="relative w-full max-w-md overflow-hidden rounded-2xl border border-violet-400/20 bg-[#101116] p-6 shadow-[0_0_80px_rgba(124,58,237,0.18)]"
      >
        <div className="pointer-events-none absolute -right-20 -top-20 h-48 w-48 rounded-full bg-violet-500/15 blur-3xl" />
        <div className="relative flex items-center gap-4">
          <div className="relative grid h-14 w-14 shrink-0 place-items-center rounded-2xl border border-violet-400/20 bg-violet-500/10 text-violet-300">
            <motion.div
              className="absolute inset-0 rounded-2xl border border-violet-400/50"
              animate={{ scale: [1, 1.18, 1], opacity: [0.7, 0, 0.7] }}
              transition={{ duration: 2, repeat: Infinity }}
            />
            <BrainCircuit size={25} />
            <motion.span
              className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-cyan-300 shadow-[0_0_12px_#67e8f9]"
              animate={{ opacity: [0.3, 1, 0.3] }}
              transition={{ duration: 1.2, repeat: Infinity }}
            />
          </div>
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-violet-300">AI Clip Engine</p>
            <h2 className="mt-1 text-lg font-semibold">Sedang memproses video</h2>
          </div>
        </div>

        <div className="relative mt-6">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="text-zinc-400">{step}</span>
            <span className="font-mono text-violet-200">{Math.max(0, Math.min(100, progress))}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-white/[0.07]">
            <motion.div
              className="h-full rounded-full bg-gradient-to-r from-violet-600 via-fuchsia-400 to-cyan-300 shadow-[0_0_18px_rgba(167,139,250,0.6)]"
              initial={{ width: 0 }}
              animate={{ width: `${Math.max(3, Math.min(100, progress))}%` }}
              transition={{ duration: 0.6, ease: "easeOut" }}
            />
          </div>
          <div className="mt-5 space-y-3">
            {stages.map((stage, index) => {
              const isDone = activeStage > index;
              const isActive = activeStage === index;
              return (
                <div key={stage.key} className={`flex items-center gap-3 text-xs ${isDone || isActive ? "text-zinc-200" : "text-zinc-600"}`}>
                  <span className={`grid h-5 w-5 place-items-center rounded-full border ${isDone ? "border-emerald-400/40 bg-emerald-400/10 text-emerald-300" : isActive ? "border-violet-400/40 bg-violet-400/10 text-violet-200" : "border-white/10"}`}>
                    {isDone ? <Check size={12} /> : isActive ? <LoaderCircle size={12} className="animate-spin" /> : <span className="text-[9px]">{index + 1}</span>}
                  </span>
                  {stage.label}
                  {isActive && <motion.span className="ml-auto flex gap-1" aria-hidden="true">{[0, 1, 2].map((dot) => <motion.i key={dot} className="h-1 w-1 rounded-full bg-violet-300" animate={{ opacity: [0.2, 1, 0.2] }} transition={{ duration: 1, delay: dot * 0.18, repeat: Infinity }} />)}</motion.span>}
                </div>
              );
            })}
          </div>
        </div>
        <p className="relative mt-5 border-t border-white/[0.07] pt-4 text-[11px] leading-relaxed text-zinc-500">
          Jangan tutup halaman ini. Setelah render selesai, ZIP berisi klip dan subtitle akan mulai diunduh otomatis.
        </p>
      </motion.section>
    </motion.div>
  );
}

function ControlSection({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="mb-3 rounded-xl border border-white/[0.08] bg-[#111216]/90 p-3"><h2 className="mb-3 text-xs font-semibold">{title}</h2><div className="space-y-2">{children}</div></section>;
}

function NumberControl({ label, value, onChange, min, max }: { label: string; value: number; onChange: (value: number) => void; min: number; max: number }) {
  return <label className="text-[10px] text-zinc-500">{label}<input type="number" min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} className="mt-1 h-9 w-full rounded-md border border-white/10 bg-black/30 px-2 text-xs text-zinc-200 outline-none" /></label>;
}

function SelectControl({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: string[] }) {
  return <label className="block text-[10px] text-zinc-500">{label}<select value={value} onChange={(e) => onChange(e.target.value)} className="mt-1 h-9 w-full rounded-md border border-white/10 bg-[#17181c] px-2 text-xs text-zinc-200 outline-none">{options.map((option) => <option key={option} value={option}>{option}</option>)}</select></label>;
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return <button type="button" onClick={() => onChange(!checked)} className="flex h-9 items-center justify-between rounded-md border border-white/10 px-2 text-[10px] text-zinc-400"><span>{label}</span><span className={`h-4 w-7 rounded-full p-0.5 transition ${checked ? "bg-violet-500" : "bg-zinc-700"}`}><span className={`block h-3 w-3 rounded-full bg-white transition ${checked ? "translate-x-3" : ""}`} /></span></button>;
}

function ActionButton({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick?: () => void }) {
  return <button onClick={onClick} className="h-8 rounded-md border border-white/[0.08] flex items-center justify-center gap-1 text-[9px] text-zinc-400 hover:bg-white/5">{icon}{label}</button>;
}

function PresetList({ title, items }: { title: string; items: { id: string; name: string; description: string }[] }) {
  return <section className="rounded-xl border border-white/[0.08] bg-[#111216] p-4"><div className="mb-3 flex justify-between"><h2 className="text-sm font-semibold">{title}</h2><button className="rounded-md bg-violet-500 px-3 py-1.5 text-[11px] font-semibold">+ Baru</button></div><div className="space-y-2">{items.map((item) => <article key={item.id} className="rounded-lg border border-white/[0.08] p-3"><p className="text-xs font-medium">{item.name}</p><p className="mt-1 text-[11px] text-zinc-500">{item.description}</p></article>)}</div></section>;
}
