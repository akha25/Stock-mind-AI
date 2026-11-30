"""Technical indicators (pandas). All indicators at row t use data up to and including t only."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(dn != 0, 100.0).where(up.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "macd_signal": sig, "macd_hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    return pd.DataFrame({"bb_mid": mid, "bb_upper": upper, "bb_lower": lower,
                         "bb_pctb": (close - lower) / (upper - lower), "bb_width": (upper - lower) / mid})


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    pdi = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    mdi = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return pd.DataFrame({"adx": dx.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(), "plus_di": pdi, "minus_di": mdi})


def stochastic(df: pd.DataFrame, n: int = 14, d: int = 3) -> pd.DataFrame:
    lo = df["low"].rolling(n, min_periods=n).min()
    hi = df["high"].rolling(n, min_periods=n).max()
    k = 100 * (df["close"] - lo) / (hi - lo).replace(0, np.nan)
    return pd.DataFrame({"stoch_k": k, "stoch_d": k.rolling(d, min_periods=d).mean()})


def vwap(df: pd.DataFrame, n: int | None = None) -> pd.Series:
    """Rolling VWAP over n bars (n=None: session-anchored for intraday, cumulative otherwise)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    vol = df["volume"].fillna(0)
    if n:
        return (tp * vol).rolling(n, min_periods=n).sum() / vol.rolling(n, min_periods=n).sum().replace(0, np.nan)
    if isinstance(df.index, pd.DatetimeIndex) and (df.index[1:] - df.index[:-1]).min() < pd.Timedelta(days=1):
        day = df.index.date
        return (tp * vol).groupby(day).cumsum() / vol.groupby(day).cumsum().replace(0, np.nan)
    return (tp * vol).cumsum() / vol.cumsum().replace(0, np.nan)


def support_resistance(df: pd.DataFrame, window: int = 5, lookback: int = 120, max_levels: int = 3) -> dict:
    """Swing-pivot levels from the last `lookback` bars, clustered within 1.5%."""
    d = df.tail(lookback)
    highs, lows = d["high"].values, d["low"].values
    piv_hi, piv_lo = [], []
    for i in range(window, len(d) - window):
        if highs[i] == highs[i - window:i + window + 1].max():
            piv_hi.append(highs[i])
        if lows[i] == lows[i - window:i + window + 1].min():
            piv_lo.append(lows[i])
    last = float(d["close"].iloc[-1])

    def cluster(levels: list[float]) -> list[dict]:
        groups: list[list[float]] = []
        for lv in sorted(levels):
            if groups and abs(lv - np.mean(groups[-1])) / lv < 0.015:
                groups[-1].append(lv)
            else:
                groups.append([lv])
        return [{"level": round(float(np.mean(g)), 4), "touches": len(g)} for g in groups]

    res = sorted([c for c in cluster(piv_hi) if c["level"] > last], key=lambda c: c["level"])[:max_levels]
    sup = sorted([c for c in cluster(piv_lo) if c["level"] < last], key=lambda c: -c["level"])[:max_levels]
    return {"support": sup, "resistance": res}


def compute_all(df: pd.DataFrame) -> pd.DataFrame:
    """df: index=timestamp, columns open/high/low/close/volume (floats)."""
    c = df["close"]
    out = pd.DataFrame(index=df.index)
    out["sma_20"], out["sma_50"], out["sma_200"] = sma(c, 20), sma(c, 50), sma(c, 200)
    out["ema_12"], out["ema_26"] = ema(c, 12), ema(c, 26)
    out["rsi_14"] = rsi(c, 14)
    out = out.join(macd(c)).join(bollinger(c)).join(adx(df)).join(stochastic(df))
    out["atr_14"] = atr(df)
    out["vwap"] = vwap(df)
    out["vwap_20"] = vwap(df, 20)
    out["volume_sma_20"] = sma(df["volume"].astype(float), 20)
    out["volume_ratio"] = df["volume"] / out["volume_sma_20"]
    return out
