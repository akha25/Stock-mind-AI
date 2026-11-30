"use client";
import clsx from "clsx";
import { Bell, Bot, LineChart as LineIcon, Wallet } from "lucide-react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { LineChart, Overlay, PriceChart } from "@/components/charts";
import { Badge, Button, Card, DataBadge, Empty, ErrorNote, Skeleton, Stat, Tabs } from "@/components/ui";
import { AddToWatchlist, AlertModal, TradeModal } from "@/components/widgets";
import { get } from "@/lib/api";
import { ago, compact, money, num, pct, tone } from "@/lib/format";
import { useQuery } from "@/lib/hooks";
import { useLiveQuote } from "@/lib/live";

const INTERVALS = [["1min", "1m"], ["5min", "5m"], ["15min", "15m"], ["1h", "1H"], ["1day", "1D"], ["1week", "1W"], ["1month", "1M"]] as const;
const OVERLAYS = { sma_20: "#f59e0b", sma_50: "#a855f7", sma_200: "#06b6d4", ema_12: "#84cc16", bb: "#64748b", vwap: "#ec4899" } as const;
type OvKey = keyof typeof OVERLAYS;

function StockPage() {
  const { symbol: raw } = useParams<{ symbol: string }>();
  const symbol = decodeURIComponent(raw).toUpperCase();
  const exchange = useSearchParams().get("exchange") || undefined;
  const exq = exchange ? `exchange=${exchange}&` : "";
  const [interval, setInterval] = useState<string>("1day");
  const [ov, setOv] = useState<Record<OvKey, boolean>>({ sma_20: true, sma_50: true, sma_200: false, ema_12: false, bb: false, vwap: false });
  const [tab, setTab] = useState<"technicals" | "news" | "about">("technicals");
  const [trade, setTrade] = useState(false);
  const [alert, setAlert] = useState(false);

  const detail = useQuery<any>({ queryKey: ["stock", symbol, exchange], queryFn: () => get(`/stocks/${encodeURIComponent(symbol)}?${exq}`) });
  const quote = useQuery<any>({ queryKey: ["quote", symbol, exchange], queryFn: () => get(`/stocks/${encodeURIComponent(symbol)}/quote?${exq}`), refetchInterval: 20_000, retry: false });
  const live = useLiveQuote(symbol);
  const q = live || quote.data || (detail.data?.quote?.error ? null : detail.data?.quote);
  const bars = useQuery<any>({ queryKey: ["bars", symbol, interval, exchange], queryFn: () => get(`/stocks/${encodeURIComponent(symbol)}/bars?${exq}interval=${interval}&limit=${interval === "1day" ? 800 : 500}`),
    placeholderData: (prev: any) => prev, retry: false });
  const ta = useQuery<any>({ queryKey: ["ta", symbol, interval], queryFn: () => get(`/technical-analysis/${encodeURIComponent(symbol)}?interval=${interval}`), retry: false, enabled: !!bars.data });
  const news = useQuery<any>({ queryKey: ["news", symbol], queryFn: () => get(`/news/${encodeURIComponent(symbol)}`), enabled: tab === "news" });

  const overlays: Overlay[] = useMemo(() => {
    const s = ta.data?.series;
    if (!s) return [];
    const out: Overlay[] = [];
    (["sma_20", "sma_50", "sma_200", "ema_12"] as const).forEach((k) => ov[k] && s[k] && out.push({ id: k, data: s[k], color: OVERLAYS[k] }));
    if (ov.bb) out.push({ id: "bb_u", data: s.bb_upper, color: OVERLAYS.bb, dashed: true }, { id: "bb_l", data: s.bb_lower, color: OVERLAYS.bb, dashed: true });
    if (ov.vwap && s.vwap) out.push({ id: "vwap", data: s.vwap, color: OVERLAYS.vwap });
    return out;
  }, [ta.data, ov]);

  const d = detail.data;
  const isIndex = d?.instrument_type === "index";
  const cur = d?.currency;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight">{symbol}</h1>
            {d && <Badge>{d.exchange}</Badge>}
            {d?.market_status && <Badge tone={d.market_status.is_open ? "up" : "neutral"}>{d.market_status.is_open ? "Market open" : "Market closed"}</Badge>}
          </div>
          <p className="text-sm text-muted">{d?.name}{d?.sector && ` · ${d.sector}`}</p>
          {q && !q.error ? (
            <div className="mt-2 flex flex-wrap items-baseline gap-3">
              <span className="num text-3xl font-bold">{money(q.price, cur)}</span>
              <span className={clsx("num text-lg font-medium", tone(q.change))}>{q.change != null && (q.change > 0 ? "+" : "")}{num(q.change)} ({pct(q.change_pct)})</span>
              <DataBadge type={q.data_type} provider={q.provider} asOf={q.as_of} />
              {q.stale && <Badge tone="warn">Stale price — not current</Badge>}
            </div>
          ) : quote.isError ? <div className="mt-2 max-w-xl"><ErrorNote error={quote.error} /></div> : <Skeleton className="mt-2 h-9 w-56" />}
        </div>
        <div className="flex flex-wrap gap-2">
          <AddToWatchlist symbol={symbol} exchange={exchange} />
          <Button variant="secondary" size="sm" onClick={() => setAlert(true)}><Bell className="h-4 w-4" /> Alert</Button>
          {!isIndex && <Button size="sm" onClick={() => setTrade(true)}><Wallet className="h-4 w-4" /> Trade</Button>}
        </div>
      </div>

      {q && !q.error && (
        <div className="glass grid grid-cols-2 gap-4 rounded-2xl p-4 sm:grid-cols-4 lg:grid-cols-6">
          <Stat label="Open" value={money(q.open, cur)} />
          <Stat label="Day high" value={money(q.day_high, cur)} />
          <Stat label="Day low" value={money(q.day_low, cur)} />
          <Stat label="Prev close" value={money(q.prev_close, cur)} />
          <Stat label="Volume" value={compact(q.volume)} />
          <Stat label="52W range" value={<span className="text-sm">{num(q.week52_low)} – {num(q.week52_high)}</span>} />
          <Stat label="Market cap" value={d?.market_cap ? compact(+d.market_cap, cur) : "—"} />
          <Stat label="Sector" value={<span className="text-sm">{d?.sector || "—"}</span>} />
          <Stat label="Status" value={<span className="text-sm">{d?.market_status?.is_open ? "Trading" : "Closed"}</span>} />
          <Stat label="Updated" value={<span className="text-sm">{ago(q.as_of)}</span>} />
        </div>
      )}

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <Tabs value={interval} onChange={setInterval} tabs={INTERVALS.map(([id, label]) => ({ id, label }))} />
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(OVERLAYS) as OvKey[]).map((k) => (
              <button key={k} onClick={() => setOv({ ...ov, [k]: !ov[k] })} aria-pressed={ov[k]}
                className={clsx("rounded-full border px-2.5 py-1 text-xs font-medium transition", ov[k] ? "border-transparent text-white" : "border-border text-muted hover:text-fg")}
                style={ov[k] ? { background: OVERLAYS[k] } : undefined}>{k.replace("_", " ").toUpperCase()}</button>
            ))}
          </div>
        </div>
        {bars.isError && !bars.data ? <Empty title="No chart data" icon={<LineIcon className="h-8 w-8" />}>{(bars.error as Error).message}</Empty> : (
          <PriceChart bars={bars.data?.bars ?? []} overlays={overlays} loading={bars.isFetching} livePrice={interval === "1day" ? q?.price : null} />
        )}
        {bars.data && <p className="mt-2 text-[11px] text-muted">{bars.data.bars.length} {interval} bars · {bars.data.provider} · historical data. Scroll to zoom, drag to pan.</p>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Tabs value={tab} onChange={setTab} tabs={[{ id: "technicals", label: "Technicals" }, { id: "news", label: "News" }, { id: "about", label: "About" }]} className="w-fit" />
          {tab === "technicals" && (ta.data ? (
            <div className="space-y-4">
              <Card title="RSI (14)" expandable><LineChart height={160} bands={[30, 70]} series={[{ id: "rsi", data: ta.data.series.rsi_14, color: "#a855f7" }]} /></Card>
              <Card title="MACD (12, 26, 9)" expandable defaultOpen={false}><LineChart height={160} series={[{ id: "macd", data: ta.data.series.macd, color: "#3b82f6" }, { id: "sig", data: ta.data.series.macd_signal, color: "#f59e0b" }]} /></Card>
              <Card title="What the indicators say" subtitle={ta.data.disclaimer}>
                <ul className="space-y-2">{ta.data.signals.map((s: any) => (
                  <li key={s.indicator} className="flex gap-3 text-sm">
                    <Badge tone={s.stance === "bullish" ? "up" : s.stance === "bearish" ? "down" : s.stance === "caution" ? "warn" : "neutral"} className="mt-0.5 shrink-0">{s.indicator}</Badge>
                    <span className="text-muted">{s.explanation}</span></li>))}</ul>
              </Card>
            </div>) : ta.isError ? <ErrorNote error={ta.error} /> : <Skeleton className="h-60" />)}
          {tab === "news" && (
            <Card title="Company news" subtitle="Sentiment: provider score where supplied, otherwise a transparent keyword lexicon">
              {!news.data ? <Skeleton className="h-40" /> : news.data.articles.length === 0 ? <Empty title="No stored news">News is fetched hourly for watched stocks when a Finnhub or Alpha Vantage key is configured.</Empty> : (
                <ul className="space-y-3">{news.data.articles.map((a: any) => (
                  <li key={a.id} className="border-b border-border/50 pb-3 last:border-0">
                    <a href={a.url} target="_blank" rel="noreferrer noopener" className="font-medium hover:text-accent">{a.headline}</a>
                    <div className="mt-1 flex items-center gap-2 text-xs text-muted">{a.source} · {ago(a.published_at)}
                      <Badge tone={a.sentiment_label?.includes("bull") ? "up" : a.sentiment_label?.includes("bear") ? "down" : "neutral"}>{a.sentiment_label?.replace("_", " ")}</Badge></div></li>))}</ul>)}
            </Card>)}
          {tab === "about" && (
            <Card title={d?.name}>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                {[["Exchange", d?.exchange_name], ["ISIN", d?.isin], ["Sector", d?.sector], ["Industry", d?.industry], ["Currency", d?.currency]].map(([k, v]) => (
                  <div key={k}><dt className="text-xs text-muted">{k}</dt><dd>{v || "—"}</dd></div>))}
              </dl>
              {!Object.keys(d?.fundamentals || {}).length && <p className="mt-3 text-xs text-muted">Fundamentals (P/E, P/B, ROE, growth) appear once a fundamentals data provider is configured.</p>}
            </Card>)}
        </div>
        <div className="space-y-4">
          {ta.data && (
            <Card title="Levels & volume">
              <div className="space-y-3 text-sm">
                <div><div className="text-xs text-muted">Resistance</div>{ta.data.support_resistance.resistance.map((r: any) => <div key={r.level} className="num text-down">{num(r.level)} <span className="text-xs text-muted">({r.touches} touch)</span></div>)}{!ta.data.support_resistance.resistance.length && "—"}</div>
                <div><div className="text-xs text-muted">Support</div>{ta.data.support_resistance.support.map((r: any) => <div key={r.level} className="num text-up">{num(r.level)} <span className="text-xs text-muted">({r.touches} touch)</span></div>)}{!ta.data.support_resistance.support.length && "—"}</div>
                <div className="grid grid-cols-2 gap-2"><Stat label="Rel. volume" value={`${ta.data.volume_analysis.relative_volume ?? "—"}×`} /><Stat label="Up/Down vol (20d)" value={ta.data.volume_analysis.up_down_volume_ratio_20 ?? "—"} /></div>
              </div>
            </Card>)}
          <Card title="Go deeper">
            <div className="grid gap-2">
              <Link href={`/predictions?symbol=${symbol}`}><Button variant="secondary" className="w-full justify-start"><LineIcon className="h-4 w-4" /> Model forecasts & track record</Button></Link>
              <Link href={`/assistant?symbol=${symbol}`}><Button variant="secondary" className="w-full justify-start"><Bot className="h-4 w-4" /> Ask the AI assistant</Button></Link>
              <Link href={`/backtesting?symbol=${symbol}`}><Button variant="secondary" className="w-full justify-start"><LineIcon className="h-4 w-4" /> Backtest a strategy</Button></Link>
            </div>
          </Card>
        </div>
      </div>
      <TradeModal open={trade} onClose={() => setTrade(false)} symbol={symbol} exchange={exchange} />
      <AlertModal open={alert} onClose={() => setAlert(false)} symbol={symbol} />
    </div>
  );
}
export default function Page() { return <Suspense><StockPage /></Suspense>; }
