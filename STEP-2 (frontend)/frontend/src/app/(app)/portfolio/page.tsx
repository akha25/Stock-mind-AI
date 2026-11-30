"use client";
import clsx from "clsx";
import Link from "next/link";
import { Donut, LineChart } from "@/components/charts";
import { Button, Card, Empty, Skeleton, Stat } from "@/components/ui";
import { SymbolLink } from "@/components/widgets";
import { get } from "@/lib/api";
import { money, num, pct, tone } from "@/lib/format";
import { useQuery } from "@/lib/hooks";

export default function Portfolio() {
  const { data, isLoading } = useQuery<any[]>({ queryKey: ["portfolio"], queryFn: () => get("/portfolio"), refetchInterval: 60_000 });
  if (isLoading) return <Skeleton className="h-96" />;
  return (
    <div className="space-y-6">
      <div><h1 className="text-2xl font-bold tracking-tight">Portfolio analytics</h1><p className="text-sm text-muted">Virtual portfolios valued at the latest stored prices.</p></div>
      {data?.map((p) => {
        const c = p.currency;
        return (
          <section key={p.id} className="space-y-4">
            <h2 className="text-lg font-semibold">{p.name}</h2>
            <div className="glass grid grid-cols-2 gap-4 rounded-2xl p-4 sm:grid-cols-3 lg:grid-cols-6">
              <Stat label="Invested (cost)" value={money(p.invested_cost, c)} />
              <Stat label="Current value" value={money(p.total_value, c)} />
              <Stat label="Day P&L" value={<span className={tone(p.day_pnl)}>{money(p.day_pnl, c)}</span>} />
              <Stat label="Total return" value={<span className={tone(p.total_return)}>{money(p.total_return, c)}</span>} sub={<span className={tone(p.total_return)}>{pct(p.total_return_pct)}</span>} />
              <Stat label="Unrealised" value={<span className={tone(p.unrealized_pnl)}>{money(p.unrealized_pnl, c)}</span>} />
              <Stat label="Realised" value={<span className={tone(p.realized_pnl)}>{money(p.realized_pnl, c)}</span>} />
            </div>
            {!p.holdings.length && !p.risk?.equity_curve ? <Card><Empty title="No holdings yet"><Link href="/paper-trading"><Button className="mt-2" size="sm">Place a paper trade</Button></Link></Empty></Card> : (
              <div className="grid gap-4 lg:grid-cols-3">
                <Card title="Asset allocation"><Donut data={p.asset_allocation} /></Card>
                <Card title="Sector allocation">{p.sector_allocation.length ? <Donut data={p.sector_allocation} /> : <Empty title="No equity holdings" />}</Card>
                <Card title="Risk">
                  {p.risk?.note ? <p className="text-sm text-muted">{p.risk.note}</p> : (
                    <div className="grid grid-cols-2 gap-3">
                      <Stat label="Volatility (ann.)" value={p.risk.volatility_annualized_pct != null ? pct(p.risk.volatility_annualized_pct, 1, false) : "—"} />
                      <Stat label="Max drawdown" value={<span className="text-down">{pct(p.risk.max_drawdown_pct, 2)}</span>} />
                      <Stat label="Period return" value={<span className={tone(p.risk.period_return_pct)}>{pct(p.risk.period_return_pct)}</span>} />
                      <Stat label={`Benchmark (${p.risk.benchmark})`} value={p.risk.benchmark_return_pct != null ? pct(p.risk.benchmark_return_pct) : <span className="text-xs text-muted">no data</span>} />
                    </div>)}
                </Card>
                {p.risk?.equity_curve && <Card title="Portfolio value (daily closes)" className="lg:col-span-3"><LineChart series={[{ id: "eq", data: p.risk.equity_curve, area: true }]} /></Card>}
                <Card title="Holdings" className="lg:col-span-3">
                  <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-sm"><thead><tr className="table-head border-b border-border">
                    {["Symbol", "Sector", "Qty", "Avg cost", "Last", "Weight", "P&L"].map((h) => <th key={h} className="py-2 pr-3">{h}</th>)}</tr></thead>
                    <tbody className="num">{p.holdings.map((h: any) => (
                      <tr key={h.symbol} className="border-b border-border/50"><td className="py-2 pr-3"><SymbolLink s={h.symbol} ex={h.exchange} /></td><td className="pr-3 text-xs text-muted">{h.sector}</td>
                        <td className="pr-3">{num(h.quantity, 0)}</td><td className="pr-3">{money(h.avg_cost, c)}</td><td className="pr-3">{money(h.last_price, c)}</td><td className="pr-3">{pct(h.weight_pct, 1, false)}</td>
                        <td className={clsx(tone(h.unrealized_pnl))}>{money(h.unrealized_pnl, c)}</td></tr>))}</tbody></table></div>
                </Card>
              </div>)}
          </section>);
      })}
    </div>
  );
}
