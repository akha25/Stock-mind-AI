"""Model zoo: Linear Regression, Random Forest, XGBoost, LightGBM, LSTM, Ensemble.

All models predict the h-session forward log return. Every model is wrapped in a
common fit/predict interface; scaling is fit on training rows only.
"""
from __future__ import annotations

import io
import os
import warnings

import numpy as np

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

SEED = 42
MODEL_NAMES = ["linear_regression", "random_forest", "xgboost", "lightgbm", "lstm"]


class Standardizer:
    def fit(self, X: np.ndarray) -> "Standardizer":
        self.mu = np.nanmean(X, axis=0)
        self.sd = np.nanstd(X, axis=0)
        self.sd[self.sd == 0] = 1.0
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        Z = (X - self.mu) / self.sd
        return np.clip(np.nan_to_num(Z, nan=0.0), -8, 8)


class SklearnLike:
    def __init__(self, name: str, n_jobs: int = 2):
        self.name = name
        self.n_jobs = n_jobs
        self.scaler = Standardizer()

    def _make(self):
        if self.name == "linear_regression":
            from sklearn.linear_model import LinearRegression
            return LinearRegression()
        if self.name == "random_forest":
            from sklearn.ensemble import RandomForestRegressor
            return RandomForestRegressor(n_estimators=300, max_depth=6, min_samples_leaf=20, max_features=0.5,
                                         n_jobs=self.n_jobs, random_state=SEED)
        if self.name == "xgboost":
            from xgboost import XGBRegressor
            return XGBRegressor(n_estimators=300, max_depth=3, learning_rate=0.03, subsample=0.8,
                                colsample_bytree=0.8, min_child_weight=20, reg_lambda=5.0,
                                n_jobs=self.n_jobs, random_state=SEED, verbosity=0)
        if self.name == "lightgbm":
            from lightgbm import LGBMRegressor
            return LGBMRegressor(n_estimators=300, num_leaves=15, learning_rate=0.03, subsample=0.8, subsample_freq=1,
                                 colsample_bytree=0.8, min_child_samples=40, reg_lambda=5.0,
                                 n_jobs=self.n_jobs, random_state=SEED, verbose=-1)
        raise ValueError(self.name)

    def fit(self, X: np.ndarray, y: np.ndarray) -> "SklearnLike":
        self.scaler.fit(X)
        self.model = self._make()
        self.model.fit(self.scaler.transform(X), y)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        return self.model.predict(self.scaler.transform(X))

    def importance(self, names: list[str]) -> dict[str, float]:
        m = self.model
        raw = np.abs(m.coef_) if hasattr(m, "coef_") else np.asarray(m.feature_importances_, dtype=float)
        tot = raw.sum() or 1.0
        return {n: float(v / tot) for n, v in sorted(zip(names, raw), key=lambda x: -x[1])}


class LSTMModel:
    """Small single-layer LSTM over a rolling window of standardized features."""
    name = "lstm"

    def __init__(self, window: int = 30, hidden: int = 32, epochs: int = 20, lr: float = 1e-3, batch: int = 128):
        self.window, self.hidden, self.epochs, self.lr, self.batch = window, hidden, epochs, lr, batch
        self.scaler = Standardizer()

    def _net(self, n_features: int):
        import torch
        from torch import nn

        class Net(nn.Module):
            def __init__(self, nf: int, hidden: int):
                super().__init__()
                self.lstm = nn.LSTM(nf, hidden, batch_first=True)
                self.drop = nn.Dropout(0.2)
                self.head = nn.Linear(hidden, 1)

            def forward(self, x):
                out, _ = self.lstm(x)
                return self.head(self.drop(out[:, -1, :])).squeeze(-1)

        torch.manual_seed(SEED)
        return Net(n_features, self.hidden)

    def _windows(self, Z: np.ndarray) -> np.ndarray:
        from numpy.lib.stride_tricks import sliding_window_view
        pad = np.vstack([np.repeat(Z[:1], self.window - 1, axis=0), Z])
        return sliding_window_view(pad, (self.window, Z.shape[1]))[:, 0]

    def fit(self, X: np.ndarray, y: np.ndarray) -> "LSTMModel":
        import torch
        torch.set_num_threads(int(os.environ.get("TORCH_THREADS", "2")))
        self.scaler.fit(X)
        W = torch.tensor(self._windows(self.scaler.transform(X)), dtype=torch.float32)
        self.y_scale = float(np.std(y) or 1.0)
        Y = torch.tensor(y / self.y_scale, dtype=torch.float32)
        self.net = self._net(X.shape[1])
        opt = torch.optim.Adam(self.net.parameters(), lr=self.lr, weight_decay=1e-4)
        loss_fn = torch.nn.HuberLoss()
        g = torch.Generator().manual_seed(SEED)
        n = len(W)
        val = max(1, n // 10)                        # chronological early-stopping slice
        tr_idx = torch.arange(0, n - val)
        best, best_state, patience = np.inf, None, 0
        for _ in range(self.epochs):
            self.net.train()
            perm = tr_idx[torch.randperm(len(tr_idx), generator=g)]
            for i in range(0, len(perm), self.batch):
                b = perm[i:i + self.batch]
                opt.zero_grad()
                loss = loss_fn(self.net(W[b]), Y[b])
                loss.backward()
                opt.step()
            self.net.eval()
            with torch.no_grad():
                vl = float(loss_fn(self.net(W[n - val:]), Y[n - val:]))
            if vl < best - 1e-5:
                best, patience = vl, 0
                best_state = {k: v.clone() for k, v in self.net.state_dict().items()}
            else:
                patience += 1
                if patience >= 4:
                    break
        if best_state:
            self.net.load_state_dict(best_state)
        self._n_features = X.shape[1]
        return self

    def predict(self, X: np.ndarray, history: np.ndarray | None = None) -> np.ndarray:
        """history: preceding training rows, so the first test windows see real context."""
        import torch
        full = X if history is None else np.vstack([history[-(self.window - 1):], X])
        W = torch.tensor(self._windows(self.scaler.transform(full)), dtype=torch.float32)
        self.net.eval()
        with torch.no_grad():
            p = self.net(W).numpy() * self.y_scale
        return p[-len(X):]

    def state_bytes(self) -> bytes:
        import torch
        buf = io.BytesIO()
        torch.save(self.net.state_dict(), buf)
        return buf.getvalue()

    def __getstate__(self):
        d = self.__dict__.copy()
        if "net" in d:
            d["net_state"] = self.state_bytes()
            del d["net"]
        return d

    def __setstate__(self, d):
        import torch
        state = d.pop("net_state", None)
        self.__dict__.update(d)
        if state is not None:
            self.net = self._net(self._n_features)
            self.net.load_state_dict(torch.load(io.BytesIO(state), weights_only=True))
            self.net.eval()


def make_model(name: str):
    if name == "lstm":
        return LSTMModel()
    return SklearnLike(name)


def ensemble_weights(val_mse: dict[str, float]) -> dict[str, float]:
    """Inverse-MSE weights from out-of-sample errors."""
    inv = {k: 1.0 / v for k, v in val_mse.items() if v and np.isfinite(v)}
    tot = sum(inv.values()) or 1.0
    return {k: v / tot for k, v in inv.items()}
