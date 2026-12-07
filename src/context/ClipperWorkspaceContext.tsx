"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import type { AspectRatio, ClipSettings, LanguageMode } from "@/lib/schemas/clipper.schema";

type WorkspaceContextValue = {
  youtubeUrl: string;
  setYoutubeUrl: (value: string) => void;
  languageMode: LanguageMode;
  setLanguageMode: (value: LanguageMode) => void;
  aspectRatio: AspectRatio;
  setAspectRatio: (value: AspectRatio) => void;
  settings: ClipSettings;
  setSettings: (value: ClipSettings) => void;
  activeJobId: string | null;
  setActiveJobId: (value: string | null) => void;
};

const defaultSettings: ClipSettings = {
  targetCount: 3,
  durationRange: "30-60s",
  aspectRatio: "9:16",
  languageMode: "id_primary_en_sub",
  subtitlePresetId: "hormozi",
  animationMode: "karaoke_highlight",
  autoEmoji: true,
  keywordHighlight: true,
  effectPresetId: "viral-punch",
  punchZoom: true,
  transition: "whip_pan",
  sfx: true,
};

const Context = createContext<WorkspaceContextValue | null>(null);

export function ClipperWorkspaceProvider({ children }: { children: ReactNode }) {
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [languageMode, setLanguageMode] = useState<LanguageMode>("id_primary_en_sub");
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("9:16");
  const [settings, setSettings] = useState(defaultSettings);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  return (
    <Context.Provider value={{ youtubeUrl, setYoutubeUrl, languageMode, setLanguageMode, aspectRatio, setAspectRatio, settings, setSettings, activeJobId, setActiveJobId }}>
      {children}
    </Context.Provider>
  );
}

export function useClipperWorkspace() {
  const value = useContext(Context);
  if (!value) throw new Error("useClipperWorkspace must be used within ClipperWorkspaceProvider");
  return value;
}
