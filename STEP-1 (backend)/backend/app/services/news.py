"""News ingestion and sentiment. Provider sentiment is used when supplied (Alpha Vantage);
otherwise a transparent finance lexicon score (method 'lexicon_v1') is computed."""
from __future__ import annotations

import re

from sqlalchemy import text

from ..core.db import rows, service_tx
from .market_data import load_instrument, provider_chain
from .providers.base import NewsItem, ProviderError

POS = {"beat", "beats", "surge", "surges", "soar", "soars", "record", "upgrade", "upgraded", "growth", "profit",
       "profits", "gain", "gains", "rally", "rallies", "strong", "outperform", "bullish", "raises", "raised", "jump",
       "jumps", "expands", "approval", "wins", "win", "boost", "boosts", "buyback", "dividend", "higher"}
NEG = {"miss", "misses", "plunge", "plunges", "fall", "falls", "drop", "drops", "downgrade", "downgraded", "loss",
       "losses", "weak", "lawsuit", "probe", "fraud", "bearish", "cuts", "cut", "slump", "slumps", "decline",
       "declines", "lower", "recall", "fine", "fined", "penalty", "layoffs", "default", "warning", "investigation"}


def lexicon_score(t: str) -> float:
    words = re.findall(r"[a-z]+", t.lower())
    p = sum(w in POS for w in words)
    n = sum(w in NEG for w in words)
    return 0.0 if p + n == 0 else round((p - n) / (p + n), 4)


def label(score: float) -> str:
    return ("bearish" if score <= -0.35 else "somewhat_bearish" if score <= -0.15 else
            "neutral" if score < 0.15 else "somewhat_bullish" if score < 0.35 else "bullish")


def refresh_news(symbol: str, days: int = 7) -> dict:
    inst, _ = load_instrument(symbol)
    errors, items = [], []
    for p in provider_chain(inst):
        try:
            items = p.news(inst, days)
            if items:
                break
        except ProviderError as e:
            errors.append(f"{p.name}: {e}")
    stored = store_news(inst.id, items)
    return {"symbol": inst.symbol, "fetched": len(items), "stored": stored, "errors": errors}


def store_news(stock_id: int, items: list[NewsItem]) -> int:
    n = 0
    with service_tx() as conn:
        for a in items:
            aid = conn.execute(text("""
              insert into news_articles(provider, external_id, url, headline, summary, source, image_url, published_at, symbols)
              values (:p,:x,:u,:h,:s,:src,:img,:pub,:sym)
              on conflict (url) do update set symbols = (select array(select distinct unnest(news_articles.symbols || excluded.symbols)))
              returning id"""), {"p": a.provider, "x": a.external_id, "u": a.url, "h": a.headline[:500], "s": a.summary,
                                 "src": a.source, "img": a.image_url, "pub": a.published_at, "sym": a.symbols}).scalar()
            if a.sentiment_score is not None:
                score, method = a.sentiment_score, a.provider
            else:
                score, method = lexicon_score(f"{a.headline} {a.summary or ''}"), "lexicon_v1"
            conn.execute(text("""insert into news_sentiment(article_id, stock_id, score, label, method)
                                 values (:a,:s,:sc,:l,:m) on conflict do nothing"""),
                         {"a": aid, "s": stock_id, "sc": score, "l": label(score), "m": method})
            n += 1
    return n


def list_news(symbol: str, limit: int = 30) -> list[dict]:
    inst, _ = load_instrument(symbol)
    with service_tx() as conn:
        return rows(conn, """select a.id, a.headline, a.summary, a.url, a.source, a.published_at, a.provider, a.image_url,
                                    s.score as sentiment_score, s.label as sentiment_label, s.method as sentiment_method
                             from news_articles a join news_sentiment s on s.article_id=a.id and s.stock_id=:sid
                             order by a.published_at desc limit :n""", sid=inst.id, n=limit)
