"use client";
import { motion } from "framer-motion";
import { BarChart3, BrainCircuit, FlaskConical, ShieldCheck, Wallet, Zap } from "lucide-react";
import Link from "next/link";

const FEATURES = [
  { icon: Zap, t: "Live market data", d: "NSE, BSE and US quotes from licensed providers, every price labelled real-time, delayed or end-of-day." },
  { icon: BrainCircuit, t: "Honest ML forecasts", d: "Six models validated walk-forward on unseen data and always compared with a naive baseline." },
  { icon: BarChart3, t: "Technical analysis", d: "RSI, MACD, Bollinger, VWAP, ADX and more, explained in plain language." },
  { icon: Wallet, t: "Paper trading", d: "Practise with ₹10,00,000 of virtual money and realistic transaction charges." },
  { icon: FlaskConical, t: "Backtesting", d: "Test strategies with next-bar fills, costs and slippage — reproducible every time." },
  { icon: ShieldCheck, t: "Private by design", d: "Row-level security keeps every watchlist, portfolio and alert yours alone." },
];

export default function Landing() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-2 font-bold"><BrainCircuit className="h-6 w-6 text-accent" /> StockMind AI</div>
        <div className="flex gap-2">
          <Link href="/login" className="rounded-lg px-4 py-2 text-sm font-medium text-muted hover:text-fg">Sign in</Link>
          <Link href="/register" className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white">Get started</Link>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 pb-20">
        <motion.section initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }} className="py-16 text-center sm:py-24">
          <p className="mb-4 inline-block rounded-full border border-accent/30 bg-accent/10 px-3 py-1 text-xs font-medium text-accent">Predict. Analyze. Understand.</p>
          <h1 className="mx-auto max-w-3xl text-4xl font-bold tracking-tight sm:text-6xl">Market intelligence that tells you how sure it really is.</h1>
          <p className="mx-auto mt-5 max-w-2xl text-lg text-muted">Live data, machine-learning forecasts with transparent track records, technical analysis, paper trading and backtesting — for Indian and US markets.</p>
          <div className="mt-8 flex justify-center gap-3">
            <Link href="/register" className="rounded-xl bg-accent px-6 py-3 font-medium text-white shadow-[0_10px_30px_-10px_rgb(var(--accent))]">Create free account</Link>
            <Link href="/login" className="rounded-xl border border-border px-6 py-3 font-medium">Sign in</Link>
          </div>
        </motion.section>
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f, i) => (
            <motion.div key={f.t} initial={{ opacity: 0, y: 12 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.05 }}
              whileHover={{ y: -3 }} className="glass rounded-2xl p-6">
              <f.icon className="h-6 w-6 text-accent" />
              <h3 className="mt-3 font-semibold">{f.t}</h3>
              <p className="mt-1 text-sm text-muted">{f.d}</p>
            </motion.div>
          ))}
        </section>
        <p className="mt-12 text-center text-xs text-muted">StockMind AI is an educational analytics tool. Nothing here is investment advice. Forecasts can be wrong; past performance does not guarantee future results.</p>
      </main>
    </div>
  );
}
