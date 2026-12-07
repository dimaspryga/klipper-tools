"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ClipSettings } from "@/lib/schemas/clipper.schema";

export function useClipProcessor() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ url, settings }: { url: string; settings: ClipSettings }) => {
      const response = await fetch("/api/clips/process", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, settings }),
      });
      if (!response.ok) throw new Error((await response.json()).error ?? "Pemrosesan gagal");
      return (await response.json()) as { jobId: string; status: string };
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["generated-clips"] }),
  });
}
