"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useReducedMotion } from "framer-motion";
import { get } from "./api";
import { useUI } from "./store";

export type Me = { id: string; email: string; role: "user" | "admin"; profile: any; preferences: any };

export function useMe() {
  return useQuery<Me>({ queryKey: ["me"], queryFn: () => get("/auth/me"), staleTime: 60_000, retry: false });
}

export function useQuote(symbol?: string, refetchMs = 30_000) {
  return useQuery({
    queryKey: ["quote", symbol],
    queryFn: () => get(`/stocks/${encodeURIComponent(symbol!)}/quote`),
    enabled: !!symbol,
    refetchInterval: refetchMs,
    retry: false,
  });
}

export function useMotionOK(): boolean {
  const os = useReducedMotion();
  const app = useUI((s) => s.reducedMotion);
  return !(os || app);
}

export function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

export { useMutation, useQuery, useQueryClient };
