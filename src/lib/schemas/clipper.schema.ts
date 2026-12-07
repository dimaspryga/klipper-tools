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

export const languageModeSchema = z.enum(["id_only", "id_primary_en_sub", "bilingual_stacked"]);
export const animationModeSchema = z.enum(["karaoke_highlight", "pop_bounce", "word_by_word", "typewriter"]);
export const transitionSchema = z.enum(["whip_pan", "crossfade", "glitch"]);
export const aspectRatioSchema = z.enum(["9:16", "1:1", "16:9"]);

export const clipSettingsSchema = z.object({
  targetCount: z.number().int().min(1).max(5),
  durationRange: z.enum(["15-30s", "30-60s", "60-90s"]),
  aspectRatio: aspectRatioSchema,
  languageMode: languageModeSchema,
  subtitlePresetId: z.string().min(1),
  animationMode: animationModeSchema,
  autoEmoji: z.boolean(),
  keywordHighlight: z.boolean(),
  effectPresetId: z.string().min(1),
  punchZoom: z.boolean(),
  transition: transitionSchema,
  sfx: z.boolean(),
});

export type ClipSettings = z.infer<typeof clipSettingsSchema>;
export type LanguageMode = z.infer<typeof languageModeSchema>;
export type AspectRatio = z.infer<typeof aspectRatioSchema>;
