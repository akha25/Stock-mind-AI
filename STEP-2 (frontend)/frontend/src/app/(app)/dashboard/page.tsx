"use client";
import { closestCenter, DndContext, DragEndEvent, KeyboardSensor, PointerSensor, TouchSensor, useSensor, useSensors } from "@dnd-kit/core";
import { arrayMove, rectSortingStrategy, SortableContext, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import clsx from "clsx";
import { GripVertical } from "lucide-react";
import Link from "next/link";
import { ComponentType, ReactNode, useEffect, useState } from "react";
import { get, patch } from "@/lib/api";
import { ago, money, pct, tone } from "@/lib/format";
import { useMe, useQuery, useQueryClient } from "@/lib/hooks";
import { useUI } from "@/lib/store";
import { Badge, Card, DataBadge, Empty, Skeleton, Tabs } from "@/components/ui";
import { PullToRefresh, QuoteLine, SymbolLink } from "@/components/widgets";

const WIDGETS: Record<string, { title: string; wide?: boolean }> = {
  indices: { title: "Markets", wide: true }, watchlist: { title: "Watchlist" }, movers: { title: "Top movers" },
  predictions: { title: "Model forecasts" }, news: { title: "Latest news" }, status: { title: "Market hours" },
};
const DEFAULT = ["indices", "watchlist", "movers", "predictions", "news", "status"];

function Sortable({ id, children }: { id: string; children: ReactNode }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <div ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }}
      className={clsx(WIDGETS[id]?.wide && "md:col-span-2 xl:col-span-3", isDragging && "z-20 opacity-90")}>
      <Card title={WIDGETS[id]?.title} expandable action={
        <button {...attributes} {...listeners} aria-label={`Move ${WIDGETS[id]?.title} widget`} className="cursor-grab touch-none rounded p-1 text-muted hover:bg-elevated active:cursor-grabbing">
          <GripVertical className="h-4 w-4" />
        </button>}>
        {children}
      </Card>
    </div>
  );
}

function Indices() {
  const { market, setMarket } = useUI();
  const { data, isLoading } = useQuery<any>({ queryKey: ["overview", market], queryFn: () => get(`/market/overview?market_code=${market}`), refetchInterval: 60_000 });
  return (
    <div className="space-y-3">
      <Tabs value={market} onChange={setMarket} tabs={[{ id: "IN", label: "India" }, { id: "US", label: "United States" }]} className="w-fit" />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        {isLoading && Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
        {data?.quotes?.map((q: any) => (
          <Link key={q.symbol} href={`/stocks/${encodeURIComponent(q.symbol)}`} className="rounded-xl border border-border bg-elevated/60 p-3 transition hover:border-accent/40">
            <div className="flex items-center justify-between text-xs font-semibold"><span>{q.symbol}</span>{q.data_type && <DataBadge type={q.data_type} provider={q.provider} asOf={q.as_of} />}</div>
            {q.error ? <p className="mt-2 text-xs text-muted">No provider data. Configure an API key with {market === "IN" ? "NSE/BSE" : "US"} coverage.</p> : (
              <><div className="num mt-2 text-lg font-semibold">{money(q.price, q.currency)}</div>
                <div className={clsx("num text-xs", tone(q.change_pct))}>{pct(q.change_pct)}</div></>)}
          </Link>
        ))}
      </div>
    </div>
  );
}

function WatchlistWidget() {
  const { data = [], isLoading } = useQuery<any[]>({ queryKey: ["watchlists"], queryFn: () => get("/watchlists") });
  const items = data[0]?.items ?? [];
  if (isLoading) return <Skeleton className="h-40" />;
  if (!items.length) return <Empty title="Your watchlist is empty"><Link href="/watchlists" className="text-accent">Add stocks</Link> to track them here.</Empty>;
  return (
    <ul className="divide-y divide-border/60">
      {items.slice(0, 8).map((i: any) => (
        <li key={i.id} className="flex items-center justify-between py-2">
          <div><SymbolLink s={i.symbol} ex={i.exchange} /><div className="text-xs text-muted">{i.name}</div></div>
          <QuoteLine compact q={i.price != null ? { price: +i.price, change_pct: i.change_pct != null ? +i.change_pct : null, currency: i.currency } : { error: "No price yet" }} />
        </li>
      ))}
    </ul>
  );
}

function Movers() {
  const [ex, setEx] = useState("NSE");
  const { data } = useQuery<any>({ queryKey: ["movers", ex], queryFn: () => get(`/market/movers?exchange=${ex}`) });
  return (
    <div className="space-y-3">
      <Tabs value={ex} onChange={setEx} tabs={[{ id: "NSE", label: "NSE" }, { id: "NASDAQ", label: "NASDAQ" }]} className="w-fit" />
      {data && data.count === 0 ? <Empty title="No fresh quotes">Movers are computed from quotes fetched in the last 24 hours.</Empty> : (
        <div className="grid grid-cols-2 gap-3 text-sm">
          {(["gainers", "losers"] as const).map((k) => (
            <div key={k}><div className="mb-1 text-xs font-semibold uppercase text-muted">{k}</div>
              {data?.[k]?.map((m: any) => (
                <div key={m.symbol} className="flex justify-between py-1"><SymbolLink s={m.symbol} /><span className={clsx("num", tone(+m.change_pct))}>{pct(+m.change_pct)}</span></div>))}
            </div>))}
        </div>)}
    </div>
  );
}

function Predictions() {
  const sym = "AAPL";
  const { data, error } = useQuery<any>({ queryKey: ["predictions", sym], queryFn: () => get(`/predictions/${sym}`), retry: false });
  if (error) return <Empty title="No trained models yet">{(error as Error).message}</Empty>;
  if (!data) return <Skeleton className="h-40" />;
  return (
    <div className="space-y-2">
      <div className="text-xs text-muted">{data.symbol} · ensemble model · 80% ranges</div>
      {data.horizons.map((h: any) => (
        <Link key={h.horizon_sessions} href={`/predictions?symbol=${data.symbol}`} className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-elevated">
          <span className="text-sm">{h.horizon_sessions} session{h.horizon_sessions > 1 && "s"}</span>
          <span className="num text-sm"><span className={tone(h.headline.expected_return_pct)}>{pct(h.headline.expected_return_pct)}</span>
            {!h.headline.validation.beats_random_walk_rmse && <Badge tone="warn" className="ml-2">≤ baseline</Badge>}</span>
        </Link>
      ))}
      <p className="text-[11px] text-muted">“≤ baseline” = did not beat a no-change forecast on unseen data.</p>
    </div>
  );
}

function News() {
  const { data } = useQuery<any>({ queryKey: ["news", "AAPL"], queryFn: () => get("/news/AAPL") });
  if (!data) return <Skeleton className="h-40" />;
  if (!data.articles.length) return <Empty title="No news stored yet">News appears once a news-capable provider (Finnhub or Alpha Vantage) key is configured.</Empty>;
  return (
    <ul className="space-y-3">{data.articles.slice(0, 5).map((a: any) => (
      <li key={a.id}><a href={a.url} target="_blank" rel="noreferrer noopener" className="text-sm font-medium hover:text-accent">{a.headline}</a>
        <div className="text-xs text-muted">{a.source} · {ago(a.published_at)}</div></li>))}</ul>
  );
}

function Status() {
  const { data = [] } = useQuery<any[]>({ queryKey: ["status"], queryFn: () => get("/market/status"), refetchInterval: 60_000 });
  return (
    <ul className="space-y-2">{data.map((s) => (
      <li key={s.exchange} className="flex items-center justify-between text-sm"><span>{s.exchange}</span>
        <span className="flex items-center gap-2 text-xs text-muted">{s.is_open ? "closes" : "opens"} {new Date(s.next_change).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}
          <Badge tone={s.is_open ? "up" : "neutral"}>{s.is_open ? "Open" : "Closed"}</Badge></span></li>))}
      <li className="text-[11px] text-muted">Regular sessions only; exchange holidays are reflected when the data provider reports them.</li></ul>
  );
}

const RENDER: Record<string, ComponentType> = { indices: Indices, watchlist: WatchlistWidget, movers: Movers, predictions: Predictions, news: News, status: Status };

export default function Dashboard() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const [order, setOrder] = useState<string[]>(DEFAULT);
  useEffect(() => {
    const saved: string[] | undefined = me?.preferences?.dashboard_layout;
    if (saved?.length) setOrder([...saved.filter((s) => RENDER[s]), ...DEFAULT.filter((d) => !saved.includes(d))]);
  }, [me]);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 6 } }), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const onDragEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const next = arrayMove(order, order.indexOf(String(e.active.id)), order.indexOf(String(e.over.id)));
    setOrder(next);
    patch("/auth/me/preferences", { dashboard_layout: next }).then(() => qc.invalidateQueries({ queryKey: ["me"] }));
  };
  return (
    <PullToRefresh onRefresh={() => qc.invalidateQueries()}>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div><h1 className="text-2xl font-bold tracking-tight">Hello{me?.profile?.display_name ? `, ${me.profile.display_name}` : ""}</h1>
          <p className="text-sm text-muted">Drag the handles to arrange your dashboard. Layout is saved to your account.</p></div>
      </div>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={order} strategy={rectSortingStrategy}>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {order.map((id) => { const W = RENDER[id]; return <Sortable key={id} id={id}><W /></Sortable>; })}
          </div>
        </SortableContext>
      </DndContext>
    </PullToRefresh>
  );
}
