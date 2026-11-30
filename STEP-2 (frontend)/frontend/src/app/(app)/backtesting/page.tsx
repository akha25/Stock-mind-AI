"use client";
import clsx from "clsx";
import { Plus, Trash2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { LineChart } from "@/components/charts";
import { Badge, Button, Card, Empty, ErrorNote, Field, Stat } from "@/components/ui";
import { SymbolInput } from "@/components/widgets/SymbolInput";
import { del, get, post } from "@/lib/api";
import { num, pct, tone } from "@/lib/format";
import { useInvalidate, useMutation, useQuery } from "@/lib/hooks";

const STRATS = { sma_crossover: "SMA crossover", rsi_reversion: "RSI mean reversion", macd_crossover: "MACD crossover", bollinger_reversion: "Bollinger reversion", custom: "Custom rules" } as const;
const FIELDS = ["close", "sma_20", "sma_50", "sma_200", "ema_12", "ema_26", "rsi_14", "macd", "macd_signal", "macd_hist", "bb_upper", "bb_lower", "bb_mid", "bb_pctb", "adx", "stoch_k", "atr_14", "vwap_20", "volume_ratio"];
type Cond = { left: string; op: string; right: string };

function Rules({ title, rules, set }: { title: string; rules: Cond[]; set: (r: Cond[]) => void }) {
  return (
    <div><span className="label">{title}</span>
      {rules.map((r, i) => (
        <div key={i} className="mb-2 grid grid-cols-[1fr_64px_1fr_32px] gap-1.5">
          <select className="input" value={r.left} onChange={(e) => set(rules.map((x, j) => (j === i ? { ...x, left: e.target.value } : x)))}>{FIELDS.map((f) => <option key={f}>{f}</option>)}</select>
          <select className="input" value={r.op} onChange={(e) => set(rules.map((x, j) => (j === i ? { ...x, op: e.target.value } : x)))}>{["<", ">", "<=", ">="].map((o) => <option key={o}>{o}</option>)}</select>
          <input className="input" value={r.right} list="bt-fields" onChange={(e) => set(rules.map((x, j) => (j === i ? { ...x, right: e.target.value } : x)))} aria-label="Value or indicator" />
          <button aria-label="Remove rule" className="text-muted hover:text-down" onClick={() => set(rules.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
        </div>))}
      <button className="flex items-center gap-1 text-xs text-accent" onClick={() => set([...rules, { left: "rsi_14", op: "<", right: "30" }])}><Plus className="h-3 w-3" /> Add condition</button>
    </div>
  );
}

function Backtest() {
  const inv = useInvalidate();
  const [f, setF] = useState({ symbol: useSearchParams().get("symbol") || "AAPL", strategy: "sma_crossover", start_date: "2018-01-01", end_date: new Date().toISOString().slice(0, 10),
    initial_capital: "1000000", transaction_cost_bps: "10", slippage_bps: "5", stop_loss_pct: "", take_profit_pct: "", fast: "20", slow: "50", lower: "30", upper: "55" });
  const [entry, setEntry] = useState<Cond[]>([{ left: "rsi_14", op: "<", right: "30" }]);
  const [exit, setExit] = useState<Cond[]>([{ left: "rsi_14", op: ">", right: "60" }]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const conv = (c: Cond[]) => c.map((x) => ({ ...x, right: isNaN(+x.right) ? x.right : +x.right }));
  const params = () => f.strategy === "sma_crossover" ? { fast: +f.fast, slow: +f.slow } : f.strategy === "rsi_reversion" ? { lower: +f.lower, upper: +f.upper }
    : f.strategy === "custom" ? { entry: conv(entry), exit: conv(exit) } : {};
  const run = useMutation({
    mutationFn: () => post("/backtesting/run", { symbol: f.symbol, strategy: f.strategy, params: params(), start_date: f.start_date, end_date: f.end_date,
      initial_capital: +f.initial_capital, transaction_cost_bps: +f.transaction_cost_bps, slippage_bps: +f.slippage_bps,
      stop_loss_pct: f.stop_loss_pct ? +f.stop_loss_pct : null, take_profit_pct: f.take_profit_pct ? +f.take_profit_pct : null }),
    onSuccess: () => inv("backtests"),
  });
  const history = useQuery<any[]>({ queryKey: ["backtests"], queryFn: () => get("/backtesting/runs") });
  const [viewing, setViewing] = useState<any>(null);
  const r: any = viewing ?? run.data;
  const m = r?.metrics;
  return (
    <div className="space-y-4">
      <div><h1 className="text-2xl font-bold tracking-tight">Backtesting</h1><p className="text-sm text-muted">Signals at the close, fills at the next open with slippage and costs. Same inputs always give the same result.</p></div>
      <datalist id="bt-fields">{FIELDS.map((x) => <option key={x} value={x} />)}</datalist>
      <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <Card title="Strategy">
          <div className="space-y-3">
            <Field label="Symbol"><SymbolInput value={f.symbol} onChange={(v) => setF({ ...f, symbol: v })} id="bt-symbols" /></Field>
            <Field label="Strategy"><select className="input" value={f.strategy} onChange={set("strategy")}>{Object.entries(STRATS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            {f.strategy === "sma_crossover" && <div className="grid grid-cols-2 gap-2"><Field label="Fast SMA"><input className="input" type="number" value={f.fast} onChange={set("fast")} /></Field><Field label="Slow SMA"><input className="input" type="number" value={f.slow} onChange={set("slow")} /></Field></div>}
            {f.strategy === "rsi_reversion" && <div className="grid grid-cols-2 gap-2"><Field label="Buy below RSI"><input className="input" type="number" value={f.lower} onChange={set("lower")} /></Field><Field label="Sell above RSI"><input className="input" type="number" value={f.upper} onChange={set("upper")} /></Field></div>}
            {f.strategy === "custom" && <><Rules title="Entry (all must be true)" rules={entry} set={setEntry} /><Rules title="Exit (all must be true)" rules={exit} set={setExit} /></>}
            <div className="grid grid-cols-2 gap-2"><Field label="Start"><input className="input" type="date" value={f.start_date} onChange={set("start_date")} /></Field><Field label="End"><input className="input" type="date" value={f.end_date} onChange={set("end_date")} /></Field></div>
            <Field label="Initial capital"><input className="input num" type="number" value={f.initial_capital} onChange={set("initial_capital")} /></Field>
            <div className="grid grid-cols-2 gap-2"><Field label="Costs (bps)"><input className="input" type="number" value={f.transaction_cost_bps} onChange={set("transaction_cost_bps")} /></Field><Field label="Slippage (bps)"><input className="input" type="number" value={f.slippage_bps} onChange={set("slippage_bps")} /></Field></div>
            <div className="grid grid-cols-2 gap-2"><Field label="Stop loss %"><input className="input" type="number" value={f.stop_loss_pct} onChange={set("stop_loss_pct")} placeholder="off" /></Field><Field label="Take profit %"><input className="input" type="number" value={f.take_profit_pct} onChange={set("take_profit_pct")} placeholder="off" /></Field></div>
            <ErrorNote error={run.error} />
            <Button className="w-full" loading={run.isPending} onClick={() => { setViewing(null); run.mutate(); }}>Run backtest</Button>
          </div>
        </Card>
        <div className="space-y-4">
          {!r ? <Card><Empty title="Configure a strategy and run it" /></Card> : (
            <>
              <Card title={`${r.symbol} · ${STRATS[r.strategy as keyof typeof STRATS]}`} subtitle={`Data hash ${r.data_hash} · ${m.bars} bars`}>
                <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                  <Stat label="Total return" value={<span className={tone(m.total_return_pct)}>{pct(m.total_return_pct)}</span>} />
                  <Stat label="Annualised" value={<span className={tone(m.annualized_return_pct)}>{pct(m.annualized_return_pct)}</span>} />
                  <Stat label="Max drawdown" value={<span className="text-down">{pct(m.max_drawdown_pct)}</span>} />
                  <Stat label="Sharpe" value={num(m.sharpe_ratio)} />
                  <Stat label="Win rate" value={m.win_rate_pct != null ? pct(m.win_rate_pct, 1, false) : "—"} />
                  <Stat label="Trades" value={m.number_of_trades} />
                  <Stat label="Buy & hold" value={<span className={tone(m.buy_and_hold_return_pct)}>{pct(m.buy_and_hold_return_pct)}</span>} />
                  <Stat label={`Benchmark${r.benchmark_symbol ? ` (${r.benchmark_symbol})` : ""}`} value={m.benchmark_return_pct != null ? pct(m.benchmark_return_pct) : <span className="text-xs text-muted">no data</span>} />
                </div>
              </Card>
              {r.equity_curve && <Card title="Equity curve"><LineChart series={[{ id: "eq", data: r.equity_curve, area: true }]} height={260} /></Card>}
              <Card title={`Trades (${r.trades.length})`} expandable defaultOpen={false}>
                <div className="max-h-80 overflow-auto"><table className="w-full text-sm"><thead><tr className="table-head">{["Entry", "Exit", "Shares", "Entry px", "Exit px", "P&L", "Reason"].map((h) => <th key={h} className="py-1 pr-2">{h}</th>)}</tr></thead>
                  <tbody className="num">{r.trades.map((t: any, i: number) => (
                    <tr key={i} className="border-t border-border/50"><td className="py-1 pr-2">{t.entry_date}</td><td className="pr-2">{t.exit_date ?? <Badge>open</Badge>}</td><td className="pr-2">{t.shares}</td>
                      <td className="pr-2">{num(t.entry_price)}</td><td className="pr-2">{num(t.exit_price)}</td><td className={clsx("pr-2", tone(t.pnl))}>{num(t.pnl)}</td><td className="text-xs text-muted">{t.exit_reason ?? ""}</td></tr>))}</tbody></table></div>
              </Card>
              {r.assumptions && <p className="text-xs text-muted">Assumptions: {Object.values(r.assumptions).join(" · ")}</p>}
            </>)}
          <Card title="Saved runs" expandable>
            {!history.data?.length ? <Empty title="No saved backtests" /> : (
              <ul className="divide-y divide-border/50">{history.data.map((h) => (
                <li key={h.id} className="flex items-center justify-between py-2 text-sm">
                  <button className="text-left hover:text-accent" onClick={async () => setViewing(await get(`/backtesting/runs/${h.id}`))}>
                    <span className="font-medium">{h.symbol}</span> · {STRATS[h.strategy as keyof typeof STRATS]} <span className="text-xs text-muted">{h.start_date} → {h.end_date}</span></button>
                  <span className="flex items-center gap-3"><span className={clsx("num", tone(h.metrics?.total_return_pct))}>{pct(h.metrics?.total_return_pct)}</span>
                    <button aria-label="Delete run" className="text-muted hover:text-down" onClick={async () => { await del(`/backtesting/runs/${h.id}`); inv("backtests"); }}><Trash2 className="h-4 w-4" /></button></span>
                </li>))}</ul>)}
          </Card>
        </div>
      </div>
      <p className="text-xs text-muted">Survivorship bias: tests use currently listed instruments only. Past results do not predict future returns. Capital is in the instrument’s own currency.</p>
    </div>
  );
}
export default function Page() { return <Suspense><Backtest /></Suspense>; }
