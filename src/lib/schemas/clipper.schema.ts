import { z } from "zod";

export const youtubeUrlSchema = z
  .string()
  .trim()
  .min(1, "Masukkan URL YouTube")
  .refine((value) => {
    try {
      const url = new URL(value);
      return (
        ["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"].includes(url.hostname) &&
        extractYouTubeId(value) !== null
      );
    } catch {
      return false;
    }
  }, "URL YouTube tidak valid");

export function extractYouTubeId(value: string): string | null {
  try {
    const url = new URL(value);
    if (url.hostname === "youtu.be") return url.pathname.slice(1).split("/")[0] || null;
    if (url.pathname === "/watch") return url.searchParams.get("v");
    const match = url.pathname.match(/^\/(?:embed|shorts|live)\/([^/?]+)/);
    return match?.[1] ?? null;
  } catch {
    return null;
  }
}

export const loginSchema = z.object({
  email: z.string().trim().email("Email tidak valid"),
  password: z.string().min(6, "Password minimal 6 karakter"),
});

export const aspectRatioSchema = z.enum(["9:16", "1:1", "16:9"]);

export const clipSettingsSchema = z.object({
  targetCount: z.number().int().min(1).max(5),
  durationRange: z.enum(["15-30s", "30-60s", "60-90s"]),
  aspectRatio: aspectRatioSchema,
  punchZoom: z.boolean(),
  visualStyle: z.enum(["clean", "vibrant", "none"]).default("vibrant"),
  subtitleEnabled: z.boolean().default(true),
  subtitleLanguage: z.enum(["auto", "id", "en"]).default("auto"),
  subtitlePosition: z.enum(["top", "center", "bottom"]).default("bottom"),
  transitionEffect: z.enum(["none", "fire", "shadow"]).default("shadow"),
  transitionPlacement: z.enum(["clip_edges", "scene_cuts", "both"]).default("clip_edges"),
});

export type ClipSettings = z.infer<typeof clipSettingsSchema>;
export type AspectRatio = z.infer<typeof aspectRatioSchema>;
