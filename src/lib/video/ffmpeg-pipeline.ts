import type { AspectRatio, ClipSettings } from "@/lib/schemas/clipper.schema";

export type RenderSegment = { start: number; end: number; subtitleId?: string };

export function cropDimensions(aspectRatio: AspectRatio) {
  if (aspectRatio === "9:16") return { width: 1080, height: 1920 };
  if (aspectRatio === "1:1") return { width: 1080, height: 1080 };
  return { width: 1920, height: 1080 };
}

export function buildFfmpegCommand(input: string, output: string, segment: RenderSegment, settings: ClipSettings, assPath?: string) {
  const { width, height } = cropDimensions(settings.aspectRatio);
  const duration = Math.max(0, segment.end - segment.start);
  const crop = `crop=ih*${width / height}:ih:(iw-ih*${width / height})/2:0`;
  const scale = `scale=${width}:${height}:force_original_aspect_ratio=increase`;
  const zoom = settings.punchZoom ? ",zoompan=z='min(zoom+0.0012,1.18)':d=25:s=720x1280" : "";
  const subtitle = assPath ? `,ass=${assPath}` : "";
  const args = [
    "-ss", String(segment.start),
    "-i", input,
    "-t", String(duration),
    "-vf", `${crop},${scale}${zoom}${subtitle}`,
    "-af", settings.sfx ? "amix=inputs=1:duration=first:dropout_transition=2" : "anull",
    "-c:v", "libx264",
    "-preset", "medium",
    "-crf", "20",
    "-c:a", "aac",
    "-b:a", "192k",
    "-y",
    output,
  ];
  return args;
}
