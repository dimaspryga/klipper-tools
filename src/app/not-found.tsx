import Link from "next/link";

export default function NotFound() {
  return (
    <main className="min-h-screen grid place-items-center bg-[#090a0c]">
      <div className="text-center"><p className="text-5xl font-bold text-violet-500">404</p><p className="mt-2 text-sm text-zinc-400">Halaman tidak ditemukan</p><Link className="mt-4 inline-block rounded-lg bg-violet-500 px-4 py-2 text-sm" href="/dashboard">Kembali</Link></div>
    </main>
  );
}
