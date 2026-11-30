"use client";
import clsx from "clsx";
import { motion, useMotionValue, useTransform } from "framer-motion";
import { Bell, Plus, RefreshCw, Star } from "lucide-react";
import Link from "next/link";
import { ReactNode, useState } from "react";
import { get, post } from "@/lib/api";
import { money, pct, tone } from "@/lib/format";
import { useInvalidate, useMutation, useQuery } from "@/lib/hooks";
import { Badge, Button, DataBadge, Dropdown, ErrorNote, Field, MenuItem, Modal } from "@/components/ui";

export function QuoteLine({ q, compact }: { q: any; compact?: boolean }) {
  if (!q) return null;
  if (q.error) return <span className="text-xs text-muted" title={q.error}>Unavailable</span>;
  return (
    <span className={clsx("num flex items-center gap-2", compact ? "text-sm" : "text-base")}>
      <span className="font-semibold">{money(q.price, q.currency)}</span>
      <span className={tone(q.change_pct)}>{pct(q.change_pct)}</span>
    </span>
  );
}

export function AddToWatchlist({ symbol, exchange }: { symbol: string; exchange?: string }) {
  const inv = useInvalidate();
  const [msg, setMsg] = useState<string | null>(null);
  const { data: lists = [] } = useQuery<any[]>({ queryKey: ["watchlists"], queryFn: () => get("/watchlists") });
  const add = async (wid: string, name: string) => {
    try { await post(`/watchlists/${wid}/items`, { symbol, exchange }); setMsg(`Added to ${name}`); inv("watchlists"); }
    catch (e) { setMsg((e as Error).message); }
    setTimeout(() => setMsg(null), 2500);
  };
  return (
    <div className="relative">
      <Dropdown trigger={<Button variant="secondary" size="sm"><Star className="h-4 w-4" /> Watch</Button>}>
        {lists.map((l) => <MenuItem key={l.id} onClick={() => add(l.id, l.name)}><Plus className="h-4 w-4" /> {l.name}</MenuItem>)}
        {lists.length === 0 && <div className="px-3 py-2 text-sm text-muted">No watchlists</div>}
      </Dropdown>
      {msg && <div role="status" className="absolute right-0 top-10 z-30 whitespace-nowrap rounded-lg bg-elevated px-3 py-1.5 text-xs shadow-lift">{msg}</div>}
    </div>
  );
}

export function TradeModal({ open, onClose, symbol, exchange, defaultSide = "buy" }: { open: boolean; onClose: () => void; symbol: string; exchange?: string; defaultSide?: "buy" | "sell" }) {
  const [side, setSide] = useState<"buy" | "sell">(defaultSide);
  const [qty, setQty] = useState(1);
  const inv = useInvalidate();
  const preview = useQuery({ queryKey: ["preview", symbol, side, qty], queryFn: () => post("/paper-trading/preview", { symbol, exchange, side, quantity: qty }),
    enabled: open && qty > 0, retry: false });
  const order = useMutation({
    mutationFn: () => post("/paper-trading/orders", { symbol, exchange, side, quantity: qty, idempotency_key: crypto.randomUUID() }),
    onSuccess: () => inv("portfolio", "transactions"),
  });
  const p: any = preview.data;
  return (
    <Modal open={open} onClose={() => { order.reset(); onClose(); }} title={`Paper trade · ${symbol}`}>
      {order.isSuccess ? (
        <div className="space-y-3 text-sm">
          <p className="text-up">Order filled (virtual).</p>
          <p className="num">{order.data.side.toUpperCase()} {order.data.quantity} @ {money(+order.data.price, order.data.currency)} · charges {money(+order.data.charges, order.data.currency)}</p>
          {order.data.realized_pnl && <p className={clsx("num", tone(+order.data.realized_pnl))}>Realised P&amp;L {money(+order.data.realized_pnl, order.data.currency)}</p>}
          <p className="num text-muted">Cash balance {money(+order.data.cash_balance, order.data.currency)}</p>
          <div className="flex gap-2"><Button variant="secondary" onClick={() => order.reset()}>New order</Button><Link href="/portfolio"><Button>View portfolio</Button></Link></div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-elevated p-1">
            {(["buy", "sell"] as const).map((s) => (
              <button key={s} onClick={() => setSide(s)} className={clsx("rounded-lg py-2 text-sm font-semibold capitalize transition", side === s ? (s === "buy" ? "bg-up text-white" : "bg-down text-white") : "text-muted")}>{s}</button>
            ))}
          </div>
          <Field label="Quantity (shares)">
            <div className="flex items-center gap-2">
              <button aria-label="Decrease" className="h-10 w-10 rounded-lg border border-border" onClick={() => setQty(Math.max(1, qty - 1))}>−</button>
              <input className="input num text-center" type="number" min={1} step={1} value={qty} onChange={(e) => setQty(Math.max(1, Math.floor(+e.target.value || 1)))} />
              <button aria-label="Increase" className="h-10 w-10 rounded-lg border border-border" onClick={() => setQty(qty + 1)}>+</button>
            </div>
          </Field>
          {preview.isError && <ErrorNote error={preview.error} />}
          {p && (
            <dl className="num space-y-1.5 rounded-xl border border-border p-3 text-sm">
              <div className="flex justify-between"><dt className="text-muted">Price</dt><dd className="flex items-center gap-2">{money(p.price, p.currency)} <DataBadge type={p.data_type} asOf={p.as_of} /></dd></div>
              <div className="flex justify-between"><dt className="text-muted">Order value</dt><dd>{money(p.gross, p.currency)}</dd></div>
              <div className="flex justify-between"><dt className="text-muted">Est. charges</dt><dd>{money(p.charges, p.currency)}</dd></div>
              <div className="flex justify-between border-t border-border pt-1.5 font-semibold"><dt>{side === "buy" ? "Total debit" : "Net credit"}</dt><dd>{money(p.net, p.currency)}</dd></div>
            </dl>
          )}
          <ErrorNote error={order.error} />
          <Button variant={side === "buy" ? "up" : "down"} className="w-full" loading={order.isPending} disabled={!p} onClick={() => order.mutate()}>
            Place virtual {side} order
          </Button>
          <p className="text-center text-[11px] text-muted">Virtual money only. Fills at the latest provider price shown above.</p>
        </div>
      )}
    </Modal>
  );
}

const ALERT_TYPES = [
  ["price_above", "Price rises above"], ["price_below", "Price falls below"], ["pct_change_above", "Day change ≥ %"],
  ["pct_change_below", "Day drop ≥ %"], ["rsi_above", "RSI above"], ["rsi_below", "RSI below"], ["volume_spike", "Volume ≥ × average"],
  ["technical_condition", "Technical condition"], ["prediction_update", "New model forecast"], ["news", "New news article"],
] as const;

export function AlertModal({ open, onClose, symbol: initial }: { open: boolean; onClose: () => void; symbol?: string }) {
  const [f, setF] = useState({ symbol: initial || "", alert_type: "price_above", threshold: "", indicator: "macd_hist", op: ">", email: false, repeat: false });
  const inv = useInvalidate();
  const m = useMutation({
    mutationFn: () => post("/alerts", {
      symbol: f.symbol, alert_type: f.alert_type, threshold: f.threshold === "" ? null : +f.threshold, repeat: f.repeat,
      channels: f.email ? ["in_app", "email"] : ["in_app"], params: f.alert_type === "technical_condition" ? { indicator: f.indicator, op: f.op } : {},
    }),
    onSuccess: () => { inv("alerts"); onClose(); },
  });
  const noThreshold = ["prediction_update", "news"].includes(f.alert_type);
  return (
    <Modal open={open} onClose={onClose} title="Create alert">
      <div className="space-y-3">
        <Field label="Symbol"><input className="input uppercase" value={f.symbol} onChange={(e) => setF({ ...f, symbol: e.target.value.toUpperCase() })} /></Field>
        <Field label="Condition">
          <select className="input" value={f.alert_type} onChange={(e) => setF({ ...f, alert_type: e.target.value })}>
            {ALERT_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        {f.alert_type === "technical_condition" && (
          <div className="grid grid-cols-2 gap-2">
            <Field label="Indicator"><select className="input" value={f.indicator} onChange={(e) => setF({ ...f, indicator: e.target.value })}>
              {["macd_hist", "rsi_14", "adx", "stoch_k", "bb_pctb", "volume_ratio"].map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="Operator"><select className="input" value={f.op} onChange={(e) => setF({ ...f, op: e.target.value })}>{[">", "<", ">=", "<="].map((x) => <option key={x}>{x}</option>)}</select></Field>
          </div>
        )}
        {!noThreshold && <Field label="Threshold"><input className="input num" type="number" step="any" value={f.threshold} onChange={(e) => setF({ ...f, threshold: e.target.value })} /></Field>}
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.email} onChange={(e) => setF({ ...f, email: e.target.checked })} /> Also email me</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.repeat} onChange={(e) => setF({ ...f, repeat: e.target.checked })} /> Keep active after it triggers</label>
        <ErrorNote error={m.error} />
        <Button className="w-full" loading={m.isPending} disabled={!f.symbol} onClick={() => m.mutate()}><Bell className="h-4 w-4" /> Create alert</Button>
      </div>
    </Modal>
  );
}

/** Pull-to-refresh for touch devices. */
export function PullToRefresh({ onRefresh, children }: { onRefresh: () => Promise<unknown>; children: ReactNode }) {
  const y = useMotionValue(0);
  const rotate = useTransform(y, [0, 80], [0, 270]);
  const opacity = useTransform(y, [0, 40, 80], [0, 0.5, 1]);
  const [busy, setBusy] = useState(false);
  let startY = 0;
  return (
    <div
      onTouchStart={(e) => { startY = window.scrollY === 0 ? e.touches[0].clientY : -1; }}
      onTouchMove={(e) => { if (startY >= 0) y.set(Math.max(0, Math.min(100, (e.touches[0].clientY - startY) * 0.5))); }}
      onTouchEnd={async () => { if (y.get() > 70 && !busy) { setBusy(true); await onRefresh(); setBusy(false); } y.set(0); }}>
      <motion.div style={{ height: y, opacity }} className="flex items-end justify-center overflow-hidden lg:hidden">
        <motion.div style={{ rotate }} className={clsx("mb-2 text-accent", busy && "animate-spin")}><RefreshCw className="h-5 w-5" /></motion.div>
      </motion.div>
      {children}
    </div>
  );
}

export function SymbolLink({ s, ex }: { s: string; ex?: string }) {
  return <Link href={`/stocks/${encodeURIComponent(s)}${ex ? `?exchange=${ex}` : ""}`} className="font-semibold hover:text-accent">{s}</Link>;
}

export { Badge };
