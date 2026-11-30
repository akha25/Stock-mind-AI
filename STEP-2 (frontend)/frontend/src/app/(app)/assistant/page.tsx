"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Bot, ExternalLink, Send } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field } from "@/components/ui";
import { SymbolInput } from "@/components/widgets/SymbolInput";
import { post } from "@/lib/api";
import { money, num, pct } from "@/lib/format";

const SUGGESTIONS = ["Why is this stock moving?", "What is the latest relevant company news?", "What do the technical indicators suggest?",
  "What are the company's financial strengths and weaknesses?", "How does this company compare with competitors?", "What is the historical volatility?", "How did the prediction model perform?"];

function Answer({ a }: { a: any }) {
  const q = a.facts.quote;
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-3">
      <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-accent px-4 py-2 text-sm text-white">{a.question} <span className="opacity-70">· {a.symbol}</span></div>
      <Card title={<span className="flex items-center gap-2"><Bot className="h-4 w-4 text-accent" /> {a.interpretation.label}</span>} subtitle={a.disclaimer}>
        <p className="whitespace-pre-wrap text-sm leading-relaxed">{a.interpretation.text}</p>
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <div className="rounded-xl border border-border p-3"><div className="mb-1 flex items-center gap-2"><Badge tone="up">Facts</Badge><span className="text-[11px] text-muted">retrieved data</span></div>
            <ul className="num space-y-1 text-xs text-muted">
              {q && <li>Price {money(q.price, undefined)} ({pct(q.change_pct)}) · {q.data_type?.replace("_", "-")} · {q.provider}</li>}
              {a.facts.volatility && <li>Volatility 60d (ann.) {num(a.facts.volatility.annualized_pct_60d, 1)}% · 1y {num(a.facts.volatility.annualized_pct_1y, 1)}% · 1y return {pct(a.facts.volatility.return_1y_pct)}</li>}
              {a.facts.technicals && <li>RSI {num(a.facts.technicals.latest.rsi_14, 1)} · ADX {num(a.facts.technicals.latest.adx, 1)} · MACD {num(a.facts.technicals.latest.macd)}</li>}
              {a.facts.peers?.length > 0 && <li>Sector peers: {a.facts.peers.map((p: any) => p.symbol).join(", ")}</li>}
            </ul></div>
          <div className="rounded-xl border border-border p-3"><div className="mb-1 flex items-center gap-2"><Badge tone="warn">Estimates</Badge><span className="text-[11px] text-muted">model outputs</span></div>
            {a.estimates.length ? <ul className="num space-y-1 text-xs text-muted">{a.estimates.map((e: any) => (
              <li key={e.horizon_sessions}>{e.horizon_sessions}-session: {pct(e.expected_return * 100)} · range {num(e.lower_price)}–{num(e.upper_price)} · dir. acc. {pct(e.dir_acc * 100, 1, false)}</li>))}</ul>
              : <p className="text-xs text-muted">No trained models for this symbol.</p>}</div>
        </div>
        {a.sources.length > 0 && <div className="mt-3"><div className="label">Sources</div><ul className="space-y-1 text-xs">{a.sources.map((s: any, i: number) => (
          <li key={i}>{s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-accent">[{s.n}] {s.title} <ExternalLink className="h-3 w-3" /></a>
            : <span className="text-muted">Market data · {s.provider} · {s.as_of}</span>}</li>))}</ul></div>}
      </Card>
    </motion.div>
  );
}

function Assistant() {
  const [symbol, setSymbol] = useState(useSearchParams().get("symbol") || "AAPL");
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<any[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const ask = async (qq?: string) => {
    const text = (qq ?? question).trim();
    if (text.length < 3) return;
    setLoading(true); setError(null);
    try { const a = await post("/assistant/ask", { symbol, question: text }); setHistory((h) => [a, ...h]); setQuestion(""); }
    catch (e) { setError(e); } finally { setLoading(false); }
  };
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div><h1 className="text-2xl font-bold tracking-tight">AI research assistant</h1>
        <p className="text-sm text-muted">Answers are grounded in stored market data, indicators, model results and cited news — facts, estimates and interpretation are labelled separately.</p></div>
      <Card>
        <div className="grid gap-3 sm:grid-cols-[180px_1fr_auto] sm:items-end">
          <Field label="Symbol"><SymbolInput value={symbol} onChange={setSymbol} id="as-symbols" /></Field>
          <Field label="Question"><input className="input" value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask()} placeholder="Ask about this stock…" /></Field>
          <Button loading={loading} onClick={() => ask()} aria-label="Ask"><Send className="h-4 w-4" /></Button>
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5">{SUGGESTIONS.map((s) => (
          <button key={s} onClick={() => ask(s)} disabled={loading} className="rounded-full border border-border px-2.5 py-1 text-xs text-muted transition hover:border-accent hover:text-fg">{s}</button>))}</div>
      </Card>
      <ErrorNote error={error} />
      <AnimatePresence>{history.map((a, i) => <Answer key={history.length - i} a={a} />)}</AnimatePresence>
    </div>
  );
}
export default function Page() { return <Suspense><Assistant /></Suspense>; }
