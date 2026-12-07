"use client";

import { useQuery } from "@tanstack/react-query";
import { extractYouTubeId, youtubeUrlSchema } from "@/lib/schemas/clipper.schema";

export type VideoMetadata = { id: string; title: string; channel: string; duration: number; thumbnail: string };

export function useVideoPreview(url: string) {
  const parsed = youtubeUrlSchema.safeParse(url);
  const id = parsed.success ? extractYouTubeId(url) : null;
  return useQuery({
    queryKey: ["youtube-preview", id],
    enabled: Boolean(id),
    queryFn: async () => {
      const response = await fetch(`/api/youtube/info?url=${encodeURIComponent(url)}`);
      if (!response.ok) throw new Error("Gagal mengambil metadata video");
      return (await response.json()) as VideoMetadata;
    },
  });
}
