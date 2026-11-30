"use client";
import clsx from "clsx";
import { ArrowDownUp, Save, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Card, Empty, ErrorNote, Field } from "@/components/ui";
import { SymbolLink } from "@/components/widgets";
import { del, get, post } from "@/lib/api";
import { compact, money, num, pct, tone } from "@/lib/format";
import { useInvalidate, useMutation, useQuery } from "@/lib/hooks";

const RANGES = [["price", "Price"], ["market_cap", "Market cap"], ["volume", "Volume"], ["change_pct", "Change %"], ["rsi", "RSI"], ["macd_hist", "MACD hist."],
  ["pe", "P/E"], ["pb", "P/B"], ["roe", "ROE %"], ["revenue_growth", "Revenue growth %"], ["profit_growth", "Profit growth %"], ["volatility", "Volatility % (ann.)"]] as const;
const SECTORS = ["Energy", "Financials", "Information Technology", "Health Care", "Consumer Staples", "Consumer Discretionary", "Industrials", "Materials", "Utilities", "Communication Services"];
const COLS = [["symbol", "Symbol"], ["price", "Price"], ["change_pct", "Chg %"], ["volume", "Volume"], ["rsi", "RSI"], ["volatility", "Vol %"], ["pe", "P/E"], ["market_cap", "Mkt cap"]] as const;

export default function Screener() {
  const [exchange, setExchange] = useState("NSE");
  const [sectors, setSectors] = useState<string[]>([]);
  const [ranges, setRanges] = useState<Record<string, { min?: string; max?: string }>>({});
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<{ by: string; dir: "asc" | "desc" }>({ by: "symbol", dir: "asc" });
  const [presetName, setPresetName] = useState("");
  const inv = useInvalidate();
  const query = () => ({
    exchange, sectors: sectors.length ? sectors : null, search: search || null, sort_by: sort.by, sort_dir: sort.dir,
    ...Object.fromEntries(Object.entries(ranges).map(([k, v]) => [k, { min: v.min === "" || v.min == null ? null : +v.min, max: v.max === "" || v.max == null ? null : +v.max }])),
  });
  const run = useMutation({ mutationFn: (q?: any) => post("/screener/run", q ?? query()) });
  const presets = useQuery<any[]>({ queryKey: ["presets"], queryFn: () => get("/screener/presets") });
  const save = useMutation({ mutationFn: () => post("/screener/presets", { name: presetName, query: query() }), onSuccess: () => { setPresetName(""); inv("presets"); } });
  const load = (p: any) => {
    const q = p.query;
    setExchange(q.exchange || "NSE"); setSectors(q.sectors || []); setSearch(q.search || "");
    setRanges(Object.fromEntries(RANGES.filter(([k]) => q[k]).map(([k]) => [k, { min: q[k].min ?? "", max: q[k].max ?? "" }])));
    run.mutate(q);
  };
  const sortBy = (by: string) => { const s = { by, dir: (sort.by === by && sort.dir === "asc" ? "desc" : "asc") as "asc" | "desc" }; setSort(s); run.mutate({ ...query(), sort_by: s.by, sort_dir: s.dir }); };
  const res: any = run.data;
  return (
    <div className="space-y-4">
      <div><h1 className="text-2xl font-bold tracking-tight">Stock screener</h1><p className="text-sm text-muted">Filter on the latest stored quotes, technicals, volatility and fundamentals.</p></div>
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <Card title="Filters" expandable>
          <div className="space-y-3">
            <Field label="Exchange"><select className="input" value={exchange} onChange={(e) => setExchange(e.target.value)}>{["NSE", "BSE", "NASDAQ", "NYSE"].map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="Search"><input className="input" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name or symbol" /></Field>
            <div><span className="label">Sectors</span><div className="flex flex-wrap gap-1.5">{SECTORS.map((s) => (
              <button key={s} onClick={() => setSectors(sectors.includes(s) ? sectors.filter((x) => x !== s) : [...sectors, s])} aria-pressed={sectors.includes(s)}
                className={clsx("rounded-full border px-2 py-0.5 text-[11px]", sectors.includes(s) ? "border-accent bg-accent/15 text-accent" : "border-border text-muted")}>{s}</button>))}</div></div>
            {RANGES.map(([k, l]) => (
              <div key={k}><span className="label">{l}</span><div className="grid grid-cols-2 gap-2">
                <input className="input num" type="number" step="any" placeholder="Min" aria-label={`${l} min`} value={ranges[k]?.min ?? ""} onChange={(e) => setRanges({ ...ranges, [k]: { ...ranges[k], min: e.target.value } })} />
                <input className="input num" type="number" step="any" placeholder="Max" aria-label={`${l} max`} value={ranges[k]?.max ?? ""} onChange={(e) => setRanges({ ...ranges, [k]: { ...ranges[k], max: e.target.value } })} /></div></div>))}
            <div className="flex gap-2"><Button className="flex-1" loading={run.isPending} onClick={() => run.mutate(undefined)}>Run screen</Button>
              <Button variant="ghost" onClick={() => { setRanges({}); setSectors([]); setSearch(""); }}>Reset</Button></div>
            <div className="border-t border-border pt-3"><span className="label">Save as preset</span><div className="flex gap-2">
              <input className="input" value={presetName} onChange={(e) => setPresetName(e.target.value)} placeholder="Preset name" />
              <Button variant="secondary" disabled={!presetName} loading={save.isPending} onClick={() => save.mutate()} aria-label="Save preset"><Save className="h-4 w-4" /></Button></div></div>
            {!!presets.data?.length && <ul className="space-y-1">{presets.data.map((p) => (
              <li key={p.name} className="flex items-center justify-between rounded-lg px-2 py-1 hover:bg-elevated"><button className="text-sm text-accent" onClick={() => load(p)}>{p.name}</button>
                <button aria-label={`Delete preset ${p.name}`} className="text-muted hover:text-down" onClick={async () => { await del(`/screener/presets/${encodeURIComponent(p.name)}`); inv("presets"); }}><Trash2 className="h-3.5 w-3.5" /></button></li>))}</ul>}
          </div>
        </Card>
        <Card title={res ? `${res.count} matches` : "Results"}>
          <ErrorNote error={run.error} />
          {res?.notes?.map((n: string) => <p key={n} className="mb-2 rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{n}</p>)}
          {!res ? <Empty title="Set filters and run the screen" /> : res.count === 0 ? <Empty title="No stocks match">Stocks need stored quotes/indicators; open a stock or add it to a watchlist to populate data.</Empty> : (
            <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-sm">
              <thead><tr className="border-b border-border">{COLS.map(([k, l]) => (
                <th key={k} className="table-head py-2 pr-3"><button className="inline-flex items-center gap-1 hover:text-fg" onClick={() => sortBy(k)}>{l}<ArrowDownUp className={clsx("h-3 w-3", sort.by === k ? "text-accent" : "opacity-40")} /></button></th>))}</tr></thead>
              <tbody className="num">{res.results.map((r: any) => (
                <tr key={r.symbol} className="border-b border-border/50 hover:bg-elevated/50">
                  <td className="py-2 pr-3"><SymbolLink s={r.symbol} ex={r.exchange} /><div className="max-w-[180px] truncate text-xs text-muted">{r.name}</div></td>
                  <td className="pr-3">{money(r.price != null ? +r.price : null, r.currency)}</td>
                  <td className={clsx("pr-3", tone(r.change_pct != null ? +r.change_pct : null))}>{pct(r.change_pct != null ? +r.change_pct : null)}</td>
                  <td className="pr-3">{compact(r.volume)}</td><td className="pr-3">{num(r.rsi, 1)}</td><td className="pr-3">{num(r.volatility, 1)}</td>
                  <td className="pr-3">{num(r.pe, 1)}</td><td>{r.market_cap ? compact(+r.market_cap, r.currency) : "—"}</td></tr>))}</tbody></table></div>)}
        </Card>
      </div>
    </div>
  );
}
