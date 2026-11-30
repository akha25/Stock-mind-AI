# StockMind AI

**Predict. Analyze. Understand.**: an AI-powered stock analytics platform for NSE/BSE and US equities. It offers live market data, machine-learning forecasts with honest out-of-sample validation, technical analysis, a grounded research assistant, a screener, watchlists, paper trading, portfolio analytics, backtesting and alerts.

> Educational software. Nothing it produces is investment advice. Paper trading uses virtual money and is never connected to a broker.

## What's in the box

| Area | Implementation |
|---|---|
| Frontend | Next.js 15 (App Router) · React 19 · TypeScript · Tailwind · Framer Motion · TradingView Lightweight Charts · TanStack Query · Zustand · dnd-kit |
| Backend | FastAPI · Pydantic v2 · SQLAlchemy 2 · psycopg 3 · APScheduler worker · OpenAPI at `/api/docs` |
| Database | Supabase PostgreSQL: 21 required tables + `audit_logs`, `job_runs`; RLS on every table; migrations in `supabase/migrations` |
| Auth | Supabase Auth (email sign-up, verification, login, reset); httpOnly cookie sessions; JWT verified server-side (HS256 or JWKS) |
| Cache / limits | Redis: quote/bar caching, negative caching, per-provider rate budgets, per-session/IP API rate limits |
| Market data | Twelve Data, Alpha Vantage, Finnhub adapters with fallback, retries, validation, market-hours handling and data-type labels |
| ML | Linear Regression, Random Forest, XGBoost, LightGBM, LSTM (PyTorch), inverse-MSE ensemble; purged walk-forward validation vs random-walk baseline |
| Tests | 34 backend tests (unit + integration against real Postgres/Supabase Auth/real market data) · 10 frontend unit tests · 16 Playwright e2e tests (desktop + mobile) |
| Ops | Dockerfiles, docker-compose, GitHub Actions CI, health checks, JSON logs, request IDs, error capture |

## Repository layout

```
backend/            FastAPI app (app/core, app/routers, app/services, app/workers) + tests
ml/stockmind_ml/    indicators, features, models, walk-forward evaluation, training CLI
ml/reports/         JSON evaluation reports from training runs
supabase/           migrations/ (schema, RLS, helpers) · seed/ (exchanges, instruments) · local/ (dev-only bootstrap)
frontend/           Next.js app (src/app pages, src/components, src/lib) + vitest + Playwright e2e
scripts/            migrate.py · ingest.py · dev_up.sh · run_local_auth.sh · dev_smtp.py · mail_link.py
docs/               ARCHITECTURE.md · DEPLOYMENT.md · STATUS.md
```

## Quick start (Docker)

```bash
cp .env.example .env                       # add at least one market-data key (see below)
docker compose up --build
# web http://localhost:3000 · API docs http://localhost:8000/api/docs · emails http://localhost:8025
```

## Quick start (no Docker)

Prereqs: PostgreSQL 16, Redis, Python 3.12+, Node 22, and the Supabase Auth binary from https://github.com/supabase/auth/releases.

```bash
python -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt -r ml/requirements.txt
(cd frontend && npm ci)
cp .env.example .env
GOTRUE_BIN=/path/to/auth scripts/dev_up.sh
```

## Getting real data and trained models

```bash
# 1. backfill daily history (needs a provider key that covers the symbol)
PYTHONPATH=backend:ml .venv/bin/python scripts/ingest.py AAPL RELIANCE TCS NIFTY50 --bars 5000
# 2. train + evaluate all models for all horizons (or use Admin → Models → Queue training)
cd ml && ../.venv/bin/python -m stockmind_ml.train --symbol RELIANCE --index-symbol NIFTY50
```

**About NSE/BSE data:** Indian exchange data must come from a licensed source. Twelve Data covers NSE/BSE on plans that include Indian exchanges; Alpha Vantage serves BSE symbols (`RELIANCE.BSE`). Without such a key, Indian quotes show "No provider data" and the app never substitutes invented prices. Twelve Data's public `demo` key serves a few US symbols (e.g. AAPL), which is how this build was tested.

## Make yourself an admin

```sql
update public.users set role = 'admin' where email = 'you@example.com';
```

## Tests

```bash
cd backend && PYTHONPATH=.:../ml ../.venv/bin/pytest tests -q          # needs the local stack running
cd frontend && npm test && npm run typecheck && npm run lint
cd frontend && RATE_LIMIT_AUTH_PER_MINUTE=500 npx playwright test       # API must be started with that env var
```

**Deploying? Start with [`GO_LIVE.md`](GO_LIVE.md)** (GitHub → Supabase → Render → Vercel).

See `docs/STATUS.md` for what has been verified, the honest model results, and what still needs your credentials.
