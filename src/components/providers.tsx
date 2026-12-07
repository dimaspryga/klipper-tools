"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { AuthProvider } from "@/context/AuthContext";
import { ClipperWorkspaceProvider } from "@/context/ClipperWorkspaceContext";
import { Toaster } from "sonner";

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(() => new QueryClient({ defaultOptions: { queries: { staleTime: 10_000, refetchOnWindowFocus: false } } }));
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ClipperWorkspaceProvider>
          {children}
          <Toaster theme="dark" position="bottom-right" richColors />
        </ClipperWorkspaceProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
