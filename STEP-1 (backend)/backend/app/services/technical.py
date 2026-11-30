"""Technical analysis: indicator series, latest snapshot, plain-language explanation."""
from __future__ import annotations

import json

import math

import pandas as pd
from sqlalchemy import text

from stockmind_ml import indicators as ind

from ..core.db import service_tx
from .market_data import get_bars


def bars_frame(bars: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(bars)
    df["ts"] = pd.to_datetime(df["time"], unit="s", utc=True)
    return df.set_index("ts")[["open", "high", "low", "close", "volume"]].astype(float)


def _f(v) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 4)


def analyze(symbol: str, interval: str = "1day", limit: int = 400, refresh: bool = True) -> dict:
    data = get_bars(symbol, interval, limit, refresh=refresh)
    df = bars_frame(data["bars"])
    if len(df) < 30:
        return {**{k: data[k] for k in ("symbol", "exchange", "interval")}, "error": "not enough bars"}
    t = ind.compute_all(df)
    last = t.iloc[-1]
    close = float(df["close"].iloc[-1])
    sr = ind.support_resistance(df)
    latest = {k: _f(last[k]) for k in t.columns}
    signals = explain(close, latest, sr)
    series = {k: [{"time": int(ts.timestamp()), "value": _f(v)} for ts, v in t[k].tail(250).items() if _f(v) is not None]
              for k in ("sma_20", "sma_50", "sma_200", "ema_12", "ema_26", "bb_upper", "bb_lower", "bb_mid", "rsi_14",
                        "macd", "macd_signal", "macd_hist", "vwap", "atr_14", "adx", "stoch_k", "stoch_d")}
    with service_tx() as conn:
        sid = conn.execute(text("select s.id from stocks s join exchanges e on e.id=s.exchange_id "
                                "where s.symbol=:s and e.code=:e"), {"s": data["symbol"], "e": data["exchange"]}).scalar()
        conn.execute(text("""insert into technical_indicators(stock_id, interval, ts, values) values (:sid,:iv,:ts,:v)
                             on conflict (stock_id, interval, ts) do update set values=excluded.values"""),
                     {"sid": sid, "iv": interval, "ts": df.index[-1].to_pydatetime(),
                      "v": json.dumps(latest)})
    return {"symbol": data["symbol"], "exchange": data["exchange"], "interval": interval, "close": close,
            "as_of": df.index[-1].isoformat(), "latest": latest, "support_resistance": sr,
            "volume_analysis": volume_analysis(df), "signals": signals, "series": series,
            "disclaimer": "Indicators describe past price behaviour. They are not predictions or advice."}


def volume_analysis(df: pd.DataFrame) -> dict:
    v = df["volume"]
    avg20 = float(v.tail(20).mean())
    last = float(v.iloc[-1])
    ret = df["close"].pct_change()
    up_vol = float(v.tail(20)[ret.tail(20) > 0].sum())
    dn_vol = float(v.tail(20)[ret.tail(20) < 0].sum())
    return {"last_volume": last, "avg_volume_20": avg20, "relative_volume": round(last / avg20, 2) if avg20 else None,
            "up_down_volume_ratio_20": round(up_vol / dn_vol, 2) if dn_vol else None}


def explain(close: float, x: dict, sr: dict) -> list[dict]:
    out = []

    def add(name, stance, text_):
        out.append({"indicator": name, "stance": stance, "explanation": text_})

    r = x.get("rsi_14")
    if r is not None:
        if r >= 70:
            add("RSI (14)", "caution", f"RSI is {r:.1f}, above 70: momentum is strong but the stock is often considered overbought at these levels.")
        elif r <= 30:
            add("RSI (14)", "caution", f"RSI is {r:.1f}, below 30: selling pressure has been heavy; often considered oversold.")
        else:
            add("RSI (14)", "neutral", f"RSI is {r:.1f}, in the neutral 30–70 band.")
    m, s = x.get("macd"), x.get("macd_signal")
    if m is not None and s is not None:
        add("MACD", "bullish" if m > s else "bearish",
            f"MACD ({m:.2f}) is {'above' if m > s else 'below'} its signal line ({s:.2f}), indicating "
            f"{'improving' if m > s else 'weakening'} short-term momentum.")
    for k, label in (("sma_50", "50-day SMA"), ("sma_200", "200-day SMA")):
        v = x.get(k)
        if v:
            add(label, "bullish" if close > v else "bearish",
                f"Price is {abs(close / v - 1) * 100:.1f}% {'above' if close > v else 'below'} the {label} ({v:.2f}).")
    if x.get("sma_50") and x.get("sma_200"):
        golden = x["sma_50"] > x["sma_200"]
        add("Trend (50 vs 200)", "bullish" if golden else "bearish",
            f"The 50-day average is {'above' if golden else 'below'} the 200-day average — a longer-term "
            f"{'uptrend' if golden else 'downtrend'} structure.")
    a = x.get("adx")
    if a is not None:
        add("ADX", "neutral", f"ADX is {a:.1f}: {'a strong' if a >= 25 else 'a weak or no'} trend in either direction.")
    b = x.get("bb_pctb")
    if b is not None:
        pos = "near the upper band" if b > 0.9 else "near the lower band" if b < 0.1 else "inside the bands"
        add("Bollinger Bands", "neutral", f"Price is {pos} (%B = {b:.2f}); band width {x.get('bb_width') or 0:.3f}.")
    k = x.get("stoch_k")
    if k is not None:
        add("Stochastic", "caution" if k > 80 or k < 20 else "neutral",
            f"%K is {k:.1f}{' (overbought zone)' if k > 80 else ' (oversold zone)' if k < 20 else ''}.")
    at = x.get("atr_14")
    if at:
        add("ATR (14)", "neutral", f"Average daily range is {at:.2f} ({at / close * 100:.1f}% of price) — a volatility gauge.")
    if sr["support"]:
        add("Support", "neutral", f"Nearest swing support around {sr['support'][0]['level']:.2f}.")
    if sr["resistance"]:
        add("Resistance", "neutral", f"Nearest swing resistance around {sr['resistance'][0]['level']:.2f}.")
    return out
