"use client";
import { useEffect, useState } from "react";

/** Live quotes over WebSocket (NEXT_PUBLIC_WS_URL, e.g. wss://api.example.com/api/market/ws).
 *  Returns null when no socket is configured; callers fall back to REST polling. */
export function useLiveQuote(symbol?: string): any | null {
  const [q, setQ] = useState<any | null>(null);
  useEffect(() => {
    const url = process.env.NEXT_PUBLIC_WS_URL;
    if (!symbol || !url || typeof WebSocket === "undefined") return;
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout>;
    let closed = false;
    const connect = () => {
      ws = new WebSocket(url);
      ws.onopen = () => ws?.send(JSON.stringify({ subscribe: [symbol] }));
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);
        if (m.type === "quote" && m.data?.symbol === symbol.toUpperCase() && !m.data.error) setQ(m.data);
      };
      ws.onclose = () => { if (!closed) retry = setTimeout(connect, 5000); };
    };
    connect();
    return () => { closed = true; clearTimeout(retry); ws?.close(); };
  }, [symbol]);
  return q;
}
