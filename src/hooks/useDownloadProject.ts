"use client";

export function useDownloadProject() {
  return async () => {
    const response = await fetch("/api/project/export");
    if (!response.ok) throw new Error("Gagal menyiapkan ZIP");
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "klipper-source.zip";
    anchor.click();
    URL.revokeObjectURL(url);
  };
}
