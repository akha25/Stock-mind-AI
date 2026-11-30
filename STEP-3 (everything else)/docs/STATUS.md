# Build status: 30 Nov 2026

Everything below was run in the build environment against **real software**: PostgreSQL 16 with Supabase-compatible roles, the official Supabase Auth server (v2.199.0) sending real emails to a local SMTP sink, Redis, FastAPI, Next.js, and Chromium. Market data came from Twelve Data's public `demo` key, which returns real AAPL data. Nothing below used mocked data except the provider-parsing unit tests, which never write to any cache or database.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Register and log in | ✅ Verified | Registration → verification email → link → session → login. Unverified login is blocked. Password reset works end to end (pytest + Playwright). |
| 2 | Real market data from a configured provider | ✅ Verified (US) · ⏳ NSE/BSE needs your key | 5,000 real AAPL daily bars (2007–2026), 5-min and weekly bars, and live quotes via Twelve Data. NSE symbols return a clear 503 with each provider's error. No price is ever invented. |
| 3 | Charts display retrieved data | ✅ Verified | Playwright asserts the canvas renders with "800 1day bars · twelvedata" and switches interval to weekly. |
| 4 | A trained ML model generates predictions | ✅ Verified | 6 models × 5 horizons trained on AAPL (3,000 sessions); predictions stored and shown. |
| 5 | Performance evaluated on unseen data | ✅ Verified | Purged walk-forward; 5 test folds, May 2024 → Nov 2026. Results below. |
| 6 | Watchlists persist after logout/login | ✅ Verified | pytest + Playwright (desktop and mobile). |
| 7 | Paper trades update balances correctly | ✅ Verified | Cash, average cost incl. charges, realised P&L, idempotency, oversell and overspend rejection checked to the paisa/cent. |
| 8 | Backtesting is reproducible | ✅ Verified | Identical metrics, trades and data hash across runs. A no-look-ahead test mutates future bars. |
| 9 | Alerts can be created and trigger | ✅ Verified | Price/RSI alerts fire once, non-repeating alerts stay quiet, in-app notification created, and email delivered via SMTP. |
| 10 | Works on desktop and mobile | ✅ Verified | Full e2e suite on a 1440×900 desktop and a Pixel 7 emulation. |
| 11 | Animations and gestures | ✅ Implemented, ⚠️ partly verified | Page/tab/modal/card motion, ripple, drag-and-drop dashboard and watchlist reorder (persisted), swipeable mobile drawer, swipe-to-delete, pull-to-refresh, and reduced-motion support. Rendering is checked in e2e; drag gestures were not automated. |
| 12 | PostgreSQL stores real persistent data | ✅ Verified | All user data is in Postgres; the only browser storage is UI theme and motion settings. |
| 13 | Security and access controls tested | ✅ Verified | RLS isolation at the API and SQL level, no direct edits to cash or role, anon read-only, admin 403/401, audit log actor, suspended accounts blocked, forged tokens rejected, input validation. |
| 14 | Deploys successfully | ⏳ Not yet performed | Dockerfiles, compose, CI and deployment guide are written. The Docker daemon was unavailable here, so images were not built, and no hosted deploy was made because that needs your Supabase, Redis and hosting accounts. |

**Test totals:** 34 backend · 10 frontend unit · 16 Playwright e2e (8 journeys × 2 viewports) — all passing. Also passing: `tsc`, `next lint` (clean) and `next build`.

## Honest model results: AAPL, out-of-sample May 2024 → Nov 2026

Skill = % lower RMSE than a "no change" (random-walk) forecast. Negative means worse than that baseline.

| Horizon | Ensemble skill | Best single model | Directional accuracy (always-up rate) | 80% interval coverage |
|---|---|---|---|---|
| 1 session | −0.4% | RF / LSTM −0.2% | 50.9% (55.1%) | 76.0% |
| 3 | −1.4% | LSTM −1.1% | 53.9% (58.7%) | 77.0% |
| 5 | −2.4% | LSTM / RF −2.8% | 52.2% (57.0%) | 78.3% |
| 10 | −2.6% | LSTM −2.8% | 51.4% (59.8%) | 80.8% |
| 30 | −0.4% | RF +1.4% | 60.0% (69.4%) | 77.1% |

**Plain reading:** the models do not beat a naive forecast in any meaningful way, and none beats "always predict up" on direction. The intervals are reasonably calibrated (76–81% vs an 80% target), so the ranges are more useful than the point forecasts. The UI shows a warning on every horizon where the ensemble does not beat the baseline. Results will differ for other stocks; rerun training per symbol.

## Bugs found and fixed during testing
- **All signed-in users shared one rate-limit bucket** behind the Next/Vercel proxy. Now limited per session; `X-Forwarded-For` is trusted only when configured.
- **A mocked test quote leaked into the live cache** and appeared on the stock page as a real $50 price. Tests now use an isolated Redis DB, mocks never write caches, and quotes older than 5 days are flagged `stale` and refused for fills. Two affected test-account trades were deleted.
- Free-tier budget exhaustion: added negative caching and a 15-minute cache for closed-market quotes.

## Needs your input to finish
1. **Supabase project**: URL, anon key, JWT secret (or JWKS) and DB connection string. Then run `scripts/migrate.py --seed`.
2. **Licensed market data key with NSE/BSE coverage** (Twelve Data plan with Indian exchanges, or Alpha Vantage for BSE). Then ingest and train Indian symbols.
3. **Hosting accounts**: Vercel, a container host and managed Redis. Then follow `docs/DEPLOYMENT.md`.
4. Optional: `ANTHROPIC_API_KEY` for LLM interpretations (rule-based mode is tested), SMTP for alert emails, and Finnhub or Alpha Vantage for news.

## Not built / limitations
- **Fundamentals** (P/E, P/B, ROE, growth): schema, screener filters and UI are ready, but no fundamentals provider is wired in, so those fields are empty and the screener says so.
- **News ingestion**: the Finnhub and Alpha Vantage adapters plus lexicon sentiment are written, but untested live (no key available here).
- **Chart drawing tools** (trend lines etc.) are not implemented. Crosshair, zoom/pan, overlays, RSI and MACD panels are.
- **Exchange holidays** are not hard-coded. Weekends and session hours are handled, and provider `is_market_open` takes precedence when supplied.
- **Live streaming** is a server-side poll (15 s) over WebSocket, not a provider push feed. Provider WebSockets need paid plans.
- **Charges schedule** is a configurable approximation; verify it against current SEBI/exchange circulars.
- **Survivorship bias**: the instrument universe is current listings only.
