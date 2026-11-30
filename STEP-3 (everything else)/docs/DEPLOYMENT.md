# Deployment

Target: **Supabase** (Postgres + Auth) · **managed Redis** (e.g. Upstash, Redis Cloud) · **backend container** (Render, Railway, Fly.io, Cloud Run, ECS) · **Vercel** (frontend).

## 1. Supabase project
1. Create a project. Under **Authentication → Providers → Email**, enable email sign-up and keep "Confirm email" **on**.
2. Under **Authentication → URL configuration**, set Site URL to `https://<your-web-domain>` and add `https://<your-web-domain>/auth/callback` to the redirect URLs.
3. Under **Authentication → SMTP**, configure a production SMTP sender. Supabase's built-in mailer is rate-limited and meant only for testing.
4. Collect:
   - `SUPABASE_URL` and `SUPABASE_ANON_KEY` (Project Settings → API).
   - **JWT:** if the project uses the legacy JWT secret, set `SUPABASE_JWT_SECRET`. If it uses asymmetric signing keys, leave it empty and the API verifies tokens via JWKS.
   - **Database:** the *session pooler* connection string for the `postgres` user → `DATABASE_URL` (prefix `postgresql+psycopg://`) and `MIGRATION_DATABASE_URL` (prefix `postgresql://`).
5. Apply the schema (do **not** run `supabase/local/*`; hosted projects already have those roles):
   ```bash
   MIGRATION_DATABASE_URL=... python scripts/migrate.py --seed
   ```
   With the Supabase CLI you can instead run `supabase db push`; the files are in standard `supabase/migrations` format. Seed with `psql -f supabase/seed/seed_reference_data.sql`.

## 2. Redis
Create a managed Redis instance and set `REDIS_URL` (`rediss://…` for TLS).

## 3. Backend (API + worker)
Build from the repo root: `docker build -f backend/Dockerfile -t stockmind-api .`
- **API service:** default command, port 8000, health check `GET /health/ready`.
- **Worker service:** same image, command `python -m app.workers.jobs`. Run exactly **one** instance.
- Environment: everything in `.env.example` under Runtime, Database, Supabase Auth, Redis, Market data, AI assistant, Alert emails and Rate limits. Set `ENVIRONMENT=production`, `AUTH_COOKIE_SECURE=true`, `TRUST_FORWARDED_FOR=true` (traffic arrives via Vercel), `SITE_URL=https://<web-domain>` and `CORS_ORIGINS=https://<web-domain>`.
- **Persistent model artifacts:** mount a volume at `/app/ml/artifacts`, or retrain after deploys. Predictions and metrics live in Postgres, so the UI works without artifacts.

## 4. Frontend (Vercel)
- Root directory: `frontend`. Framework: Next.js.
- Environment: `BACKEND_URL=https://<api-domain>`. Optionally set `NEXT_PUBLIC_WS_URL=wss://<api-domain>/api/market/ws` for streaming quotes; without it, pages poll.
- The `/api/*` rewrite in `next.config.mjs` keeps auth cookies first-party.

## 5. First run
```bash
PYTHONPATH=backend:ml python scripts/ingest.py RELIANCE TCS HDFCBANK INFY NIFTY50 --bars 5000
cd ml && python -m stockmind_ml.train --symbol RELIANCE --index-symbol NIFTY50
```
Then promote yourself to admin: `update public.users set role='admin' where email='…';`

## Backup & recovery
- Enable Supabase **Point-in-Time Recovery** (Pro plan and above). Daily backups are automatic on paid plans.
- Also take a nightly logical dump to object storage: `pg_dump --format=custom --no-owner "$MIGRATION_DATABASE_URL" > stockmind-$(date +%F).dump`.
- Restore drill: `pg_restore --clean --no-owner -d <new-db-url> stockmind-YYYY-MM-DD.dump`, run `scripts/migrate.py` (no-op if current), and point `DATABASE_URL` at the new database.
- Redis holds only caches and rate counters, so it needs no backup.

## Monitoring
- JSON logs on stdout carry `request_id`, path, status and duration. Ship them to your log platform.
- Admin → System shows DB and Redis health, provider key status, and usage. Admin → Jobs and Admin → Errors show worker runs and 500s.
- Add an uptime check on `/health/ready`.
- To add Sentry, call `sentry_sdk.init()` in `app/main.py` and `@sentry/nextjs` in the frontend (both need a DSN).
