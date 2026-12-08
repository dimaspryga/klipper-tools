"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion, AnimatePresence } from "framer-motion";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { useClipperWorkspace } from "@/context/ClipperWorkspaceContext";
import { useClipProcessor } from "@/hooks/useClipProcessor";
import { useGeneratedClips } from "@/hooks/useGeneratedClips";
import { useDownloadProject } from "@/hooks/useDownloadProject";
import { extractYouTubeId, youtubeUrlSchema, type AspectRatio } from "@/lib/schemas/clipper.schema";
import { Activity, Archive, Check, Clipboard, Download, Film, FolderArchive, LoaderCircle, LogOut, Play, Search, Sparkles, Trash2, WandSparkles } from "lucide-react";

type Tab = "studio" | "library";
type JobActivity = { id: string; level: "info" | "warning" | "error"; message: string; created_at: string };

export default function DashboardPage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("studio");
  const { user, loading, signOut } = useAuth();
  const workspace = useClipperWorkspace();
  const processor = useClipProcessor();
  const clips = useGeneratedClips();
  const queryClient = useQueryClient();
  const downloadProject = useDownloadProject();
  const [search, setSearch] = useState("");
  const [ratioFilter, setRatioFilter] = useState<"all" | AspectRatio>("all");
  const [cancelPending, setCancelPending] = useState(false);
  const [cancelSubmitted, setCancelSubmitted] = useState(false);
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
      return status && !["completed", "failed", "cancelled"].includes(status) ? 2000 : false;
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
      if (job.local_archive_path) {
        toast.success(`ZIP tersimpan di ${job.local_archive_path}`);
      } else {
        toast.success("Klip selesai. Mengunduh hasil...");
        void downloadJobArchive(jobId).catch((error: unknown) => {
          toast.error(error instanceof Error ? `Auto-download gagal: ${error.message}` : "Auto-download gagal");
        });
      }
    } else if (job.status === "failed") {
      handledJobs.current.add(jobId);
      toast.error(job.error ?? "Pemrosesan klip gagal");
    } else if (job.status === "cancelled") {
      handledJobs.current.add(jobId);
      toast.info("Pemrosesan klip dibatalkan");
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
      setCancelSubmitted(false);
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

  async function cancelActiveJob() {
    const jobId = workspace.activeJobId;
    if (!jobId || cancelPending || cancelSubmitted) return;
    setCancelPending(true);
    try {
      const response = await fetch(`/api/clips/jobs/${jobId}/cancel`, { method: "POST" });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error ?? "Tidak dapat menghentikan job");
      setCancelSubmitted(true);
      await activeJob.refetch();
      toast.info(result.status === "cancelled" ? "Job antrean dibatalkan" : "Permintaan stop dikirim ke worker");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Tidak dapat menghentikan job");
    } finally {
      setCancelPending(false);
    }
  }

  return (
    <div className="min-h-screen h-screen flex flex-col bg-[#090a0c]">
      <header className="h-14 shrink-0 border-b border-white/[0.07] px-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-[#ff2d55]"><Sparkles size={16} /></div>
          <div><h1 className="text-sm font-semibold leading-4">Klipper</h1><p className="text-[10px] text-zinc-500">Local Rule-Based Clip Studio</p></div>
        </div>
        <div className="hidden md:flex items-center gap-2">
          <span className="rounded-full border border-white/10 px-2.5 py-1 text-[11px] text-zinc-400">{completedCount} klip</span>
          <span className="rounded-full border border-[#ff2d55]/25 bg-[#ff2d55]/5 px-2.5 py-1 text-[11px] text-[#ff6b85]">{processor.isPending ? "Job aktif" : "Siap"}</span>
        </div>
        <button onClick={() => signOut()} className="flex h-8 items-center gap-2 rounded-lg border border-white/10 px-3 text-xs text-zinc-300 hover:bg-white/5"><span className="grid h-5 w-5 place-items-center rounded-full bg-[#ff2d55]/30 text-[9px]">KO</span><LogOut size={13} /></button>
      </header>

      <nav className="h-12 shrink-0 border-b border-white/[0.07] px-4 flex items-end">
        {([
          ["studio", "Studio Clipper", Film],
          ["library", `Clips Library (${completedCount})`, Archive],
        ] as const).map(([value, label, Icon]) => (
          <button key={value} onClick={() => setTab(value)} className="relative h-12 px-4 flex items-center gap-2 text-xs text-zinc-400">
            <Icon size={14} /><span>{label}</span>
            {tab === value && <motion.div layoutId="tab-indicator" className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[#ff2d55]" />}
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
                </div>
                <div className="mt-3 flex gap-2">
                  <div className="relative flex-1">
                    <input value={workspace.youtubeUrl} onChange={(e) => workspace.setYoutubeUrl(e.target.value)} className={`h-11 w-full rounded-lg border bg-[#111216] px-3 pr-20 text-sm outline-none ${workspace.youtubeUrl && !validUrl ? "border-[#ff2d55]/60" : "border-white/10 focus:border-[#ff2d55]"}`} placeholder="https://youtube.com/watch?v=..." />
                    {workspace.youtubeUrl && <button onClick={() => workspace.setYoutubeUrl("")} className="absolute right-10 top-0 h-11 px-2 text-xs text-zinc-500">Bersihkan</button>}
                    <button onClick={pasteClipboard} className="absolute right-1 top-1 h-9 w-8 rounded-md text-zinc-400 hover:bg-white/5" title="Tempel dari clipboard"><Clipboard size={14} /></button>
                  </div>
                </div>
                <button onClick={processVideo} disabled={processor.isPending} className="mt-2 h-11 shrink-0 rounded-lg bg-[#ff2d55] text-sm font-semibold hover:bg-[#ff526f] disabled:opacity-60 flex items-center justify-center gap-2">
                  {processor.isPending ? <><span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />Memproses video...</> : <><WandSparkles size={16} />Analisis & Potong Klip Otomatis</>}
                </button>
              </div>

              <aside className="studio-grid min-h-0 overflow-y-auto p-4">
                <ControlSection title="Clip Settings">
                  <div className="grid grid-cols-3 gap-2">
                    <NumberControl label="Jumlah klip" value={workspace.settings.targetCount} onChange={(value) => updateSetting("targetCount", value)} min={1} max={5} />
                    <SelectControl label="Durasi" value={workspace.settings.durationRange} onChange={(value) => updateSetting("durationRange", value as "15-30s" | "30-60s" | "60-90s")} options={["15-30s", "30-60s", "60-90s"]} />
                    <SelectControl label="Aspect ratio" value={workspace.settings.aspectRatio} onChange={(value) => updateSetting("aspectRatio", value as AspectRatio)} options={["9:16", "1:1", "16:9"]} />
                  </div>
                </ControlSection>
                <ControlSection title="Metode pemilihan klip">
                  <p className="text-[11px] leading-relaxed text-zinc-400">
                    Klip dipilih lokal dari aktivitas audio dan pergantian adegan. Subtitle dibuat offline di PC worker; model perlu diunduh saat pertama kali. Periksa dan edit SRT karena transkripsi otomatis bisa salah.
                  </p>
                </ControlSection>
                <ControlSection title="Subtitle">
                  <Toggle
                    label="Dengan subtitle"
                    checked={workspace.settings.subtitleEnabled}
                    onChange={(value) => updateSetting("subtitleEnabled", value)}
                  />
                  {workspace.settings.subtitleEnabled && (
                    <>
                      <SelectControl
                        label="Bahasa ucapan"
                        value={workspace.settings.subtitleLanguage}
                        onChange={(value) => updateSetting("subtitleLanguage", value as "auto" | "id" | "en")}
                        options={[
                          { value: "auto", label: "Otomatis" },
                          { value: "id", label: "Indonesia" },
                          { value: "en", label: "English" },
                        ]}
                      />
                      <SelectControl
                        label="Posisi subtitle"
                        value={workspace.settings.subtitlePosition}
                        onChange={(value) => updateSetting("subtitlePosition", value as "top" | "center" | "bottom")}
                        options={[
                          { value: "top", label: "Atas" },
                          { value: "center", label: "Tengah" },
                          { value: "bottom", label: "Bawah" },
                        ]}
                      />
                      <p className="text-[10px] text-zinc-500">Pilih bahasa yang diucapkan di video; pilihan bahasa tidak menerjemahkan ucapan.</p>
                    </>
                  )}
                </ControlSection>
                <ControlSection title="Render">
                  <Toggle label="Zoom perlahan" checked={workspace.settings.punchZoom} onChange={(value) => updateSetting("punchZoom", value)} />
                  <SelectControl
                    label="Gaya efek"
                    value={workspace.settings.visualStyle[0].toUpperCase() + workspace.settings.visualStyle.slice(1)}
                    onChange={(value) => updateSetting("visualStyle", value.toLowerCase() as "clean" | "vibrant" | "none")}
                    options={["Vibrant", "Clean", "None"]}
                  />
                </ControlSection>
                <ControlSection title="Transisi video">
                  <SelectControl
                    label="Efek transisi"
                    value={workspace.settings.transitionEffect}
                    onChange={(value) => updateSetting("transitionEffect", value as "none" | "fire" | "shadow")}
                    options={[
                      { value: "none", label: "Tanpa efek" },
                      { value: "fire", label: "Api / glow merah-oranye" },
                      { value: "shadow", label: "Bayangan gelap" },
                    ]}
                  />
                  <SelectControl
                    label="Terapkan pada"
                    value={workspace.settings.transitionPlacement}
                    onChange={(value) => updateSetting("transitionPlacement", value as "clip_edges" | "scene_cuts" | "both")}
                    options={[
                      { value: "clip_edges", label: "Awal dan akhir klip" },
                      { value: "scene_cuts", label: "Pergantian adegan" },
                      { value: "both", label: "Keduanya" },
                    ]}
                  />
                  <p className="text-[10px] text-zinc-500">Efek api berupa kilatan glow lokal, bukan footage api.</p>
                </ControlSection>
              </aside>
            </motion.section>
          )}

          {tab === "library" && (
            <motion.section key="library" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="h-full overflow-y-auto p-4 studio-grid">
              <div className="mb-3 flex gap-2">
                <div className="relative flex-1"><Search className="absolute left-3 top-3 text-zinc-500" size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} className="h-10 w-full rounded-lg border border-white/10 bg-[#111216] pl-9 pr-3 text-xs outline-none focus:border-[#ff2d55]" placeholder="Cari judul atau hook..." /></div>
                <select value={ratioFilter} onChange={(event) => setRatioFilter(event.target.value as "all" | AspectRatio)} className="h-10 rounded-lg border border-white/10 bg-[#111216] px-3 text-xs">
                  <option value="all">Semua rasio</option>
                  <option value="9:16">9:16</option>
                  <option value="1:1">1:1</option>
                  <option value="16:9">16:9</option>
                </select>
                {workspace.activeJobId && <button onClick={() => {
                  const jobId = workspace.activeJobId;
                  if (!jobId) return;
                  if (activeJob.data?.local_archive_path) openLocalArchive(jobId);
                  else window.open(`/api/clips/jobs/${jobId}/download`, "_blank", "noopener,noreferrer");
                }} className="h-10 rounded-lg bg-[#ff2d55] px-3 text-xs font-semibold">
                  {activeJob.data?.local_archive_path ? "Buka ZIP lokal" : "Download Semua (.ZIP)"}
                </button>}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-3">
                {filteredClips.map((clip) => (
                  <article key={clip.id} className="overflow-hidden rounded-xl border border-white/[0.08] bg-[#111216]">
                    <div className="relative aspect-[9/10] bg-gradient-to-br from-[#3b0711] via-black to-[#ff2d55]/20 flex items-center justify-center">
                      {clip.url ? (
                        <video src={clip.url} controls preload="metadata" className="absolute inset-0 h-full w-full object-cover" />
                      ) : (
                        <button className="grid h-10 w-10 place-items-center rounded-full bg-white/90 text-black"><Play size={16} fill="currentColor" /></button>
                      )}
                      <span className="absolute left-2 top-2 rounded bg-black/70 px-2 py-1 text-[10px]">{clip.aspectRatio}</span>
                    </div>
                    <div className="p-3"><h3 className="truncate text-sm font-semibold">{clip.title}</h3><p className="mt-1 text-[11px] text-zinc-500">{clip.duration}s · {clip.aspectRatio}</p>
                      <div className="mt-3 grid grid-cols-3 gap-1">
                        <ActionButton icon={<Download size={13} />} label="MP4" onClick={() => clip.url && window.open(clip.url, "_blank", "noopener,noreferrer")} />
                        {clip.srtUrl && <a href={clip.srtUrl} className="h-8 rounded-md border border-white/[0.08] flex items-center justify-center gap-1 text-[9px] text-zinc-400 hover:bg-white/5">SRT</a>}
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

        </AnimatePresence>
      </main>

      <footer className="h-12 shrink-0 border-t border-white/[0.07] px-4 flex items-center justify-between text-[11px] text-zinc-500">
        <div className="flex gap-4"><span className="text-[#ff496c]">● FFmpeg ready</span><span className="text-[#ff496c]">● Supabase ready</span></div>
        <button onClick={() => downloadProject().catch((error) => toast.error(error instanceof Error ? error.message : "Export gagal"))} className="h-8 flex items-center gap-2 rounded-lg border border-white/10 px-3 text-zinc-300 hover:bg-white/5"><FolderArchive size={13} />Download Project Source (.ZIP)</button>
      </footer>
      {workspace.activeJobId && (
        <ProcessingLoader
          jobId={workspace.activeJobId}
          progress={Number(activeJob.data?.progress ?? 0)}
          status={String(activeJob.data?.status ?? "queued")}
          step={String(activeJob.data?.step ?? "Menunggu worker lokal")}
          localArchivePath={String(activeJob.data?.local_archive_path ?? "")}
          activity={(activeJob.data?.activity ?? []) as JobActivity[]}
          createdAt={String(activeJob.data?.created_at ?? "")}
          updatedAt={String(activeJob.data?.updated_at ?? "")}
          error={String(activeJob.data?.error ?? "")}
          queryError={activeJob.error instanceof Error ? activeJob.error.message : ""}
          cancelRequested={Boolean(activeJob.data?.cancel_requested || cancelSubmitted)}
          cancelPending={cancelPending}
          onCancel={cancelActiveJob}
          onClose={() => {
            if (["completed", "failed", "cancelled"].includes(String(activeJob.data?.status))) {
              workspace.setActiveJobId(null);
              setCancelSubmitted(false);
            }
          }}
          onRetry={() => void activeJob.refetch()}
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

function openLocalArchive(jobId: string) {
  window.open(`http://127.0.0.1:8765/open/${jobId}`, "_blank", "noopener,noreferrer");
}

function ProcessingLoader({
  jobId,
  progress,
  status,
  step,
  localArchivePath,
  activity,
  createdAt,
  updatedAt,
  error,
  queryError,
  cancelRequested,
  cancelPending,
  onCancel,
  onClose,
  onRetry,
}: {
  jobId: string;
  progress: number;
  status: string;
  step: string;
  localArchivePath: string;
  activity: JobActivity[];
  createdAt: string;
  updatedAt: string;
  error: string;
  queryError: string;
  cancelRequested: boolean;
  cancelPending: boolean;
  onCancel: () => void;
  onClose: () => void;
  onRetry: () => void;
}) {
  const [now, setNow] = useState(0);
  const activityEndRef = useRef<HTMLLIElement>(null);
  const latestActivityId = activity[activity.length - 1]?.id;
  const stages = [
    { key: "downloading", label: "Mengambil video" },
    { key: "analyzing", label: "Menganalisis aktivitas audio dan adegan" },
    { key: "clipping", label: "Memilih segmen dengan aturan lokal" },
    { key: "rendering", label: "Merender file klip" },
  ];
  const activeStage = stages.findIndex((stage) => stage.key === status);
  const isTerminal = ["completed", "failed", "cancelled"].includes(status);
  const queueAge = createdAt ? now - Date.parse(createdAt) : 0;
  const updateAge = updatedAt ? now - Date.parse(updatedAt) : 0;
  const workerMayBeStalled = !isTerminal && status !== "queued" && updateAge > 60_000;

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 5000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    activityEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [latestActivityId]);

  return (
    <motion.div
      className="fixed inset-0 z-50 grid place-items-center bg-black/75 p-4 backdrop-blur-md"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      role="dialog"
      aria-modal="true"
      aria-label="Pemrosesan klip lokal sedang berjalan"
    >
      <motion.section
        initial={{ opacity: 0, scale: 0.96, y: 12 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        className="relative max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-[#ff2d55]/20 bg-[#101116] p-6 shadow-[0_0_80px_rgba(255,45,85,0.18)]"
      >
        <div className="pointer-events-none absolute -right-20 -top-20 h-48 w-48 rounded-full bg-[#ff2d55]/15 blur-3xl" />
        <div className="relative flex items-center gap-4">
          <div className="relative grid h-14 w-14 shrink-0 place-items-center rounded-2xl border border-[#ff2d55]/20 bg-[#ff2d55]/10 text-[#ff6b85]">
            <motion.div
              className="absolute inset-0 rounded-2xl border border-[#ff2d55]/50"
              animate={{ scale: [1, 1.18, 1], opacity: [0.7, 0, 0.7] }}
              transition={{ duration: 2, repeat: Infinity }}
            />
            <Activity size={25} />
            <motion.span
              className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-[#ff8c9f] shadow-[0_0_12px_#ff2d55]"
              animate={{ opacity: [0.3, 1, 0.3] }}
              transition={{ duration: 1.2, repeat: Infinity }}
            />
          </div>
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-[#ff6b85]">Local Clip Engine</p>
            <h2 className="mt-1 text-lg font-semibold">
              {status === "completed" ? "Pemrosesan selesai" : status === "failed" ? "Pemrosesan gagal" : status === "cancelled" ? "Job dibatalkan" : "Sedang memproses video"}
            </h2>
          </div>
        </div>

        <div className="relative mt-6">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="text-zinc-400">{step}</span>
            <span className="font-mono text-[#ffb0bd]">{Math.max(0, Math.min(100, progress))}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-white/[0.07]">
            <motion.div
              className="h-full rounded-full bg-gradient-to-r from-[#c9183a] via-[#ff2d55] to-[#ff9cad] shadow-[0_0_18px_rgba(255,45,85,0.5)]"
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
                <div key={stage.key} className={`flex items-center gap-3 text-xs ${isDone || isActive || (status === "completed" && activeStage < 0) ? "text-zinc-200" : "text-zinc-600"}`}>
                  <span className={`grid h-5 w-5 place-items-center rounded-full border ${isDone ? "border-[#ff2d55]/40 bg-[#ff2d55]/10 text-[#ff6b85]" : isActive ? "border-[#ff2d55]/40 bg-[#ff2d55]/10 text-[#ffb0bd]" : "border-white/10"}`}>
                    {isDone || (status === "completed" && activeStage < 0) ? <Check size={12} /> : isActive ? <LoaderCircle size={12} className="animate-spin" /> : <span className="text-[9px]">{index + 1}</span>}
                  </span>
                  {stage.label}
                  {isActive && <motion.span className="ml-auto flex gap-1" aria-hidden="true">{[0, 1, 2].map((dot) => <motion.i key={dot} className="h-1 w-1 rounded-full bg-[#ff6b85]" animate={{ opacity: [0.2, 1, 0.2] }} transition={{ duration: 1, delay: dot * 0.18, repeat: Infinity }} />)}</motion.span>}
                </div>
              );
            })}
          </div>
        </div>

        {status === "queued" && (
          <p className={`mt-4 rounded-lg border p-3 text-xs ${queueAge > 30_000 ? "border-[#ff2d55]/30 bg-[#ff2d55]/5 text-[#ffb0bd]" : "border-white/10 bg-white/[0.03] text-zinc-300"}`}>
            {queueAge > 30_000
              ? "Job masih antre. Worker lokal belum mengambilnya—pastikan terminal yang menjalankan scripts/supabase_worker.py aktif."
              : "Job menunggu worker lokal. Pastikan komputer worker menyala dan terhubung ke internet."}
          </p>
        )}
        {status === "cancelling" && (
          <p className="mt-4 rounded-lg border border-[#ff2d55]/30 bg-[#ff2d55]/5 p-3 text-xs text-[#ffb0bd]">
            Perintah stop sudah dikirim. Worker perlu aktif untuk menghentikan proses; jika komputer worker offline, pembatalan belum terkonfirmasi.
          </p>
        )}
        {workerMayBeStalled && (
          <p className="mt-4 rounded-lg border border-[#ff2d55]/30 bg-[#ff2d55]/5 p-3 text-xs text-[#ffb0bd]">
            Tidak ada heartbeat worker lebih dari satu menit. Proses mungkin macet atau worker terputus; periksa log di komputer worker atau kirim perintah stop.
          </p>
        )}
        {error && <p className="mt-3 rounded-lg border border-[#ff2d55]/30 bg-[#ff2d55]/5 p-3 text-xs text-[#ffb0bd]">{error}</p>}
        {queryError && (
          <div className="mt-3 rounded-lg border border-[#ff2d55]/30 bg-[#ff2d55]/5 p-3 text-xs text-[#ffb0bd]">
            Gagal memuat status/log: {queryError}
            <button onClick={onRetry} className="ml-2 underline">Coba lagi</button>
          </div>
        )}
        {localArchivePath && status === "completed" && (
          <div className="mt-4 rounded-lg border border-[#ff2d55]/30 bg-[#ff2d55]/5 p-3 text-xs text-[#ffe0e6]">
            <p>ZIP disimpan di PC worker:</p>
            <code className="mt-1 block break-all text-[11px] text-[#ffb0bd]">{localArchivePath}</code>
            <div className="mt-3 flex flex-wrap gap-2">
              <button onClick={() => openLocalArchive(jobId)} className="h-8 rounded-md bg-[#ff2d55]/15 px-3 font-semibold hover:bg-[#ff2d55]/25">
                Buka di File Explorer
              </button>
              <button
                onClick={() => navigator.clipboard.writeText(localArchivePath).then(
                  () => toast.success("Lokasi file disalin"),
                  () => toast.error("Tidak dapat menyalin lokasi file"),
                )}
                className="h-8 rounded-md border border-white/10 px-3 hover:bg-white/5"
              >
                Salin lokasi
              </button>
            </div>
          </div>
        )}

        <section className="mt-5 rounded-xl border border-white/10 bg-black/20 p-3">
          <h3 className="mb-2 flex items-center gap-2 text-xs font-semibold text-zinc-200">
            <Activity size={14} /> Log activity
          </h3>
          <ol aria-live="polite" className="activity-log max-h-40 space-y-2 overflow-y-scroll overscroll-contain">
            {activity.length ? activity.slice(-12).map((event) => (
              <li key={event.id} className="flex gap-2 text-[11px] leading-relaxed">
                <time className="shrink-0 font-mono text-zinc-500">
                  {new Date(event.created_at).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                </time>
                <span className={event.level === "error" ? "text-[#ff6b85]" : event.level === "warning" ? "text-[#ff9cad]" : "text-zinc-300"}>
                  {event.message}
                </span>
              </li>
            )) : (
              <li className="text-[11px] text-zinc-500">Belum ada activity dari worker.</li>
            )}
            <li ref={activityEndRef} aria-hidden="true" className="h-px" />
          </ol>
        </section>

        <div className="mt-4 flex justify-end gap-2">
          {isTerminal ? (
            <button onClick={onClose} className="h-9 rounded-lg border border-white/10 px-4 text-xs text-zinc-200 hover:bg-white/5">Tutup</button>
          ) : (
            <button
              onClick={onCancel}
              disabled={cancelPending || cancelRequested}
              className="h-9 rounded-lg border border-[#ff2d55]/30 bg-[#ff2d55]/10 px-4 text-xs font-semibold text-[#ffb0bd] hover:bg-[#ff2d55]/20 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {cancelPending ? "Mengirim perintah stop..." : cancelRequested ? "Menunggu worker berhenti..." : "Stop pemrosesan"}
            </button>
          )}
        </div>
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

function SelectControl({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: (string | { value: string; label: string })[] }) {
  return <label className="block text-[10px] text-zinc-500">{label}<select value={value} onChange={(e) => onChange(e.target.value)} className="mt-1 h-9 w-full rounded-md border border-white/10 bg-[#17181c] px-2 text-xs text-zinc-200 outline-none">{options.map((option) => {
    const optionValue = typeof option === "string" ? option : option.value;
    const optionLabel = typeof option === "string" ? option : option.label;
    return <option key={optionValue} value={optionValue}>{optionLabel}</option>;
  })}</select></label>;
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return <button type="button" onClick={() => onChange(!checked)} className="flex h-9 items-center justify-between rounded-md border border-white/10 px-2 text-[10px] text-zinc-400"><span>{label}</span><span className={`h-4 w-7 rounded-full p-0.5 transition ${checked ? "bg-[#ff2d55]" : "bg-zinc-700"}`}><span className={`block h-3 w-3 rounded-full bg-white transition ${checked ? "translate-x-3" : ""}`} /></span></button>;
}

function ActionButton({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick?: () => void }) {
  return <button onClick={onClick} className="h-8 rounded-md border border-white/[0.08] flex items-center justify-center gap-1 text-[9px] text-zinc-400 hover:bg-white/5">{icon}{label}</button>;
}
