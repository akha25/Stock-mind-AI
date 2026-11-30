"""Feature engineering with strict causality.

Row t features use bars <= t only. Target for horizon h at row t is
log(close[t+h] / close[t]); the last h rows therefore have no target and are
never used for training. Walk-forward splits purge h rows between train and test.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind

BASE_FEATURES = [
    "ret_1", "ret_3", "ret_5", "ret_10", "ret_20", "vol_10", "vol_20", "vol_ratio_10_60",
    "rsi_14", "macd_hist_n", "macd_n", "bb_pctb", "bb_width", "atr_n", "adx", "di_spread",
    "stoch_k", "dist_sma20", "dist_sma50", "dist_sma200", "dist_vwap20", "volume_z20", "hl_range",
]
INDEX_FEATURES = ["idx_ret_1", "idx_ret_5", "idx_vol_20", "rel_ret_5"]
SENTIMENT_FEATURES = ["sent_3d", "news_count_3d"]


def build_features(bars: pd.DataFrame, index_bars: pd.DataFrame | None = None,
                   sentiment: pd.DataFrame | None = None) -> tuple[pd.DataFrame, list[str]]:
    df = bars[["open", "high", "low", "close", "volume"]].astype(float).copy()
    c = df["close"]
    lr = np.log(c).diff()
    t = ind.compute_all(df)
    f = pd.DataFrame(index=df.index)
    for k in (1, 3, 5, 10, 20):
        f[f"ret_{k}"] = np.log(c / c.shift(k))
    f["vol_10"] = lr.rolling(10).std()
    f["vol_20"] = lr.rolling(20).std()
    f["vol_ratio_10_60"] = f["vol_10"] / lr.rolling(60).std()
    f["rsi_14"] = t["rsi_14"] / 100.0
    f["macd_hist_n"] = t["macd_hist"] / c
    f["macd_n"] = t["macd"] / c
    f["bb_pctb"] = t["bb_pctb"]
    f["bb_width"] = t["bb_width"]
    f["atr_n"] = t["atr_14"] / c
    f["adx"] = t["adx"] / 100.0
    f["di_spread"] = (t["plus_di"] - t["minus_di"]) / 100.0
    f["stoch_k"] = t["stoch_k"] / 100.0
    f["dist_sma20"] = c / t["sma_20"] - 1
    f["dist_sma50"] = c / t["sma_50"] - 1
    f["dist_sma200"] = c / t["sma_200"] - 1
    f["dist_vwap20"] = c / t["vwap_20"] - 1
    v = df["volume"].replace(0, np.nan)
    f["volume_z20"] = (np.log(v) - np.log(v).rolling(20).mean()) / np.log(v).rolling(20).std()
    f["hl_range"] = (df["high"] - df["low"]) / c
    names = list(BASE_FEATURES)

    if index_bars is not None and len(index_bars):
        ic = index_bars["close"].astype(float).reindex(df.index).ffill()
        ilr = np.log(ic).diff()
        f["idx_ret_1"] = ilr
        f["idx_ret_5"] = np.log(ic / ic.shift(5))
        f["idx_vol_20"] = ilr.rolling(20).std()
        f["rel_ret_5"] = f["ret_5"] - f["idx_ret_5"]
        names += INDEX_FEATURES

    if sentiment is not None and len(sentiment):
        s = sentiment.reindex(df.index).fillna(0.0)
        f["sent_3d"] = s["score"].rolling(3, min_periods=1).mean()
        f["news_count_3d"] = s["count"].rolling(3, min_periods=1).sum()
        names += SENTIMENT_FEATURES

    f = f.replace([np.inf, -np.inf], np.nan)
    return f[names], names


def make_target(close: pd.Series, h: int) -> pd.Series:
    return np.log(close.shift(-h) / close)
