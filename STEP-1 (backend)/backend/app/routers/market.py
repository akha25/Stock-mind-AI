"""/api/market and /api/stocks and /api/technical-analysis and /api/news."""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from ..core.db import one, rows, service_tx
from ..core.security import CurrentUser, get_current_user, user_from_token
from ..services import market_data as md
from ..services import news as news_svc
from ..services.technical import analyze

log = logging.getLogger("market")
market = APIRouter(prefix="/api/market", tags=["market"])
stocks = APIRouter(prefix="/api/stocks", tags=["stocks"])
technical = APIRouter(prefix="/api/technical-analysis", tags=["technical-analysis"])
news = APIRouter(prefix="/api/news", tags=["news"])

INDICES = ["NIFTY50", "BANKNIFTY", "SENSEX", "NIFTYIT", "NIFTYAUTO", "NIFTYPHARMA"]


def _safe_quote(sym: str, ex: str | None = None) -> dict:
    try:
        return md.get_quote(sym, ex)
    except HTTPException as e:
        return {"symbol": sym, "error": e.detail if isinstance(e.detail, str) else e.detail.get("message"),
                "provider_errors": e.detail.get("errors") if isinstance(e.detail, dict) else None}


@market.get("/status")
def status():
    with service_tx() as conn:
        exs = rows(conn, "select code, name, timezone, open_time, close_time from exchanges order by id")
    return [{"exchange": e["code"], "name": e["name"], **md.market_status(e["timezone"], e["open_time"], e["close_time"])}
            for e in exs]


@market.get("/overview")
def overview(market_code: str = Query("IN", pattern="^(IN|US)$")):
    syms = INDICES if market_code == "IN" else ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META"]
    return {"market": market_code, "status": status(), "quotes": [_safe_quote(s) for s in syms]}


@market.get("/movers")
def movers(exchange: str = "NSE", limit: int = Query(5, le=20)):
    """Top gainers/losers among instruments with a snapshot in the last 24h (no invented prices)."""
    with service_tx() as conn:
        r = rows(conn, """select distinct on (s.id) s.symbol, s.name, m.price, m.change_pct, m.data_type, m.as_of
                          from market_snapshots m join stocks s on s.id=m.stock_id join exchanges e on e.id=s.exchange_id
                          where e.code=:ex and s.instrument_type='equity' and m.fetched_at > now() - interval '24 hours'
                          order by s.id, m.as_of desc""", ex=exchange)
    r = [x for x in r if x["change_pct"] is not None]
    r.sort(key=lambda x: float(x["change_pct"]), reverse=True)
    return {"gainers": r[:limit], "losers": list(reversed(r[-limit:])) if r else [], "count": len(r)}


@market.websocket("/ws")
async def quotes_ws(ws: WebSocket):
    """Live quote stream. Client sends {"subscribe": ["AAPL","RELIANCE"]}. Server pushes quotes
    every 15 s (upstream polling via the cached provider layer; labelled with data_type)."""
    token = ws.query_params.get("token") or ws.cookies.get("sm_access")
    await ws.accept()
    try:
        if token:
            await run_in_threadpool(user_from_token, token)
    except HTTPException:
        await ws.close(code=4401)
        return
    subs: list[str] = []
    try:
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), timeout=0.1)
                if isinstance(msg.get("subscribe"), list):
                    subs = [str(s)[:20] for s in msg["subscribe"]][:25]
            except asyncio.TimeoutError:
                pass
            for s in subs:
                q = await run_in_threadpool(_safe_quote, s)
                await ws.send_json({"type": "quote", "data": q})
            await asyncio.sleep(15)
    except WebSocketDisconnect:
        return


@stocks.get("/search")
def search(q: str = Query(..., min_length=1, max_length=40), limit: int = Query(15, le=50)):
    with service_tx() as conn:
        return rows(conn, """select s.symbol, s.name, e.code exchange, s.instrument_type, s.sector, s.currency
                             from stocks s join exchanges e on e.id=s.exchange_id
                             where s.is_active and (s.symbol ilike :p or s.name ilike :c)
                             order by (upper(s.symbol)=upper(:q)) desc, (s.symbol ilike :p) desc, s.symbol limit :n""",
                    p=f"{q}%", c=f"%{q}%", q=q, n=limit)


@stocks.get("")
def list_stocks(exchange: str | None = None, sector: str | None = None):
    with service_tx() as conn:
        return rows(conn, """select s.symbol, s.name, e.code exchange, s.instrument_type, s.sector, s.industry, s.currency
                             from stocks s join exchanges e on e.id=s.exchange_id where s.is_active
                             and (cast(:ex as text) is null or e.code=:ex) and (cast(:sec as text) is null or s.sector=:sec)
                             order by e.id, s.instrument_type desc, s.symbol""", ex=exchange, sec=sector)


@stocks.get("/{symbol}")
def stock_detail(symbol: str, exchange: str | None = None):
    inst, meta = md.load_instrument(symbol, exchange)
    with service_tx() as conn:
        s = one(conn, """select s.symbol, s.name, s.isin, s.sector, s.industry, s.market_cap, s.fundamentals,
                                s.instrument_type, s.currency, e.code exchange, e.name exchange_name
                         from stocks s join exchanges e on e.id=s.exchange_id where s.id=:id""", id=inst.id)
    s["quote"] = _safe_quote(inst.symbol, inst.exchange)
    s["market_status"] = md.market_status(inst.timezone, meta["open_time"], meta["close_time"])
    return s


@stocks.get("/{symbol}/quote")
def quote(symbol: str, exchange: str | None = None):
    return md.get_quote(symbol, exchange)


@stocks.get("/{symbol}/bars")
def bars(symbol: str, interval: str = "1day", limit: int = Query(500, ge=10, le=5000), exchange: str | None = None):
    return md.get_bars(symbol, interval, limit, exchange)


@technical.get("/{symbol}")
def technical_analysis(symbol: str, interval: str = "1day", limit: int = Query(400, ge=60, le=2000)):
    return analyze(symbol, interval, limit)


@news.get("/{symbol}")
def stock_news(symbol: str, refresh: bool = False, limit: int = Query(30, le=100)):
    res = news_svc.refresh_news(symbol) if refresh else None
    return {"symbol": symbol.upper(), "refresh": res, "articles": news_svc.list_news(symbol, limit)}


@news.post("/{symbol}/refresh")
def refresh_news(symbol: str, user: CurrentUser = Depends(get_current_user)):
    return news_svc.refresh_news(symbol)
