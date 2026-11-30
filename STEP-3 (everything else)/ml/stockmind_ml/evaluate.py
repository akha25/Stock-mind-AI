"""Walk-forward (expanding window) evaluation with purging.

Fold k: train = rows [0, test_start - h)   (h rows purged: their targets overlap the test window)
        inside train, the last `cal` rows (again purged by h) calibrate intervals and ensemble weights
        test  = rows [test_start, test_start + test_size)
Metrics are computed on test rows only — data the models never saw.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .models import MODEL_NAMES, ensemble_weights, make_model

ALPHA = 0.20   # 80% prediction intervals


def _metrics(y: np.ndarray, p: np.ndarray, lo: np.ndarray, hi: np.ndarray, base: np.ndarray) -> dict:
    price_true = base * np.exp(y)
    price_pred = base * np.exp(p)
    nz = y != 0
    return {
        "n": int(len(y)),
        "mae_return": float(np.mean(np.abs(y - p))),
        "rmse_return": float(np.sqrt(np.mean((y - p) ** 2))),
        "mae_price": float(np.mean(np.abs(price_true - price_pred))),
        "rmse_price": float(np.sqrt(np.mean((price_true - price_pred) ** 2))),
        "mape_price_pct": float(np.mean(np.abs(price_true - price_pred) / price_true) * 100),
        "directional_accuracy": float(np.mean(np.sign(p[nz]) == np.sign(y[nz]))) if nz.any() else None,
        "interval_coverage": float(np.mean((y >= lo) & (y <= hi))),
        "interval_target": 1 - ALPHA,
        "mean_interval_width_return": float(np.mean(hi - lo)),
    }


def walk_forward(X: pd.DataFrame, y: pd.Series, close: pd.Series, h: int, n_folds: int = 5,
                 test_size: int = 126, cal_size: int = 252, min_train: int = 756,
                 models: list[str] | None = None, log=print) -> dict:
    models = models or MODEL_NAMES
    mask = y.notna() & X.notna().all(axis=1)
    Xv, yv, cv = X[mask].values, y[mask].values, close[mask].values
    idx = X.index[mask]
    n = len(yv)
    first_test = n - n_folds * test_size
    if first_test - h < min_train:
        n_folds = max(1, (n - min_train - h) // test_size)
        first_test = n - n_folds * test_size
    oos: dict[str, dict[str, list]] = {m: {"y": [], "p": [], "lo": [], "hi": [], "base": [], "t": []}
                                       for m in models + ["ensemble", "baseline_zero", "baseline_drift"]}
    folds = []
    for k in range(n_folds):
        ts = first_test + k * test_size
        te = min(ts + test_size, n)
        tr_end = ts - h                           # purge
        fit_end = tr_end - cal_size - h           # purge between fit and calibration slices
        cal_lo, cal_hi = tr_end - cal_size, tr_end
        Xfit, yfit = Xv[:fit_end], yv[:fit_end]
        Xcal, ycal = Xv[cal_lo:cal_hi], yv[cal_lo:cal_hi]
        Xte, yte, bte = Xv[ts:te], yv[ts:te], cv[ts:te]
        preds_te, preds_cal, cal_mse = {}, {}, {}
        for m in models:
            mdl = make_model(m).fit(Xfit, yfit)
            if m == "lstm":
                preds_cal[m] = mdl.predict(Xcal, history=Xv[:cal_lo])
                preds_te[m] = mdl.predict(Xte, history=Xv[:ts])
            else:
                preds_cal[m] = mdl.predict(Xcal)
                preds_te[m] = mdl.predict(Xte)
            cal_mse[m] = float(np.mean((ycal - preds_cal[m]) ** 2))
        w = ensemble_weights(cal_mse)
        preds_cal["ensemble"] = sum(w[m] * preds_cal[m] for m in w)
        preds_te["ensemble"] = sum(w[m] * preds_te[m] for m in w)
        drift = float(np.mean(yfit))
        preds_cal["baseline_zero"], preds_te["baseline_zero"] = np.zeros(len(ycal)), np.zeros(len(yte))
        preds_cal["baseline_drift"], preds_te["baseline_drift"] = np.full(len(ycal), drift), np.full(len(yte), drift)
        for m, p in preds_te.items():
            res = ycal - preds_cal[m]
            qlo, qhi = np.quantile(res, ALPHA / 2), np.quantile(res, 1 - ALPHA / 2)
            o = oos[m]
            o["y"] += list(yte); o["p"] += list(p); o["lo"] += list(p + qlo); o["hi"] += list(p + qhi)
            o["base"] += list(bte); o["t"] += [str(d.date()) for d in idx[ts:te]]
        folds.append({"fold": k, "train_rows": int(fit_end), "calibration": [str(idx[cal_lo].date()), str(idx[cal_hi - 1].date())],
                      "test": [str(idx[ts].date()), str(idx[te - 1].date())], "ensemble_weights": w})
        log(f"  h={h} fold {k + 1}/{n_folds} test {idx[ts].date()}..{idx[te - 1].date()} weights={ {k2: round(v, 2) for k2, v in w.items()} }")
    results = {}
    for m, o in oos.items():
        arr = {k: np.asarray(v) for k, v in o.items() if k != "t"}
        results[m] = _metrics(arr["y"], arr["p"], arr["lo"], arr["hi"], arr["base"])
        results[m]["residuals"] = (arr["y"] - arr["p"]).tolist()
    up_rate = float(np.mean(np.asarray(oos["baseline_zero"]["y"]) > 0))
    for m in results:
        r = results[m]
        r["beats_random_walk_rmse"] = r["rmse_return"] < results["baseline_zero"]["rmse_return"]
        r["skill_vs_random_walk_pct"] = float((1 - r["rmse_return"] / results["baseline_zero"]["rmse_return"]) * 100)
        r["directional_baseline_always_up"] = up_rate
    return {"horizon": h, "folds": folds, "results": results,
            "test_period": [oos["ensemble"]["t"][0], oos["ensemble"]["t"][-1]]}
