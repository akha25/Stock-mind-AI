"use client";
import { MotionConfig } from "framer-motion";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactNode, useEffect, useState } from "react";
import { useUI } from "@/lib/store";

export function Providers({ children }: { children: ReactNode }) {
  const [qc] = useState(() => new QueryClient({
    defaultOptions: { queries: { staleTime: 20_000, refetchOnWindowFocus: false, retry: 1 } },
  }));
  const theme = useUI((s) => s.theme);
  const reduced = useUI((s) => s.reducedMotion);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.classList.toggle("reduce-motion", reduced);
  }, [theme, reduced]);
  return (
    <QueryClientProvider client={qc}>
      <MotionConfig reducedMotion={reduced ? "always" : "user"}>{children}</MotionConfig>
    </QueryClientProvider>
  );
}
