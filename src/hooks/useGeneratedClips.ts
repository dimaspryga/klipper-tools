"use client";

import { useQuery } from "@tanstack/react-query";

export type GeneratedClip = {
  id: string;
  title: string;
  hook: string;
  duration: number;
  aspectRatio: "9:16" | "1:1" | "16:9";
  languageMode: string;
  viralScore: number;
  styleName: string;
  createdAt: string;
  favorite: boolean;
  url: string;
  srtId: string;
  srtEn: string;
  srtIdUrl?: string;
  srtEnUrl?: string;
};

export function useGeneratedClips() {
  return useQuery({
    queryKey: ["generated-clips"],
    queryFn: async () => {
      const response = await fetch("/api/clips");
      if (!response.ok) throw new Error((await response.json()).error ?? "Gagal memuat klip");
      return (await response.json()) as GeneratedClip[];
    },
  });
}
