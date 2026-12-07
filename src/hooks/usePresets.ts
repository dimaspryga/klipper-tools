"use client";

import { useQuery } from "@tanstack/react-query";

export type Preset = { id: string; name: string; description: string };

export function usePresets() {
  return useQuery({
    queryKey: ["presets"],
    queryFn: async () => ({
      subtitle: [
        { id: "hormozi", name: "Hormozi Viral Bold", description: "Kata kunci kuning, pop-bounce" },
        { id: "neon", name: "Neon Gaming Glow", description: "Glow biru-pink, kata aktif terang" },
        { id: "podcast", name: "Clean Podcast Box", description: "Box subtitle bersih, minim ornament" },
        { id: "minimal", name: "Minimalist Aesthetic", description: "Tipografi ringkas dan elegan" },
      ] as Preset[],
      effect: [
        { id: "viral-punch", name: "Viral Punch", description: "Zoom punch + whip pan" },
        { id: "clean-social", name: "Clean Social", description: "Crossfade lembut" },
        { id: "glitch-energy", name: "Glitch Energy", description: "Glitch transition + SFX" },
      ] as Preset[],
    }),
  });
}
