# Go live in 4 steps: GitHub → Supabase → Render → Vercel

Vercel hosts the **website** (the `frontend` folder). The **Python API, background worker and Redis** can't run on Vercel: the ML models are too large for its functions, and the worker must run continuously. So they deploy on **Render** from the same GitHub repo, using `render.yaml`. Both are free to start.

---

## Step 1 — Push this folder to GitHub
1. On github.com, click **New repository** → name it `stockmind-ai` → **Private** → do **not** add a README → **Create**.
2. Open a terminal inside this folder and run (replace `YOUR-USERNAME`):
   ```bash
   git remote add origin https://github.com/YOUR-USERNAME/stockmind-ai.git
   git branch -M main
   git push -u origin main
   ```
   The first commit is already made. No terminal? Install **GitHub Desktop** → *File → Add local repository* → choose this folder → **Publish repository**.
   (Don't drag files into GitHub's web page: it skips hidden folders like `.github`, and the repo has more than 100 files.)

## Step 2 — Supabase (database + login)
1. Go to supabase.com → **New project**. Save the database password.
2. **SQL Editor** → **New query** → paste the whole of `supabase/SUPABASE_ONE_PASTE_SETUP.sql` → **Run**. You should see "Success".
3. **Authentication → Sign In / Providers → Email**: enabled, with **Confirm email** ON.
4. **Authentication → URL Configuration**: set Site URL to `https://YOUR-APP.vercel.app` (update it after Step 4), and add the redirect URL `https://YOUR-APP.vercel.app/auth/callback`.
5. Copy these for Step 3:
   - **Project URL** and **anon public key**: Project Settings → API.
   - **JWT secret**: Project Settings → API → JWT Settings (legacy secret). If your project only shows *JWT Signing Keys*, leave it blank.
   - **Connection string**: click **Connect** → *Session pooler* → URI. Change `postgresql://` to `postgresql+psycopg://` and put your DB password in.

## Step 3 — Render (API + worker + Redis)
1. Go to render.com → **New → Blueprint** → connect GitHub → pick `stockmind-ai`.
2. Render reads `render.yaml` and asks for the blank values:
   - `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`: from Step 2.
   - `TWELVEDATA_API_KEY`: your market-data key. NSE/BSE needs a plan that includes Indian exchanges.
   - `SITE_URL` and `CORS_ORIGINS`: `https://YOUR-APP.vercel.app` (fill in after Step 4 if you don't have it yet).
   - The rest (Alpha Vantage, Finnhub, Anthropic, SMTP) are optional. Leave them blank for now.
3. **Apply**. When `stockmind-api` is live, open `https://stockmind-api-xxxx.onrender.com/health/ready`. It should say `"status":"ready"`. Copy this API URL.

## Step 4 — Vercel (website)
1. Go to vercel.com → **Add New → Project** → import `stockmind-ai`.
2. Set **Root Directory** to `frontend` (important).
3. **Environment Variables**: `BACKEND_URL` = your Render API URL from Step 3 (no trailing slash).
4. **Deploy**. Then put your real `https://….vercel.app` address into Supabase (Step 2.4) and into Render's `SITE_URL` and `CORS_ORIGINS` → *Manual Deploy* on Render.

## After it's live
- Register on your site, confirm the email, then make yourself admin in Supabase SQL Editor:
  `update public.users set role = 'admin' where email = 'you@example.com';`
- Load price history and train models. In the Render dashboard → `stockmind-api` → **Shell**:
  ```bash
  cd /app && PYTHONPATH=backend:ml python scripts/ingest.py RELIANCE TCS INFY NIFTY50 AAPL --bars 5000
  cd /app/ml && python -m stockmind_ml.train --symbol RELIANCE --index-symbol NIFTY50
  ```
  You can also queue training from **Admin → Models** in the app. Training needs ≥1,200 daily bars per stock.
- **Emails:** Supabase's built-in mailer allows only a few emails per hour. For real users, add SMTP under *Authentication → SMTP Settings*.

## Costs to expect
Supabase free · Vercel Hobby free · Render: Redis free, API and worker on the *Starter* plan (paid, about $7/month each). The free web tier sleeps when idle and has too little memory for model training.
