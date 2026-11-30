"""Grounded research assistant.

1. Gather facts from our own data (quote, technicals, volatility, predictions + their
   out-of-sample metrics, recent news with URLs, peers in the same sector).
2. If ANTHROPIC_API_KEY is set, ask Claude to interpret ONLY those facts, citing them.
3. Otherwise produce a rule-based interpretation.
The response always separates FACTS (retrieved data), ESTIMATES (model outputs) and
INTERPRETATION (AI-generated or rule-based reading), and lists sources.
"""
from __future__ import annotations


import json
import logging

import numpy as np
from fastapi import HTTPException
from sqlalchemy import text

from ..core.config import get_settings
from ..core.db import rows, service_tx
from .market_data import get_bars, get_quote, load_instrument
from .news import list_news
from .technical import analyze

log = logging.getLogger("assistant")

SYSTEM = """You are StockMind AI's research assistant. Answer the user's question using ONLY the JSON context provided.
Rules: (1) Every factual statement must come from the context; cite news by [n] index. (2) Clearly label anything that
is a model estimate. (3) Never invent prices, numbers, events or fundamentals; if the context lacks something, say so.
(4) Do not give personalised buy/sell advice or guarantee outcomes. (5) Be concise: <= 220 words, plain language."""


def gather(symbol: str) -> dict:
    inst, _ = load_instrument(symbol)
    ctx: dict = {"symbol": inst.symbol, "exchange": inst.exchange, "currency": inst.currency}
    sources: list[dict] = []
    try:
        q = get_quote(inst.symbol, inst.exchange)
        ctx["quote"] = {k: q.get(k) for k in ("price", "change", "change_pct", "volume", "day_high", "day_low",
                                              "prev_close", "week52_high", "week52_low", "data_type", "as_of", "provider")}
        sources.append({"type": "market_data", "provider": q.get("provider"), "as_of": q.get("as_of")})
    except HTTPException as e:
        ctx["quote_error"] = str(e.detail)
    try:
        ta = analyze(inst.symbol, "1day", 400, refresh=False)
        ctx["technicals"] = {"latest": {k: ta["latest"].get(k) for k in ("rsi_14", "macd", "macd_signal", "sma_50",
                                                                          "sma_200", "adx", "bb_pctb", "atr_14")},
                             "signals": [s["explanation"] for s in ta["signals"]],
                             "support_resistance": ta["support_resistance"], "volume": ta["volume_analysis"]}
        bars = get_bars(inst.symbol, "1day", 260, refresh=False)["bars"]
        c = np.array([b["close"] for b in bars])
        r = np.diff(np.log(c))
        ctx["volatility"] = {"daily_std_pct_60d": float(r[-60:].std() * 100),
                             "annualized_pct_60d": float(r[-60:].std() * np.sqrt(252) * 100),
                             "annualized_pct_1y": float(r.std() * np.sqrt(252) * 100),
                             "return_1y_pct": float((c[-1] / c[0] - 1) * 100), "bars": len(c)}
    except HTTPException as e:
        ctx["technicals_error"] = str(e.detail)
    with service_tx() as conn:
        preds = rows(conn, """select p.horizon_sessions, p.expected_return, p.predicted_price, p.lower_price, p.upper_price,
                                     p.as_of_date, m.version, m.metrics->'rmse_return' rmse,
                                     m.metrics->'baseline_random_walk'->'rmse_return' rw_rmse,
                                     m.metrics->'directional_accuracy' dir_acc, m.metrics->'interval_coverage' coverage
                              from predictions p join model_versions m on m.id=p.model_version_id
                              where p.stock_id=:s and m.model_name='ensemble' and m.status='active'
                              order by p.horizon_sessions""", s=inst.id)
        peers = rows(conn, """select s2.symbol, s2.name from stocks s join stocks s2 on s2.sector=s.sector and s2.id<>s.id
                              and s2.exchange_id=s.exchange_id where s.id=:s and s2.instrument_type='equity' limit 5""", s=inst.id)
        fundamentals = conn.execute(text("select fundamentals, sector, industry, market_cap from stocks where id=:s"),
                                    {"s": inst.id}).first()
    ctx["model_estimates"] = [{**p, "expected_return": float(p["expected_return"]), "predicted_price": float(p["predicted_price"]),
                               "lower_price": float(p["lower_price"]), "upper_price": float(p["upper_price"]),
                               "as_of_date": str(p["as_of_date"])} for p in preds]
    ctx["company"] = {"sector": fundamentals[1], "industry": fundamentals[2],
                      "market_cap": float(fundamentals[3]) if fundamentals[3] else None,
                      "fundamentals": fundamentals[0] or {}}
    ctx["peers"] = peers
    news = list_news(inst.symbol, 8)
    ctx["news"] = [{"n": i + 1, "headline": a["headline"], "source": a["source"], "published_at": str(a["published_at"]),
                    "sentiment": a["sentiment_label"]} for i, a in enumerate(news)]
    sources += [{"type": "news", "n": i + 1, "title": a["headline"], "url": a["url"], "source": a["source"]}
                for i, a in enumerate(news)]
    return {"context": ctx, "sources": sources}


def rule_based(question: str, ctx: dict) -> str:
    parts = []
    q = ctx.get("quote")
    if q:
        parts.append(f"{ctx['symbol']} last traded at {q['price']:,.2f} {ctx['currency']} ({q['change_pct']:+.2f}% vs previous close; "
                     f"{q['data_type'].replace('_', '-')} data).")
    ta = ctx.get("technicals")
    if ta:
        parts.append("Technical read: " + " ".join(ta["signals"][:4]))
    v = ctx.get("volatility")
    if v:
        parts.append(f"60-day annualised volatility is {v['annualized_pct_60d']:.1f}% (1-year: {v['annualized_pct_1y']:.1f}%).")
    if ctx.get("model_estimates"):
        e = ctx["model_estimates"][0]
        beat = e["rmse"] is not None and e["rw_rmse"] is not None and e["rmse"] < e["rw_rmse"]
        parts.append(f"Model estimate ({e['horizon_sessions']}-session ensemble): {e['expected_return'] * 100:+.2f}% with an 80% range of "
                     f"{e['lower_price']:,.2f}–{e['upper_price']:,.2f}. Out-of-sample it {'slightly beat' if beat else 'did not beat'} "
                     f"a no-change baseline and its directional accuracy was {e['dir_acc'] * 100:.1f}%, so treat it as weak evidence.")
    if ctx.get("news"):
        tone = [n["sentiment"] for n in ctx["news"]]
        parts.append(f"Recent news ({len(tone)} articles) skews {max(set(tone), key=tone.count).replace('_', ' ')}; "
                     f"latest: \"{ctx['news'][0]['headline']}\" [1].")
    else:
        parts.append("No stored news for this stock yet, so I cannot attribute today's move to a specific event.")
    if not ctx["company"]["fundamentals"]:
        parts.append("Fundamental data (P/E, ROE, growth) has not been loaded from a provider, so I can't assess financial strengths.")
    return " ".join(parts)


def ask(symbol: str, question: str) -> dict:
    g = gather(symbol)
    ctx = g["context"]
    s = get_settings()
    mode = "rule_based"
    interp = rule_based(question, ctx)
    if s.anthropic_api_key:
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=s.anthropic_api_key)
            msg = client.messages.create(model=s.anthropic_model, max_tokens=600, system=SYSTEM,
                                         messages=[{"role": "user", "content": f"Question: {question}\n\nContext JSON:\n"
                                                    + json.dumps(ctx, default=str)}])
            interp = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            mode = "llm"
        except Exception:  # noqa: BLE001
            log.exception("LLM call failed; using rule-based interpretation")
    facts = {k: ctx.get(k) for k in ("quote", "technicals", "volatility", "company", "peers", "news")}
    return {"symbol": ctx["symbol"], "question": question,
            "facts": facts, "estimates": ctx.get("model_estimates", []),
            "interpretation": {"text": interp, "generated_by": mode,
                               "label": "AI-generated interpretation" if mode == "llm" else "Rule-based interpretation"},
            "sources": g["sources"],
            "disclaimer": "Educational information only — not investment advice. Forecasts can be wrong."}
