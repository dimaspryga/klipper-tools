"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import type { ClipSettings } from "@/lib/schemas/clipper.schema";

type WorkspaceContextValue = {
  youtubeUrl: string;
  setYoutubeUrl: (value: string) => void;
  settings: ClipSettings;
  setSettings: (value: ClipSettings) => void;
  activeJobId: string | null;
  setActiveJobId: (value: string | null) => void;
};

const defaultSettings: ClipSettings = {
  targetCount: 3,
  durationRange: "30-60s",
  aspectRatio: "9:16",
  punchZoom: true,
  visualStyle: "vibrant",
  subtitleEnabled: true,
  subtitleLanguage: "auto",
  subtitlePosition: "bottom",
  transitionEffect: "shadow",
  transitionPlacement: "clip_edges",
};

const Context = createContext<WorkspaceContextValue | null>(null);

export function ClipperWorkspaceProvider({ children }: { children: ReactNode }) {
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [settings, setSettings] = useState(defaultSettings);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  return (
    <Context.Provider value={{ youtubeUrl, setYoutubeUrl, settings, setSettings, activeJobId, setActiveJobId }}>
      {children}
    </Context.Provider>
  );
}

export function useClipperWorkspace() {
  const value = useContext(Context);
  if (!value) throw new Error("useClipperWorkspace must be used within ClipperWorkspaceProvider");
  return value;
}
