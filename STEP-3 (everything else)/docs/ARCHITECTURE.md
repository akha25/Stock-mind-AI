# Architecture

```
Browser ──HTTPS──► Next.js (Vercel)  ──/api/* rewrite──►  FastAPI API (container)  ──► Supabase Postgres (RLS)
   │                 pages, middleware                      │  routers → services        ▲
   │                 (route protection)                     │  Redis: cache, rate limits │
   └──wss (optional, NEXT_PUBLIC_WS_URL)──► /api/market/ws  │                            │
                                                            ├──► Supabase Auth (signup/login/reset, JWT)
                                                            └──► Market data providers (Twelve Data / Alpha Vantage / Finnhub)
Worker (same image, `python -m app.workers.jobs`): quotes (1m), alerts (1m), news (1h), daily bars + prediction scoring (after NSE/US close)
ML trainer (`python -m stockmind_ml.train`): reads historical_prices → writes model_versions, predictions, artifacts, reports
```

## Security model

- **Sessions:** the API proxies Supabase Auth and stores the access and refresh tokens in **httpOnly, SameSite=Lax** cookies (Secure in production). The frontend never reads tokens. Because `/api` is same-origin through the Next/Vercel rewrite, the cookies are first-party.
- **Authorisation in the database:** every user-data request runs inside `user_tx(user_id)`, which sets `role authenticated` and `request.jwt.claims` on the connection. PostgreSQL RLS policies (`user_id = auth.uid()`) then enforce isolation, the same mechanism Supabase's REST API uses. Tests verify isolation both through the API and directly in SQL.
- **Money is server-side only:** users have SELECT-only access to `portfolios`, `portfolio_transactions` and `portfolio_positions`. Trades go through the trade engine under `service_role` with row locks (`SELECT … FOR UPDATE`) and idempotency keys. A user holding the public anon key cannot edit their cash, positions or role.
- **Admin:** `public.users.role = 'admin'`, checked server-side (`require_admin`). Every change to users, portfolios, transactions, alerts, watchlists and model versions is written to `audit_logs` with the actor id.
- **Service credentials:** the database URL, provider keys and the JWT secret exist only in the backend environment. The frontend needs only `BACKEND_URL` and, optionally, `NEXT_PUBLIC_WS_URL`.
- **Rate limits:** auth POSTs are limited per IP (10/min by default). Signed-in traffic is limited per session (hashed token), so users behind a shared proxy IP don't share a budget. `X-Forwarded-For` is trusted only when `TRUST_FORWARDED_FOR=true`. Providers have their own per-minute budgets matching the plan's limits.

## Market data rules

- Every quote carries `data_type`: `real_time` (market open, quote ≤ 2 min old), `delayed` (market open, older), or `end_of_day` (market closed). Bars are `historical`. A quote older than 5 days is flagged `stale` and cannot be used for paper fills.
- Providers are tried in a per-market priority order. Failures for a symbol are negatively cached for 5 minutes, and closed-market quotes are cached for 15 minutes to protect free-tier budgets.
- If no provider can serve a quote, the API returns 503 with each provider's error. It never fabricates a price. If an older stored snapshot exists, it is returned flagged `stale`.
- Bars are validated (positive OHLC, high ≥ open/close ≥ low, deduplicated) and upserted into `historical_prices`.

## ML pipeline (`ml/stockmind_ml`)

- **Features** (23 base; plus 4 index and 2 sentiment features when coverage allows): multi-horizon log returns, realised volatility, RSI, MACD, Bollinger %B/width, ATR, ADX/DI, stochastic, distance to SMA20/50/200 and 20-bar VWAP, volume z-score, range. All features are causal; a unit test changes the future and asserts the past features are unchanged.
- **Target:** h-session forward log return, for h ∈ {1, 3, 5, 10, 30}.
- **Validation:** expanding-window walk-forward with 5 folds × 126 sessions. h rows are purged between the train, calibration and test slices. Models are fit on the fit slice. The calibration slice provides the residual quantiles for the 80% intervals and the ensemble's inverse-MSE weights. Metrics come only from test slices: MAE, RMSE (returns and price), directional accuracy, interval coverage, and skill vs the random-walk and drift baselines.
- **Production:** each model is refit on all labelled rows. Intervals come from pooled walk-forward residuals. Artifacts are joblib files under `ml/artifacts/<EX>/<SYM>/<version>/`, and metadata and metrics go to `model_versions`. Each `predictions` row is scored in `prediction_evaluations` by the worker after its target date.

## Paper-trading charges

Indian equity delivery: STT 0.1% on both sides, NSE transaction charge 0.00297%, SEBI ₹10/crore, stamp duty 0.015% on buys, 18% GST on (brokerage + exchange + SEBI), ₹15.93 DP charge on sells, zero brokerage. US: SEC fee and FINRA TAF on sells. These are configurable approximations in `backend/app/services/trading.py`; verify them against current circulars.
