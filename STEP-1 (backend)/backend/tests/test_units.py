"""Pure unit tests: indicators, ML causality/leakage, backtester, provider parsing & fallback."""
from datetime import date, datetime, timezone

import httpx
import numpy as np
import pandas as pd
import pytest
import respx

from stockmind_ml import indicators as ind
from stockmind_ml.evaluate import walk_forward
from stockmind_ml.features import build_features, make_target

from app.services.backtest import run_backtest
from app.services.providers.adapters import AlphaVantage, Finnhub, TwelveData
from app.services.providers.base import Bar, Instrument, ProviderError, validate_bars


def synthetic_bars(n=1500, seed=0) -> pd.DataFrame:
    """Synthetic OHLCV for unit tests only (never shown to users)."""
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n)))
    o = c * (1 + rng.normal(0, 0.003, n))
    hi = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.005, n)))
    lo = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.005, n)))
    idx = pd.bdate_range("2015-01-01", periods=n, tz="UTC")
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": rng.integers(1e5, 1e6, n)}, index=idx)


def test_sma_ema_rsi_known_values():
    s = pd.Series(np.arange(1, 21, dtype=float))
    assert ind.sma(s, 5).iloc[-1] == 18.0
    assert ind.rsi(s, 14).iloc[-1] == 100.0                      # monotonic rise
    assert ind.rsi(pd.Series(np.arange(20, 0, -1.0)), 14).iloc[-1] == pytest.approx(0.0)
    e = ind.ema(pd.Series([1.0] * 30), 10)
    assert e.iloc[-1] == pytest.approx(1.0)


def test_macd_bollinger_stoch_relationships():
    df = synthetic_bars(400)
    m = ind.macd(df["close"])
    assert np.allclose(m["macd_hist"].dropna(), (m["macd"] - m["macd_signal"]).dropna())
    bb = ind.bollinger(df["close"]).dropna()
    assert (bb["bb_upper"] >= bb["bb_mid"]).all() and (bb["bb_mid"] >= bb["bb_lower"]).all()
    st = ind.stochastic(df).dropna()
    assert st["stoch_k"].between(0, 100).all()
    a = ind.adx(df).dropna()
    assert a["adx"].between(0, 100).all()


def test_features_are_causal():
    """Changing the future must not change features at earlier rows."""
    df = synthetic_bars(800)
    X1, _ = build_features(df)
    df2 = df.copy()
    df2.iloc[600:, :4] *= 1.5
    X2, _ = build_features(df2)
    pd.testing.assert_frame_equal(X1.iloc[:600], X2.iloc[:600])


def test_target_is_forward_return_and_last_h_rows_unlabelled():
    df = synthetic_bars(100)
    y = make_target(df["close"], 5)
    assert y.iloc[-5:].isna().all()
    assert y.iloc[0] == pytest.approx(np.log(df["close"].iloc[5] / df["close"].iloc[0]))


def test_walk_forward_purges_and_tests_only_unseen_rows():
    df = synthetic_bars(1500)
    X, _ = build_features(df)
    y = make_target(df["close"], 5)
    wf = walk_forward(X, y, df["close"], 5, n_folds=2, models=["linear_regression"], log=lambda *_: None)
    for f in wf["folds"]:
        assert f["calibration"][1] < f["test"][0]
    r = wf["results"]["linear_regression"]
    assert r["n"] == 2 * 126 and 0 <= r["interval_coverage"] <= 1
    # on a pure random walk no model should look skilful by a wide margin
    assert r["skill_vs_random_walk_pct"] < 5


def test_backtest_no_lookahead_and_determinism():
    df = synthetic_bars(900)
    a = run_backtest(df, "rsi_reversion", {}, date(2016, 1, 1), date(2018, 6, 1), 100000)
    b = run_backtest(df, "rsi_reversion", {}, date(2016, 1, 1), date(2018, 6, 1), 100000)
    assert a["metrics"] == b["metrics"]
    cut = pd.Timestamp("2017-06-01", tz="UTC")
    df2 = df.copy()
    df2.loc[df2.index > cut, ["open", "high", "low", "close"]] *= 2
    c = run_backtest(df2, "rsi_reversion", {}, date(2016, 1, 1), date(2018, 6, 1), 100000)
    before = [t for t in a["trades"] if t["entry_date"] < "2017-06-01" and (t.get("exit_date") or "9") < "2017-06-01"]
    assert before == [t for t in c["trades"] if t["entry_date"] < "2017-06-01" and (t.get("exit_date") or "9") < "2017-06-01"]


def test_validate_bars_drops_bad_rows():
    t = datetime(2024, 1, 1, tzinfo=timezone.utc)
    good = Bar(t, 10, 11, 9, 10.5, 100)
    bad_hi = Bar(t.replace(day=2), 10, 9, 8, 10, 100)           # high < open
    neg = Bar(t.replace(day=3), -1, 11, 9, 10, 100)
    dup = Bar(t, 10, 12, 9, 11, 100)
    out = validate_bars([good, bad_hi, neg, dup])
    assert len(out) == 1 and out[0].close == 11


INST = Instrument(1, "AAPL", "NASDAQ", "USD", "America/New_York", "equity",
                  {"twelvedata": "AAPL", "alphavantage": "AAPL", "finnhub": "AAPL"})


@respx.mock
def test_provider_parsing_and_errors():
    respx.get("https://api.twelvedata.com/quote").mock(return_value=httpx.Response(200, json={
        "close": "101.5", "open": "100", "high": "102", "low": "99", "previous_close": "100", "change": "1.5",
        "percent_change": "1.5", "volume": "1000", "timestamp": 1700000000, "is_market_open": False,
        "fifty_two_week": {"high": "120", "low": "80"}}))
    q = TwelveData("k").quote(INST)
    assert q.price == 101.5 and q.week52_high == 120 and q.provider == "twelvedata"
    respx.get("https://www.alphavantage.co/query").mock(return_value=httpx.Response(200, json={"Note": "limit"}))
    with pytest.raises(ProviderError):
        AlphaVantage("k").quote(INST)
    respx.get("https://finnhub.io/api/v1/quote").mock(return_value=httpx.Response(200, json={
        "c": 50, "o": 49, "h": 51, "l": 48, "pc": 49.5, "d": 0.5, "dp": 1.01, "t": 1700000000}))
    assert Finnhub("k").quote(INST).price == 50
    assert not TwelveData("").configured


@respx.mock
def test_provider_fallback(monkeypatch):
    from app.services import market_data as md
    respx.get("https://api.twelvedata.com/quote").mock(return_value=httpx.Response(500))
    respx.get("https://finnhub.io/api/v1/quote").mock(return_value=httpx.Response(200, json={
        "c": 50, "o": 49, "h": 51, "l": 48, "pc": 49.5, "d": 0.5, "dp": 1.01, "t": 1700000000}))
    chain = [TwelveData("k"), Finnhub("k")]
    monkeypatch.setattr(md, "provider_chain", lambda inst: chain)
    monkeypatch.setattr(md, "cache_get", lambda k: None)
    monkeypatch.setattr(md, "cache_set", lambda *a, **k: None)   # mocked quotes must never reach a cache
    monkeypatch.setattr(md, "_save_snapshot", lambda *a: None)
    monkeypatch.setattr("time.sleep", lambda s: None)
    q = md.get_quote("AAPL", persist=False)
    assert q["provider"] == "finnhub" and q["price"] == 50 and q["data_type"] in ("end_of_day", "delayed", "real_time")


def test_market_status_weekend_closed():
    from datetime import time
    from app.services.market_data import market_status
    sat = datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)   # Saturday 11:30 IST
    assert market_status("Asia/Kolkata", time(9, 15), time(15, 30), sat)["is_open"] is False
    mon = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)   # Monday 11:30 IST
    assert market_status("Asia/Kolkata", time(9, 15), time(15, 30), mon)["is_open"] is True


def test_rate_limit_buckets_per_session_not_shared_proxy_ip(monkeypatch):
    from starlette.requests import Request
    from app import main
    seen = []
    monkeypatch.setattr(main, "hit_limit", lambda bucket, limit: (seen.append(bucket) or (False, limit)))

    def req(cookie=None, xff=None):
        headers = [(b"cookie", f"sm_access={cookie}".encode())] if cookie else []
        if xff:
            headers.append((b"x-forwarded-for", xff.encode()))
        return Request({"type": "http", "method": "GET", "path": "/api/x", "headers": headers, "client": ("127.0.0.1", 1)})
    main._rate_limited(req("tokenA"), "/api/x")
    main._rate_limited(req("tokenB"), "/api/x")
    main._rate_limited(req(xff="9.9.9.9"), "/api/x")
    assert seen[0] != seen[1] and seen[0].startswith("api:s:")
    assert seen[2] == "api:ip:127.0.0.1"          # XFF ignored unless TRUST_FORWARDED_FOR


def test_old_quote_is_flagged_stale():
    from datetime import timedelta
    from app.services.market_data import is_stale
    assert is_stale(datetime.now(timezone.utc) - timedelta(days=30))
    assert not is_stale(datetime.now(timezone.utc) - timedelta(hours=20))
