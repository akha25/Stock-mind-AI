"use client";
import { AnimatePresence, motion } from "framer-motion";
import type { IChartApi, ISeriesApi, Time, UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef } from "react";
import { useUI } from "@/lib/store";

export type Bar = { time: number; open: number; high: number; low: number; close: number; volume?: number | null };
export type Pt = { time: number; value: number };
export type Overlay = { id: string; data: Pt[]; color: string; width?: number; dashed?: boolean };

function themeColors() {
  const css = getComputedStyle(document.documentElement);
  const c = (n: string, a = 1) => `rgba(${css.getPropertyValue(`--${n}`).trim().split(" ").join(",")},${a})`;
  return { text: c("muted"), grid: c("border", 0.35), border: c("border"), up: c("up"), down: c("down"), accent: c("accent"), bg: "transparent" };
}

function baseOptions(height: number) {
  const t = themeColors();
  return {
    height,
    layout: { background: { color: t.bg }, textColor: t.text, fontFamily: "Inter, system-ui, sans-serif" },
    grid: { vertLines: { color: t.grid }, horzLines: { color: t.grid } },
    rightPriceScale: { borderColor: t.border },
    timeScale: { borderColor: t.border, timeVisible: true, secondsVisible: false },
    crosshair: { mode: 1 },
    handleScroll: true,
    handleScale: true,
  } as const;
}

/** Candlestick + volume chart. Interval changes call setData (no chart teardown); live ticks call update(). */
export function PriceChart({ bars, overlays = [], height = 420, loading, livePrice }: {
  bars: Bar[]; overlays?: Overlay[]; height?: number; loading?: boolean; livePrice?: number | null;
}) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const candle = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const vol = useRef<ISeriesApi<"Histogram"> | null>(null);
  const lines = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  const theme = useUI((s) => s.theme);
  const lastKey = useRef<string>("");

  useEffect(() => {
    let disposed = false;
    const lineMap = lines.current;
    import("lightweight-charts").then(({ createChart }) => {
      if (disposed || !el.current) return;
      const t = themeColors();
      const c = createChart(el.current, { ...baseOptions(height), width: el.current.clientWidth });
      candle.current = c.addCandlestickSeries({ upColor: t.up, downColor: t.down, borderVisible: false, wickUpColor: t.up, wickDownColor: t.down });
      vol.current = c.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: t.accent });
      c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      chart.current = c;
      const ro = new ResizeObserver(() => el.current && c.applyOptions({ width: el.current.clientWidth }));
      ro.observe(el.current);
      (c as any)._ro = ro;
      lastKey.current = "";
      apply();
    });
    return () => {
      disposed = true;
      (chart.current as any)?._ro?.disconnect();
      chart.current?.remove();
      chart.current = null;
      lineMap.clear();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [height, theme]);

  function apply() {
    const c = chart.current;
    if (!c || !candle.current || !vol.current) return;
    const t = themeColors();
    const key = bars.length ? `${bars[0].time}-${bars.length}` : "";
    candle.current.setData(bars.map((b) => ({ time: b.time as UTCTimestamp, open: b.open, high: b.high, low: b.low, close: b.close })));
    vol.current.setData(bars.map((b) => ({ time: b.time as UTCTimestamp, value: b.volume ?? 0,
      color: b.close >= b.open ? t.up.replace(/[\d.]+\)$/, "0.35)") : t.down.replace(/[\d.]+\)$/, "0.35)") })));
    const ids = new Set(overlays.map((o) => o.id));
    for (const [id, s] of lines.current) if (!ids.has(id)) { c.removeSeries(s); lines.current.delete(id); }
    for (const o of overlays) {
      let s = lines.current.get(o.id);
      if (!s) {
        s = c.addLineSeries({ color: o.color, lineWidth: (o.width ?? 1) as any, lineStyle: o.dashed ? 2 : 0, priceLineVisible: false, lastValueVisible: false });
        lines.current.set(o.id, s);
      }
      s.setData(o.data.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    }
    if (key !== lastKey.current) { c.timeScale().fitContent(); lastKey.current = key; }
  }

  useEffect(apply, [bars, overlays]);

  useEffect(() => {
    if (!livePrice || !candle.current || !bars.length) return;
    const last = bars[bars.length - 1];
    candle.current.update({ time: last.time as Time, open: last.open, high: Math.max(last.high, livePrice), low: Math.min(last.low, livePrice), close: livePrice });
  }, [livePrice, bars]);

  return (
    <div className="relative" style={{ height }}>
      <div ref={el} className="absolute inset-0" data-testid="price-chart" />
      <AnimatePresence>
        {loading && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="absolute inset-0 flex items-center justify-center rounded-xl bg-surface/60 backdrop-blur-[2px]">
            <div className="h-1 w-40 overflow-hidden rounded-full bg-elevated"><motion.div className="h-full w-1/3 rounded-full bg-accent"
              animate={{ x: ["-100%", "300%"] }} transition={{ repeat: Infinity, duration: 1.1, ease: "easeInOut" }} /></div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/** Simple line/area chart (equity curves, RSI, MACD). */
export function LineChart({ series, height = 220, bands }: { series: { id: string; data: Pt[]; color?: string; area?: boolean }[]; height?: number; bands?: number[] }) {
  const el = useRef<HTMLDivElement>(null);
  const theme = useUI((s) => s.theme);
  useEffect(() => {
    let c: IChartApi | null = null;
    let ro: ResizeObserver | null = null;
    let disposed = false;
    import("lightweight-charts").then(({ createChart }) => {
      if (disposed || !el.current) return;
      const t = themeColors();
      c = createChart(el.current, { ...baseOptions(height), width: el.current.clientWidth });
      for (const s of series) {
        const color = s.color || t.accent;
        const ser = s.area
          ? c.addAreaSeries({ lineColor: color, topColor: color.replace(/[\d.]+\)$/, "0.25)").replace("rgb(", "rgba("), bottomColor: "rgba(0,0,0,0)", lineWidth: 2, priceLineVisible: false })
          : c.addLineSeries({ color, lineWidth: 2, priceLineVisible: false });
        ser.setData(s.data.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
        bands?.forEach((b) => ser.createPriceLine({ price: b, color: t.border, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "" }));
      }
      c.timeScale().fitContent();
      ro = new ResizeObserver(() => el.current && c?.applyOptions({ width: el.current.clientWidth }));
      ro.observe(el.current);
    });
    return () => { disposed = true; ro?.disconnect(); c?.remove(); };
  }, [series, height, theme, bands]);
  return <div ref={el} style={{ height }} />;
}

/** Donut chart for allocations (SVG, no dependency). */
export function Donut({ data, size = 160 }: { data: { name: string; value: number }[]; size?: number }) {
  const total = data.reduce((a, b) => a + Math.max(0, b.value), 0) || 1;
  const palette = ["#3b82f6", "#10b981", "#f59e0b", "#a855f7", "#ef4444", "#06b6d4", "#84cc16", "#ec4899", "#64748b"];
  const r = size / 2 - 12;
  const C = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div className="flex flex-wrap items-center gap-4">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Allocation chart">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(var(--elevated))" strokeWidth="18" />
        {data.map((d, i) => {
          const frac = Math.max(0, d.value) / total;
          const el = <motion.circle key={d.name} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={palette[i % palette.length]} strokeWidth="18"
            strokeDasharray={`${frac * C} ${C}`} strokeDashoffset={-acc * C} transform={`rotate(-90 ${size / 2} ${size / 2})`}
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.05 }} />;
          acc += frac;
          return el;
        })}
      </svg>
      <ul className="space-y-1 text-xs">
        {data.map((d, i) => (
          <li key={d.name} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: palette[i % palette.length] }} />
            <span className="w-24 truncate">{d.name}</span>
            <span className="num text-muted">{((Math.max(0, d.value) / total) * 100).toFixed(1)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
