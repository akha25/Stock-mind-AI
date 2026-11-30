"use client";
import clsx from "clsx";
import { AlertTriangle, BrainCircuit } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Badge, Card, Empty, ErrorNote, Skeleton, Stat, Tabs, Tooltip } from "@/components/ui";
import { SymbolInput } from "@/components/widgets/SymbolInput";
import { get } from "@/lib/api";
import { money, num, pct, tone } from "@/lib/format";
import { useQuery } from "@/lib/hooks";

const NAMES: Record<string, string> = { linear_regression: "Linear Regression", random_forest: "Random Forest", xgboost: "XGBoost", lightgbm: "LightGBM", lstm: "LSTM", ensemble: "Ensemble" };

function RangeBar({ lo, mid, hi, base }: { lo: number; mid: number; hi: number; base: number }) {
  const min = Math.min(lo, base), max = Math.max(hi, base), w = max - min || 1;
  const x = (v: number) => `${((v - min) / w) * 100}%`;
  return (
    <div className="relative h-6" aria-label={`Range ${lo.toFixed(2)} to ${hi.toFixed(2)}`}>
      <div className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-accent/25" style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})` }} />
      <div className="absolute top-1/2 h-3 w-0.5 -translate-y-1/2 bg-muted" style={{ left: x(base) }} title="Last close" />
      <div className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent ring-2 ring-surface" style={{ left: x(mid) }} />
    </div>
  );
}

function PredictionsView() {
  const [symbol, setSymbol] = useState(useSearchParams().get("symbol") || "AAPL");
  const [h, setH] = useState("1");
  const { data, error, isLoading } = useQuery<any>({ queryKey: ["predictions", symbol], queryFn: () => get(`/predictions/${encodeURIComponent(symbol)}`), retry: false, enabled: symbol.length > 0 });
  const track = useQuery<any[]>({ queryKey: ["track", symbol, h], queryFn: () => get(`/predictions/${encodeURIComponent(symbol)}/track-record?horizon=${h}`), enabled: !!data });
  const hz = data?.horizons.find((x: any) => String(x.horizon_sessions) === h) ?? data?.horizons[0];
  const ens = hz?.headline;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-bold tracking-tight">Model forecasts</h1>
          <p className="text-sm text-muted">Six models, validated walk-forward on data they never saw, compared against a naive “no change” forecast.</p></div>
        <div className="w-56"><SymbolInput value={symbol} onChange={setSymbol} equitiesOnly /></div>
      </div>
      {isLoading && <Skeleton className="h-64" />}
      {error && <Empty title="No forecasts" icon={<BrainCircuit className="h-8 w-8" />}>{(error as Error).message}</Empty>}
      {data && ens && (
        <>
          <Tabs value={String(hz.horizon_sessions)} onChange={setH} tabs={data.horizons.map((x: any) => ({ id: String(x.horizon_sessions), label: `${x.horizon_sessions} session${x.horizon_sessions > 1 ? "s" : ""}` }))} />
          {hz.warning && (
            <div role="note" className="flex gap-3 rounded-xl border border-warn/30 bg-warn/10 p-3 text-sm text-warn">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><span>{hz.warning} Treat the forecast below as weak evidence, not a signal.</span></div>)}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card title={`Ensemble forecast · ${data.symbol}`} subtitle={`As of close ${ens.as_of_date} → ${ens.target_date} (approx.)`} className="lg:col-span-2">
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <Stat label="Last close" value={money(ens.base_close, data.currency)} />
                <Stat label="Point forecast" value={money(ens.predicted_price, data.currency)} />
                <Stat label="Expected return" value={<span className={tone(ens.expected_return_pct)}>{pct(ens.expected_return_pct)}</span>} />
                <Stat label={`${Math.round(ens.interval_level * 100)}% range`} value={<span className="text-sm">{num(ens.forecast_range[0])} – {num(ens.forecast_range[1])}</span>} />
              </div>
              <div className="mt-5"><RangeBar lo={ens.forecast_range[0]} mid={ens.predicted_price} hi={ens.forecast_range[1]} base={ens.base_close} /></div>
              <p className="mt-3 text-xs text-muted">Model {ens.model_version} · trained {new Date(ens.last_trained_at).toLocaleString()} on {ens.training_window[0]} → {ens.training_window[1]}</p>
            </Card>
            <Card title="Out-of-sample validation" subtitle={`Test period ${ens.validation.test_period?.[0]} → ${ens.validation.test_period?.[1]} · ${ens.validation.n} forecasts`}>
              <dl className="num space-y-2 text-sm">
                {[
                  ["MAE (price)", money(ens.validation.mae_price, data.currency), money(ens.benchmark.random_walk.mae_price, data.currency)],
                  ["RMSE (price)", money(ens.validation.rmse_price, data.currency), money(ens.benchmark.random_walk.rmse_price, data.currency)],
                  ["Directional accuracy", pct(ens.validation.directional_accuracy * 100, 1, false), pct(ens.benchmark.always_up_directional_rate * 100, 1, false)],
                  ["Interval coverage", pct(ens.validation.interval_coverage * 100, 1, false), `${Math.round(ens.interval_level * 100)}% target`],
                ].map(([k, v, b]) => (
                  <div key={k as string} className="flex items-center justify-between gap-2"><dt className="text-muted">{k}</dt>
                    <dd className="text-right">{v}<div className="text-[11px] text-muted">baseline {b}</div></dd></div>))}
                <div className="flex items-center justify-between border-t border-border pt-2"><dt className="text-muted">Skill vs random walk</dt>
                  <dd className={clsx("font-semibold", ens.validation.skill_vs_random_walk_pct > 0 ? "text-up" : "text-down")}>{pct(ens.validation.skill_vs_random_walk_pct, 1)}</dd></div>
              </dl>
            </Card>
          </div>
          <Card title="All models" subtitle="Baseline: “price stays the same” (random walk). Positive skill = lower error than the baseline." expandable>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead><tr className="table-head border-b border-border">{["Model", "Expected", "Forecast", "80% range", "RMSE (ret)", "Skill", "Dir. acc.", "Coverage"].map((c) => <th key={c} className="py-2 pr-3">{c}</th>)}</tr></thead>
                <tbody className="num">{hz.models.map((m: any) => (
                  <tr key={m.model_name} className={clsx("border-b border-border/50", m.model_name === "ensemble" && "bg-accent/5")}>
                    <td className="py-2 pr-3 font-medium">{NAMES[m.model_name]}</td>
                    <td className={clsx("pr-3", tone(m.expected_return_pct))}>{pct(m.expected_return_pct)}</td>
                    <td className="pr-3">{num(m.predicted_price)}</td>
                    <td className="pr-3 text-muted">{num(m.forecast_range[0])} – {num(m.forecast_range[1])}</td>
                    <td className="pr-3">{m.validation.rmse_return?.toFixed(5)}</td>
                    <td className={clsx("pr-3", m.validation.skill_vs_random_walk_pct > 0 ? "text-up" : "text-down")}>{pct(m.validation.skill_vs_random_walk_pct, 1)}</td>
                    <td className="pr-3">{pct(m.validation.directional_accuracy * 100, 1, false)}</td>
                    <td>{pct(m.validation.interval_coverage * 100, 1, false)}</td></tr>))}</tbody>
              </table>
            </div>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Feature importance (ensemble of tree models)">
              <ul className="space-y-2">{Object.entries(ens.feature_importance).map(([f, v]) => (
                <li key={f} className="text-sm"><div className="flex justify-between"><span className="font-mono text-xs">{f}</span><span className="num text-xs text-muted">{((v as number) * 100).toFixed(1)}%</span></div>
                  <div className="mt-1 h-1.5 rounded-full bg-elevated"><div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, (v as number) * 100 * 4)}%` }} /></div></li>))}</ul>
            </Card>
            <Card title="Live track record" subtitle="Forecasts are scored after their target date using stored closes">
              {track.data?.length ? (
                <table className="w-full text-sm"><thead><tr className="table-head">{["Made", "Forecast", "Actual", "Dir.", "In range"].map((c) => <th key={c} className="py-1">{c}</th>)}</tr></thead>
                  <tbody className="num">{track.data.slice(0, 12).map((t: any, i: number) => (
                    <tr key={i} className="border-t border-border/50"><td className="py-1.5">{t.as_of_date}</td><td>{num(+t.predicted_price)}</td><td>{t.actual_close ? num(+t.actual_close) : <span className="text-muted">pending</span>}</td>
                      <td>{t.direction_correct == null ? "—" : t.direction_correct ? "✓" : "✗"}</td><td>{t.within_interval == null ? "—" : t.within_interval ? "✓" : "✗"}</td></tr>))}</tbody></table>
              ) : <Empty title="No live forecasts scored yet">Evaluation runs daily after market close.</Empty>}
            </Card>
          </div>
          <Card title="Limitations"><ul className="list-disc space-y-1 pl-5 text-sm text-muted">{data.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>
            <div className="mt-3"><Tooltip content="Predictions are educational estimates."><Badge tone="warn">Not investment advice</Badge></Tooltip></div></Card>
        </>
      )}
      {data && !ens && <ErrorNote error={new Error("Ensemble model missing for this symbol")} />}
    </div>
  );
}
export default function Page() { return <Suspense><PredictionsView /></Suspense>; }
