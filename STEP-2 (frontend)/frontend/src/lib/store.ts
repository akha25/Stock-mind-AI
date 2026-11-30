"use client";
import { create } from "zustand";
import { persist } from "zustand/middleware";

// Client-side UI state only. All user data (watchlists, portfolios, alerts, layout) lives in PostgreSQL.
type UIState = {
  theme: "dark" | "light";
  reducedMotion: boolean;
  market: "IN" | "US";
  mobileNavOpen: boolean;
  setTheme: (t: "dark" | "light") => void;
  setReducedMotion: (v: boolean) => void;
  setMarket: (m: "IN" | "US") => void;
  setMobileNavOpen: (v: boolean) => void;
};

export const useUI = create<UIState>()(
  persist(
    (set) => ({
      theme: "dark",
      reducedMotion: false,
      market: "IN",
      mobileNavOpen: false,
      setTheme: (theme) => set({ theme }),
      setReducedMotion: (reducedMotion) => set({ reducedMotion }),
      setMarket: (market) => set({ market }),
      setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),
    }),
    { name: "sm-ui", partialize: (s) => ({ theme: s.theme, reducedMotion: s.reducedMotion, market: s.market }) },
  ),
);
