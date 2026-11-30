"""Deterministic long-only daily backtester.

Look-ahead protection: signals use indicators computed from bars up to the close of
day t; orders fill at the OPEN of day t+1, adjusted by slippage. Costs are charged on
every fill. Same inputs + same stored bars => identical results (data_hash recorded).
Survivorship bias: the universe is today's listed instruments; delisted stocks are not
included, so results for any 'universe' selection are optimistic.
"""
from __future__ import annotations

import hashlib
from datetime import date

import numpy as np
import pandas as pd

from stockmind_ml import indicators as ind

STRATEGIES = {
    "sma_crossover": {"fast": 20, "slow": 50},
    "rsi_reversion": {"period": 14, "lower": 30, "upper": 55},
    "macd_crossover": {},
    "bollinger_reversion": {"period": 20, "k": 2.0},
    "custom": {"entry": [{"left": "rsi_14", "op": "<", "right": 30}],
               "exit": [{"left": "rsi_14", "op": ">", "right": 60}]},
}
OPS = {"<": np.less, ">": np.greater, "<=": np.less_equal, ">=": np.greater_equal}
ALLOWED = {"close", "open", "high", "low", "volume", "sma_20", "sma_50", "sma_200", "ema_12", "ema_26", "rsi_14",
           "macd", "macd_signal", "macd_hist", "bb_upper", "bb_lower", "bb_mid", "bb_pctb", "adx", "stoch_k",
           "stoch_d", "atr_14", "vwap_20", "volume_ratio"}


def _signals(df: pd.DataFrame, t: pd.DataFrame, strategy: str, p: dict) -> tuple[pd.Series, pd.Series]:
    c = df["close"]
    if strategy == "sma_crossover":
        f, s = ind.sma(c, int(p["fast"])), ind.sma(c, int(p["slow"]))
        return (f > s) & (f.shift() <= s.shift()), (f < s) & (f.shift() >= s.shift())
    if strategy == "rsi_reversion":
        r = ind.rsi(c, int(p.get("period", 14)))
        return r < float(p["lower"]), r > float(p["upper"])
    if strategy == "macd_crossover":
        return ((t["macd"] > t["macd_signal"]) & (t["macd"].shift() <= t["macd_signal"].shift()),
                (t["macd"] < t["macd_signal"]) & (t["macd"].shift() >= t["macd_signal"].shift()))
    if strategy == "bollinger_reversion":
        bb = ind.bollinger(c, int(p.get("period", 20)), float(p.get("k", 2.0)))
        return c < bb["bb_lower"], c > bb["bb_mid"]
    if strategy == "custom":
        frame = pd.concat([df, t], axis=1)

        def evaluate(conds: list[dict]) -> pd.Series:
            m = pd.Series(True, index=df.index)
            for cnd in conds:
                if cnd["left"] not in ALLOWED or cnd["op"] not in OPS:
                    raise ValueError(f"invalid condition {cnd}")
                right = frame[cnd["right"]] if isinstance(cnd["right"], str) else float(cnd["right"])
                if isinstance(cnd["right"], str) and cnd["right"] not in ALLOWED:
                    raise ValueError(f"invalid operand {cnd['right']}")
                m &= OPS[cnd["op"]](frame[cnd["left"]], right)
            return m.fillna(False)
        if not p.get("entry") or not p.get("exit"):
            raise ValueError("custom strategy needs entry and exit conditions")
        return evaluate(p["entry"]), evaluate(p["exit"])
    raise ValueError(f"unknown strategy {strategy}")


def run_backtest(bars: pd.DataFrame, strategy: str, params: dict, start: date, end: date,
                 initial_capital: float = 1_000_000, cost_bps: float = 10, slippage_bps: float = 5,
                 stop_loss_pct: float | None = None, take_profit_pct: float | None = None,
                 benchmark: pd.DataFrame | None = None) -> dict:
    p = {**STRATEGIES.get(strategy, {}), **(params or {})}
    full = bars.astype(float)
    t = ind.compute_all(full)                      # warm-up uses bars before `start` (no look-ahead)
    entry, exit_ = _signals(full, t, strategy, p)
    mask = (full.index.date >= start) & (full.index.date <= end)
    df, entry, exit_ = full[mask], entry[mask], exit_[mask]
    if len(df) < 20:
        raise ValueError("fewer than 20 bars in the selected range")
    cost, slip = cost_bps / 1e4, slippage_bps / 1e4
    cash, shares, entry_px = initial_capital, 0, 0.0
    trades, equity = [], []
    pending: str | None = None
    o, c, hi, lo = df["open"].values, df["close"].values, df["high"].values, df["low"].values
    for i, ts in enumerate(df.index):
        if pending == "buy" and shares == 0:
            px = o[i] * (1 + slip)
            n = int(cash // (px * (1 + cost)))
            if n > 0:
                cash -= n * px * (1 + cost)
                shares, entry_px = n, px
                trades.append({"entry_date": str(ts.date()), "entry_price": round(px, 4), "shares": n})
        elif pending == "sell" and shares > 0:
            px = o[i] * (1 - slip)
            _close(trades, ts, px, shares, cost, "signal")
            cash += shares * px * (1 - cost)
            shares = 0
        pending = None
        if shares > 0 and (stop_loss_pct or take_profit_pct):   # intrabar exits at the threshold price
            sl = entry_px * (1 - stop_loss_pct / 100) if stop_loss_pct else None
            tp = entry_px * (1 + take_profit_pct / 100) if take_profit_pct else None
            hit = ("stop_loss", min(o[i], sl)) if sl and lo[i] <= sl else ("take_profit", max(o[i], tp)) if tp and hi[i] >= tp else None
            if hit:
                px = hit[1] * (1 - slip)
                _close(trades, ts, px, shares, cost, hit[0])
                cash += shares * px * (1 - cost)
                shares = 0
        equity.append(cash + shares * c[i])
        if i < len(df) - 1:
            if shares == 0 and entry.iloc[i]:
                pending = "buy"
            elif shares > 0 and exit_.iloc[i]:
                pending = "sell"
    if shares > 0:   # mark open position; report as open trade
        trades[-1].update({"exit_date": None, "exit_price": None, "open": True,
                           "pnl": round(shares * (c[-1] * (1 - cost) - trades[-1]["entry_price"] * (1 + cost)), 2)})
    eq = pd.Series(equity, index=df.index)
    rets = eq.pct_change().dropna()
    years = max((df.index[-1] - df.index[0]).days / 365.25, 1e-9)
    closed = [tr for tr in trades if not tr.get("open")]
    wins = [tr for tr in closed if tr["pnl"] > 0]
    bench_ret = None
    if benchmark is not None and len(benchmark):
        b = benchmark["close"].astype(float)
        b = b[(b.index.date >= start) & (b.index.date <= end)]
        if len(b) > 1:
            bench_ret = float((b.iloc[-1] / b.iloc[0] - 1) * 100)
    bh = float((c[-1] / c[0] - 1) * 100)
    metrics = {
        "total_return_pct": float((eq.iloc[-1] / initial_capital - 1) * 100),
        "annualized_return_pct": float(((eq.iloc[-1] / initial_capital) ** (1 / years) - 1) * 100),
        "max_drawdown_pct": float((eq / eq.cummax() - 1).min() * 100),
        "sharpe_ratio": float(rets.mean() / rets.std() * np.sqrt(252)) if rets.std() > 0 else None,
        "volatility_annualized_pct": float(rets.std() * np.sqrt(252) * 100),
        "win_rate_pct": float(len(wins) / len(closed) * 100) if closed else None,
        "number_of_trades": len(trades), "closed_trades": len(closed),
        "buy_and_hold_return_pct": bh, "benchmark_return_pct": bench_ret,
        "final_equity": float(eq.iloc[-1]), "bars": len(df),
    }
    data_hash = hashlib.sha256(pd.util.hash_pandas_object(full).values.tobytes()).hexdigest()[:16]
    return {"params": p, "metrics": metrics, "trades": trades, "data_hash": data_hash,
            "equity_curve": [{"time": int(ts.timestamp()), "value": round(v, 2)} for ts, v in eq.items()],
            "assumptions": {"fill": "next bar open ± slippage", "cost_bps": cost_bps, "slippage_bps": slippage_bps,
                            "sizing": "all available cash, whole shares, long-only",
                            "survivorship": "universe = currently listed instruments (optimistic bias)"}}


def _close(trades, ts, px, shares, cost, reason):
    tr = trades[-1]
    tr.update({"exit_date": str(ts.date()), "exit_price": round(px, 4), "exit_reason": reason,
               "pnl": round(shares * (px * (1 - cost) - tr["entry_price"] * (1 + cost)), 2),
               "return_pct": round((px * (1 - cost)) / (tr["entry_price"] * (1 + cost)) * 100 - 100, 3)})
