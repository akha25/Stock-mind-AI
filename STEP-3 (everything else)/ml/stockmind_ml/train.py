"""Train, evaluate (walk-forward) and publish predictions.

python -m stockmind_ml.train --symbol AAPL --horizons 1 3 5 10 30 [--exchange NASDAQ] [--index-symbol NIFTY50]

Steps per horizon:
  1. Build causal features from stored daily bars (historical_prices).
  2. Walk-forward out-of-sample evaluation of all models + random-walk baselines.
  3. Fit production models on every labelled row.
  4. Predict from the latest bar; intervals from walk-forward residual quantiles.
  5. Persist artifact, model_versions rows (with honest metrics), predictions rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import psycopg
from psycopg.types.json import Jsonb

from .evaluate import ALPHA, walk_forward
from .features import build_features, make_target
from .models import MODEL_NAMES, ensemble_weights, make_model

HORIZONS = [1, 3, 5, 10, 30]
ROOT = Path(__file__).resolve().parents[1]


def db_url() -> str:
    return os.environ.get("ML_DATABASE_URL") or os.environ.get(
        "DATABASE_URL", "postgresql://stockmind_api:local-api@127.0.0.1:54322/stockmind").replace("postgresql+psycopg://", "postgresql://")


def connect() -> psycopg.Connection:
    conn = psycopg.connect(db_url())
    conn.execute("set role service_role")
    return conn


def load_stock(conn, symbol: str, exchange: str | None) -> dict:
    q = ("select s.id, s.symbol, e.code exchange, s.currency from stocks s join exchanges e on e.id=s.exchange_id "
         "where upper(s.symbol)=upper(%s)" + (" and e.code=upper(%s)" if exchange else "") + " limit 1")
    r = conn.execute(q, (symbol, exchange) if exchange else (symbol,)).fetchone()
    if not r:
        raise SystemExit(f"unknown symbol {symbol}")
    return {"id": r[0], "symbol": r[1], "exchange": r[2], "currency": r[3]}


def load_bars(conn, stock_id: int, max_rows: int | None = None) -> pd.DataFrame:
    cur = conn.execute("select ts, open, high, low, close, volume from historical_prices "
                       "where stock_id=%s and interval='1day' order by ts", (stock_id,))
    df = pd.DataFrame(cur.fetchall(), columns=["ts", "open", "high", "low", "close", "volume"])
    if df.empty:
        return df
    df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.tz_localize(None).dt.normalize()
    df = df.set_index("ts").astype(float)
    return df.tail(max_rows) if max_rows else df


def load_sentiment(conn, stock_id: int) -> pd.DataFrame | None:
    cur = conn.execute("""select date_trunc('day', a.published_at) d, avg(s.score), count(*)
                          from news_sentiment s join news_articles a on a.id=s.article_id
                          where s.stock_id=%s group by 1 order by 1""", (stock_id,))
    rows = cur.fetchall()
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=["d", "score", "count"])
    df["d"] = pd.to_datetime(df["d"], utc=True).dt.tz_localize(None)
    return df.set_index("d").astype(float)


def run(symbol: str, horizons: list[int], exchange: str | None = None, index_symbol: str | None = None,
        models: list[str] | None = None, max_rows: int = 3000, n_folds: int = 5, log=print) -> dict:
    models = models or MODEL_NAMES
    t0 = time.time()
    with connect() as conn:
        stock = load_stock(conn, symbol, exchange)
        bars = load_bars(conn, stock["id"], max_rows)
        if len(bars) < 1200:
            raise SystemExit(f"need >= 1200 daily bars for {symbol}, have {len(bars)}; ingest history first")
        idx_bars = None
        if index_symbol:
            istock = load_stock(conn, index_symbol, None)
            idx_bars = load_bars(conn, istock["id"])
            if len(idx_bars) < 0.8 * len(bars):
                log(f"index {index_symbol} has insufficient history ({len(idx_bars)} bars) — index features skipped")
                idx_bars = None
        sent = load_sentiment(conn, stock["id"])
        if sent is not None and len(sent) < 0.3 * len(bars):
            log(f"sentiment coverage too sparse ({len(sent)} days) — sentiment features skipped")
            sent = None

    X, feats = build_features(bars, idx_bars, sent)
    data_hash = hashlib.sha256(pd.util.hash_pandas_object(bars).values.tobytes()).hexdigest()[:16]
    version = datetime.now(timezone.utc).strftime("v%Y%m%d.%H%M")
    as_of = bars.index[-1].date()
    base_close = float(bars["close"].iloc[-1])
    out_dir = ROOT / "artifacts" / stock["exchange"] / stock["symbol"] / version
    out_dir.mkdir(parents=True, exist_ok=True)
    log(f"{stock['exchange']}:{stock['symbol']} rows={len(bars)} {bars.index[0].date()}..{as_of} features={len(feats)} version={version}")

    report = {"symbol": stock["symbol"], "exchange": stock["exchange"], "version": version, "data_hash": data_hash,
              "rows": len(bars), "data_start": str(bars.index[0].date()), "data_end": str(as_of),
              "features": feats, "horizons": {}}
    for h in horizons:
        y = make_target(bars["close"], h)
        wf = walk_forward(X, y, bars["close"], h, n_folds=n_folds, models=models, log=log)
        res = wf["results"]

        mask = y.notna() & X.notna().all(axis=1)
        Xa, ya = X[mask].values, y[mask].values
        x_last = X.iloc[[-1]]
        if x_last.isna().any(axis=None):
            raise SystemExit("latest feature row incomplete")
        fitted, point = {}, {}
        for m in models:
            mdl = make_model(m).fit(Xa, ya)
            fitted[m] = mdl
            point[m] = float(mdl.predict(x_last.values, history=X.values[:-1])[0] if m == "lstm"
                             else mdl.predict(x_last.values)[0])
        w = ensemble_weights({m: res[m]["rmse_return"] ** 2 for m in models})
        point["ensemble"] = float(sum(w[m] * point[m] for m in w))

        importance = {m: fitted[m].importance(feats) for m in models if m != "lstm"}
        tree = [importance[m] for m in ("random_forest", "xgboost", "lightgbm") if m in importance]
        importance["ensemble"] = ({f: float(np.mean([d[f] for d in tree])) for f in feats} if tree else {})
        importance["ensemble"] = dict(sorted(importance["ensemble"].items(), key=lambda kv: -kv[1]))

        artifact = out_dir / f"h{h}.joblib"
        joblib.dump({"models": fitted, "weights": w, "features": feats, "horizon": h, "version": version,
                     "residual_q": {m: [float(np.quantile(res[m]["residuals"], ALPHA / 2)),
                                        float(np.quantile(res[m]["residuals"], 1 - ALPHA / 2))]
                                    for m in models + ["ensemble"]}}, artifact)
        target_date = (pd.bdate_range(bars.index[-1], periods=h + 1)[-1]).date()
        summary = {}
        with connect() as conn:
            for m in models + ["ensemble"]:
                r = {k: v for k, v in res[m].items() if k != "residuals"}
                qlo, qhi = np.quantile(res[m]["residuals"], ALPHA / 2), np.quantile(res[m]["residuals"], 1 - ALPHA / 2)
                metrics = {**r, "test_period": wf["test_period"], "folds": len(wf["folds"]),
                           "baseline_random_walk": {k: v for k, v in res["baseline_zero"].items() if k != "residuals"},
                           "baseline_drift": {k: v for k, v in res["baseline_drift"].items() if k != "residuals"}}
                params = {"ensemble_weights": w} if m == "ensemble" else {"model": m}
                mv_id = conn.execute("""
                    insert into model_versions(model_name, version, stock_id, horizon_sessions, features, params, metrics,
                      feature_importance, train_start, train_end, data_hash, artifact_path, status)
                    values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active')
                    on conflict (model_name, version, stock_id, horizon_sessions) do update set metrics=excluded.metrics
                    returning id""",
                    (m, version, stock["id"], h, Jsonb(feats), Jsonb(params), Jsonb(metrics),
                     Jsonb(importance.get(m, {})), bars.index[0].date(), as_of, data_hash,
                     str(artifact.relative_to(ROOT)))).fetchone()[0]
                conn.execute("""update model_versions set status='archived' where stock_id=%s and horizon_sessions=%s
                                and model_name=%s and id<>%s and status='active'""", (stock["id"], h, m, mv_id))
                er = point[m]
                conn.execute("""
                    insert into predictions(stock_id, model_version_id, horizon_sessions, as_of_date, base_close,
                      expected_return, predicted_price, lower_price, upper_price, interval_level, target_date)
                    values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    on conflict (stock_id, model_version_id, horizon_sessions, as_of_date) do nothing""",
                    (stock["id"], mv_id, h, as_of, base_close, float(np.expm1(er)), base_close * np.exp(er),
                     base_close * np.exp(er + qlo), base_close * np.exp(er + qhi), 1 - ALPHA, target_date))
                summary[m] = {**{k: r[k] for k in ("rmse_return", "mae_price", "directional_accuracy",
                                                    "interval_coverage", "skill_vs_random_walk_pct")},
                              "expected_return_pct": float(np.expm1(er) * 100)}
            conn.commit()
        summary["baseline_random_walk"] = {k: res["baseline_zero"][k] for k in ("rmse_return", "mae_price", "interval_coverage")}
        summary["always_up_directional_rate"] = res["ensemble"]["directional_baseline_always_up"]
        report["horizons"][h] = {"test_period": wf["test_period"], "folds": wf["folds"], "models": summary,
                                 "top_features": list(importance["ensemble"].items())[:8]}
        log(f"h={h}: ensemble RMSE {res['ensemble']['rmse_return']:.5f} vs random walk "
            f"{res['baseline_zero']['rmse_return']:.5f}; dir.acc {res['ensemble']['directional_accuracy']:.3f} "
            f"(always-up {res['ensemble']['directional_baseline_always_up']:.3f}); coverage {res['ensemble']['interval_coverage']:.3f}")
    report["elapsed_s"] = round(time.time() - t0, 1)
    rep_dir = ROOT / "reports"
    rep_dir.mkdir(exist_ok=True)
    (rep_dir / f"{stock['exchange']}_{stock['symbol']}_{version}.json").write_text(json.dumps(report, indent=2, default=str))
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--exchange")
    ap.add_argument("--index-symbol")
    ap.add_argument("--horizons", nargs="+", type=int, default=HORIZONS)
    ap.add_argument("--models", nargs="+", default=MODEL_NAMES)
    ap.add_argument("--max-rows", type=int, default=3000)
    ap.add_argument("--folds", type=int, default=5)
    a = ap.parse_args()
    run(a.symbol, a.horizons, a.exchange, a.index_symbol, a.models, a.max_rows, a.folds)


if __name__ == "__main__":
    main()
