"use client";
import clsx from "clsx";
import { RotateCcw } from "lucide-react";
import { useState } from "react";
import { Button, Card, Empty, ErrorNote, Field, Modal, Skeleton, Stat, Tabs } from "@/components/ui";
import { QuoteLine, SymbolLink, TradeModal } from "@/components/widgets";
import { SymbolInput } from "@/components/widgets/SymbolInput";
import { get, post } from "@/lib/api";
import { money, num, pct, tone } from "@/lib/format";
import { useInvalidate, useMutation, useQuery, useQuote } from "@/lib/hooks";

export default function PaperTrading() {
  const [symbol, setSymbol] = useState("AAPL");
  const [ticket, setTicket] = useState<null | "buy" | "sell">(null);
  const [cur, setCur] = useState("USD");
  const [reset, setReset] = useState(false);
  const inv = useInvalidate();
  const pf = useQuery<any[]>({ queryKey: ["portfolio"], queryFn: () => get("/portfolio") });
  const tx = useQuery<any[]>({ queryKey: ["transactions"], queryFn: () => get("/portfolio/transactions") });
  const q = useQuote(symbol.length ? symbol : undefined);
  const doReset = useMutation({ mutationFn: () => post("/paper-trading/reset", { currency: cur, confirm: true }), onSuccess: () => { setReset(false); inv("portfolio", "transactions"); } });
  const p = pf.data?.find((x) => x.currency === cur);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-bold tracking-tight">Paper trading</h1>
          <p className="text-sm text-muted">Virtual money only — never connected to a broker. Indian portfolio starts with ₹10,00,000.</p></div>
        <Tabs value={cur} onChange={setCur} tabs={[{ id: "INR", label: "₹ India" }, { id: "USD", label: "$ US" }]} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Order ticket">
          <div className="space-y-3">
            <Field label="Symbol"><SymbolInput value={symbol} onChange={setSymbol} id="pt-symbols" equitiesOnly /></Field>
            <div className="rounded-xl bg-elevated p-3">{q.data ? <QuoteLine q={q.data} /> : q.isError ? <ErrorNote error={q.error} /> : <Skeleton className="h-6 w-32" />}</div>
            <div className="grid grid-cols-2 gap-2"><Button variant="up" disabled={!q.data} onClick={() => setTicket("buy")}>Buy</Button><Button variant="down" disabled={!q.data} onClick={() => setTicket("sell")}>Sell</Button></div>
          </div>
        </Card>
        <Card title={p ? p.name : "Account"} className="lg:col-span-2" action={p && <Button variant="ghost" size="sm" onClick={() => setReset(true)}><RotateCcw className="h-4 w-4" /> Reset</Button>}>
          {!pf.data ? <Skeleton className="h-24" /> : !p ? <Empty title={`No ${cur} portfolio yet`}>It is created automatically with your first {cur} trade.</Empty> : (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Stat label="Cash" value={money(p.cash_balance, cur)} />
              <Stat label="Holdings value" value={money(p.holdings_value, cur)} />
              <Stat label="Total value" value={money(p.total_value, cur)} sub={<span className={tone(p.total_return)}>{pct(p.total_return_pct)}</span>} />
              <Stat label="Realised P&L" value={<span className={tone(p.realized_pnl)}>{money(p.realized_pnl, cur)}</span>} />
            </div>)}
        </Card>
      </div>
      <Card title="Open positions">
        {!p?.holdings?.length ? <Empty title="No open positions" /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-sm"><thead><tr className="table-head border-b border-border">
            {["Symbol", "Qty", "Avg cost", "LTP", "Value", "Unrealised P&L", ""].map((c) => <th key={c} className="py-2 pr-3">{c}</th>)}</tr></thead>
            <tbody className="num">{p.holdings.map((h: any) => (
              <tr key={h.symbol} className="border-b border-border/50">
                <td className="py-2 pr-3"><SymbolLink s={h.symbol} ex={h.exchange} /></td><td className="pr-3">{num(h.quantity, 0)}</td><td className="pr-3">{money(h.avg_cost, cur)}</td>
                <td className="pr-3">{money(h.last_price, cur)}</td><td className="pr-3">{money(h.market_value, cur)}</td>
                <td className={clsx("pr-3", tone(h.unrealized_pnl))}>{money(h.unrealized_pnl, cur)} ({pct(h.unrealized_pnl_pct)})</td>
                <td><Button size="sm" variant="secondary" onClick={() => { setSymbol(h.symbol); setTicket("sell"); }}>Sell</Button></td></tr>))}</tbody></table></div>)}
      </Card>
      <Card title="Transaction history" expandable>
        {!tx.data?.length ? <Empty title="No trades yet" /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-sm"><thead><tr className="table-head border-b border-border">
            {["Time", "Symbol", "Side", "Qty", "Price", "Charges", "Net", "Realised", "Price type"].map((c) => <th key={c} className="py-2 pr-3">{c}</th>)}</tr></thead>
            <tbody className="num">{tx.data.map((t) => (
              <tr key={t.id} className="border-b border-border/50"><td className="py-2 pr-3 text-xs">{new Date(t.executed_at).toLocaleString()}</td><td className="pr-3">{t.symbol}</td>
                <td className={clsx("pr-3 font-semibold uppercase", t.side === "buy" ? "text-up" : "text-down")}>{t.side}</td><td className="pr-3">{num(+t.quantity, 0)}</td>
                <td className="pr-3">{money(+t.price, t.currency)}</td><td className="pr-3" title={JSON.stringify(t.charges_breakdown)}>{money(+t.charges, t.currency)}</td>
                <td className="pr-3">{money(+t.net_amount, t.currency)}</td><td className={clsx("pr-3", tone(t.realized_pnl != null ? +t.realized_pnl : null))}>{t.realized_pnl != null ? money(+t.realized_pnl, t.currency) : "—"}</td>
                <td className="text-xs text-muted">{t.price_data_type.replaceAll("_", " ")}</td></tr>))}</tbody></table></div>)}
      </Card>
      <TradeModal key={`${symbol}-${ticket}`} open={!!ticket} onClose={() => setTicket(null)} symbol={symbol} defaultSide={ticket ?? "buy"} />
      <Modal open={reset} onClose={() => setReset(false)} title={`Reset ${cur} portfolio?`}>
        <p className="text-sm text-muted">This deletes all {cur} positions and transactions and restores the starting virtual balance. It cannot be undone.</p>
        <ErrorNote error={doReset.error} />
        <div className="mt-4 flex justify-end gap-2"><Button variant="ghost" onClick={() => setReset(false)}>Cancel</Button><Button variant="danger" loading={doReset.isPending} onClick={() => doReset.mutate()}>Reset portfolio</Button></div>
      </Modal>
    </div>
  );
}
