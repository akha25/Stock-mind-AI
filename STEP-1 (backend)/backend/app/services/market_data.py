"""Market data service: provider fallback, caching, labelling, persistence."""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text

from ..core.config import get_settings
from ..core.db import one, rows, service_tx
from ..core.infra import cache_get, cache_set
from .providers.adapters import AlphaVantage, Finnhub, TwelveData
from .providers.base import INTERVALS, Bar, Instrument, Provider, ProviderError, ProviderRateLimited, Quote

NEG_TTL = 300          # remember "provider can't serve this symbol" for 5 minutes
CLOSED_QUOTE_TTL = 900  # end-of-day quotes don't change while the market is closed


def _try(p: Provider, inst: Instrument, kind: str, fn):
    """Call a provider unless it recently failed for this symbol; remember non-rate-limit failures."""
    neg = f"neg:{p.name}:{inst.exchange}:{inst.symbol}:{kind}"
    if (msg := cache_get(neg)):
        raise ProviderError(f"{msg} (cached)")
    try:
        return fn()
    except ProviderRateLimited:
        raise
    except ProviderError as e:
        if p.configured:   # "no key set" is checked locally for free; only cache real provider refusals
            cache_set(neg, str(e)[:200], NEG_TTL)
        cache_set(f"provider_err:{p.name}", str(e)[:200], 3600)
        raise

log = logging.getLogger("market_data")


@lru_cache
def providers() -> dict[str, Provider]:
    s = get_settings()
    return {
        "twelvedata": TwelveData(s.twelvedata_api_key, s.twelvedata_rpm),
        "alphavantage": AlphaVantage(s.alphavantage_api_key, s.alphavantage_rpm),
        "finnhub": Finnhub(s.finnhub_api_key, s.finnhub_rpm),
    }


def provider_chain(inst: Instrument) -> list[Provider]:
    s = get_settings()
    order = (s.provider_priority_in if inst.market == "IN" else s.provider_priority_us).split(",")
    return [providers()[n.strip()] for n in order if n.strip() in providers()]


# ---------------------------------------------------------------------------
# Instruments & market hours
# ---------------------------------------------------------------------------
INSTRUMENT_SQL = """
select s.id, s.symbol, e.code as exchange, s.currency, e.timezone, s.instrument_type, s.provider_symbols,
       e.open_time, e.close_time
from public.stocks s join public.exchanges e on e.id = s.exchange_id
"""


def load_instrument(symbol: str, exchange: str | None = None) -> tuple[Instrument, dict]:
    q = INSTRUMENT_SQL + " where upper(s.symbol) = upper(:sym) and s.is_active"
    params = {"sym": symbol}
    if exchange:
        q += " and e.code = upper(:ex)"
        params["ex"] = exchange
    q += " order by case e.code when 'NSE' then 0 when 'NASDAQ' then 1 when 'NYSE' then 2 else 3 end limit 1"
    with service_tx() as conn:
        r = one(conn, q, **params)
    if not r:
        raise HTTPException(404, f"Unknown symbol {symbol}")
    inst = Instrument(id=r["id"], symbol=r["symbol"], exchange=r["exchange"], currency=r["currency"],
                      timezone=r["timezone"], instrument_type=r["instrument_type"],
                      provider_symbols=r["provider_symbols"] or {})
    return inst, r


def market_status(tz: str, open_t: time, close_t: time, now: datetime | None = None) -> dict:
    """Regular-session status from exchange hours (weekends closed). Exchange holidays
    are not hard-coded; when a provider reports is_market_open it takes precedence."""
    now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tz))
    is_weekday = now.weekday() < 5
    is_open = is_weekday and open_t <= now.time() <= close_t
    nxt = now
    if is_open:
        nxt_change = now.replace(hour=close_t.hour, minute=close_t.minute, second=0, microsecond=0)
    else:
        if now.time() > close_t or not is_weekday:
            nxt = now + timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        nxt_change = nxt.replace(hour=open_t.hour, minute=open_t.minute, second=0, microsecond=0)
    return {"is_open": is_open, "local_time": now.isoformat(), "next_change": nxt_change.isoformat(),
            "session": "regular" if is_open else "closed"}


STALE_AFTER = timedelta(days=5)   # longer than any weekend + holiday gap


def is_stale(as_of: datetime) -> bool:
    return datetime.now(timezone.utc) - as_of > STALE_AFTER


def label_quote(q: Quote, status: dict) -> Quote:
    is_open = q.market_open if q.market_open is not None else status["is_open"]
    age = (datetime.now(timezone.utc) - q.as_of).total_seconds()
    if not is_open:
        q.data_type = "end_of_day"
    elif age <= 120:
        q.data_type = "real_time"
    else:
        q.data_type = "delayed"
    q.market_open = is_open
    return q


# ---------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------
def get_quote(symbol: str, exchange: str | None = None, persist: bool = True) -> dict:
    inst, meta = load_instrument(symbol, exchange)
    key = f"quote:{inst.exchange}:{inst.symbol}"
    cached = cache_get(key)
    if cached:
        return {**cached, "cached": True}
    status = market_status(inst.timezone, meta["open_time"], meta["close_time"])
    errors: list[str] = []
    for p in provider_chain(inst):
        try:
            q = label_quote(_try(p, inst, "quote", lambda: p.quote(inst)), status)
        except ProviderError as e:
            errors.append(f"{p.name}: {e}")
            continue
        _fill_52w(inst, q)
        out = {"symbol": inst.symbol, "exchange": inst.exchange, "currency": inst.currency, **q.dict(),
               "market_status": status, "stale": is_stale(q.as_of)}
        cache_set(key, out, CLOSED_QUOTE_TTL if q.data_type == "end_of_day" else get_settings().quote_cache_seconds)
        if persist:
            _save_snapshot(inst, q)
        return {**out, "cached": False}
    # No live provider succeeded: serve the last stored snapshot, clearly labelled.
    with service_tx() as conn:
        snap = one(conn, "select * from public.market_snapshots where stock_id=:id order by as_of desc limit 1",
                   id=inst.id)
    if snap:
        return {"symbol": inst.symbol, "exchange": inst.exchange, "currency": inst.currency,
                **{k: (float(v) if hasattr(v, "is_nan") else v) for k, v in snap.items() if k not in ("id", "stock_id")},
                "data_type": "end_of_day" if snap["data_type"] == "end_of_day" else "delayed",
                "stale": True, "provider_errors": errors, "market_status": status}
    raise HTTPException(503, {"message": "No market data provider could supply this quote", "errors": errors})


def _fill_52w(inst: Instrument, q: Quote) -> None:
    if q.week52_high is not None and q.week52_low is not None:
        return
    with service_tx() as conn:
        r = one(conn, """select max(high) hi, min(low) lo from public.historical_prices
                         where stock_id=:id and interval='1day' and ts > now() - interval '365 days'""", id=inst.id)
    if r and r["hi"] is not None:
        q.week52_high = q.week52_high or float(r["hi"])
        q.week52_low = q.week52_low or float(r["lo"])


def _save_snapshot(inst: Instrument, q: Quote) -> None:
    try:
        with service_tx() as conn:
            conn.execute(text("""
              insert into public.market_snapshots(stock_id, price, open, day_high, day_low, prev_close, change,
                change_pct, volume, week52_high, week52_low, data_type, provider, as_of)
              values (:sid,:price,:open,:day_high,:day_low,:prev_close,:change,:change_pct,:volume,:week52_high,
                :week52_low,:data_type,:provider,:as_of)
              on conflict (stock_id, provider, as_of) do update set price=excluded.price, volume=excluded.volume,
                data_type=excluded.data_type, fetched_at=now()"""),
                         {"sid": inst.id, **q.dict()})
    except Exception:  # snapshot persistence must never break a quote response
        log.exception("snapshot persist failed")


# ---------------------------------------------------------------------------
# Bars
# ---------------------------------------------------------------------------
def fetch_and_store_bars(inst: Instrument, interval: str, outputsize: int = 500) -> tuple[list[Bar], str]:
    errors = []
    for p in provider_chain(inst):
        try:
            bars = _try(p, inst, f"bars:{interval}", lambda: p.bars(inst, interval, outputsize))
        except ProviderError as e:
            errors.append(f"{p.name}: {e}")
            continue
        if not bars:
            errors.append(f"{p.name}: no bars")
            continue
        store_bars(inst.id, interval, bars, p.name)
        return bars, p.name
    raise ProviderError("; ".join(errors) or "no providers configured")


def store_bars(stock_id: int, interval: str, bars: list[Bar], provider: str) -> int:
    payload = [{"sid": stock_id, "iv": interval, "ts": b.ts, "o": b.open, "h": b.high, "l": b.low, "c": b.close,
                "v": b.volume, "p": provider} for b in bars]
    with service_tx() as conn:
        for i in range(0, len(payload), 1000):
            conn.execute(text("""
              insert into public.historical_prices(stock_id, interval, ts, open, high, low, close, volume, provider)
              values (:sid,:iv,:ts,:o,:h,:l,:c,:v,:p)
              on conflict (stock_id, interval, ts) do update set open=excluded.open, high=excluded.high,
                low=excluded.low, close=excluded.close, volume=excluded.volume, provider=excluded.provider"""),
                         payload[i:i + 1000])
    return len(payload)


def get_bars(symbol: str, interval: str = "1day", limit: int = 500, exchange: str | None = None,
             refresh: bool = True) -> dict:
    if interval not in INTERVALS:
        raise HTTPException(422, f"interval must be one of {INTERVALS}")
    inst, _ = load_instrument(symbol, exchange)
    key = f"bars:{inst.exchange}:{inst.symbol}:{interval}:{limit}"
    if refresh and not cache_get(key):
        try:
            _, prov = fetch_and_store_bars(inst, interval, limit)
            cache_set(key, {"provider": prov}, get_settings().bars_cache_seconds if interval != "1min" else 60)
        except ProviderError as e:
            log.warning("bars refresh failed", extra={"provider": str(e)[:200]})
    with service_tx() as conn:
        data = rows(conn, """select ts, open, high, low, close, volume, provider from public.historical_prices
                             where stock_id=:id and interval=:iv order by ts desc limit :n""",
                    id=inst.id, iv=interval, n=limit)
    data.reverse()
    if not data:
        raise HTTPException(503, f"No {interval} data available for {inst.symbol} from configured providers")
    return {"symbol": inst.symbol, "exchange": inst.exchange, "currency": inst.currency, "interval": interval,
            "data_type": "historical", "provider": data[-1]["provider"],
            "bars": [{"time": int(r["ts"].timestamp()), "open": float(r["open"]), "high": float(r["high"]),
                      "low": float(r["low"]), "close": float(r["close"]),
                      "volume": int(r["volume"]) if r["volume"] is not None else None} for r in data]}


def provider_status() -> list[dict]:
    out = []
    for name, p in providers().items():
        out.append({"provider": name, "configured": p.configured, "rate_limit_per_min": p.rpm,
                    "last_error": cache_get(f"provider_err:{name}")})
    return out
