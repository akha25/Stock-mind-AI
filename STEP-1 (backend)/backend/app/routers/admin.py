"""/api/admin — server-side authorised (role='admin' in public.users)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from ..core.db import one, rows, service_tx
from ..core.infra import r as redis_client
from ..core.infra import redis_ok
from ..core.security import CurrentUser, require_admin
from ..services.market_data import provider_status
from ..workers.jobs import record_job

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])
ROOT = Path(__file__).resolve().parents[3]


@router.get("/health")
def system_health():
    with service_tx() as conn:
        db_ok = conn.execute(text("select 1")).scalar() == 1
        counts = one(conn, """select (select count(*) from users) users, (select count(*) from historical_prices) bars,
                                     (select count(*) from predictions) predictions, (select count(*) from price_alerts where status='active') active_alerts,
                                     (select count(*) from portfolio_transactions) trades,
                                     (select pg_database_size(current_database())) db_bytes""")
    return {"database": db_ok, "redis": redis_ok(), "counts": counts, "providers": provider_status()}


@router.get("/users")
def users(q: str | None = None, limit: int = Query(100, le=500)):
    with service_tx() as conn:
        return rows(conn, """select u.id::text, u.email, u.role, u.status, u.created_at, u.last_seen_at, p.display_name,
                                    auth_email_confirmed_at(u.id) email_confirmed_at
                             from users u left join profiles p on p.user_id=u.id
                             where cast(:q as text) is null or u.email ilike :p order by u.created_at desc limit :n""",
                    q=q, p=f"%{q}%", n=limit)


class UserPatch(BaseModel):
    role: Literal["user", "admin"] | None = None
    status: Literal["active", "suspended"] | None = None


@router.patch("/users/{uid}")
def update_user(uid: str, body: UserPatch, admin: CurrentUser = Depends(require_admin)):
    data = body.model_dump(exclude_none=True)
    if uid == admin.id and data.get("role") == "user":
        raise HTTPException(422, "You cannot remove your own admin role")
    if not data:
        raise HTTPException(422, "nothing to update")
    with service_tx(actor_id=admin.id) as conn:
        r = one(conn, f"update users set {', '.join(f'{k}=:{k}' for k in data)} where id=cast(:id as uuid) "
                      "returning id::text, email, role, status", **data, id=uid)
    if not r:
        raise HTTPException(404, "User not found")
    return r


@router.get("/providers")
def providers():
    return provider_status()


@router.get("/jobs")
def jobs(limit: int = Query(50, le=500)):
    with service_tx() as conn:
        return rows(conn, "select * from job_runs order by started_at desc limit :n", n=limit)


@router.get("/errors")
def errors(limit: int = Query(50, le=500)):
    try:
        recent = redis_client().lrange("errors:recent", 0, limit - 1)
    except Exception:  # noqa: BLE001
        recent = []
    with service_tx() as conn:
        failed = rows(conn, "select job_name, error, started_at from job_runs where status='failed' order by started_at desc limit :n", n=limit)
    return {"api_errors": recent, "failed_jobs": failed}


@router.get("/models")
def models(symbol: str | None = None):
    with service_tx() as conn:
        return rows(conn, """select m.id, s.symbol, m.model_name, m.version, m.horizon_sessions, m.status, m.trained_at,
                                    m.metrics->'rmse_return' rmse, m.metrics->'baseline_random_walk'->'rmse_return' rw_rmse,
                                    m.metrics->'directional_accuracy' dir_acc, m.metrics->'interval_coverage' coverage,
                                    m.train_start, m.train_end
                             from model_versions m join stocks s on s.id=m.stock_id
                             where cast(:sym as text) is null or s.symbol=upper(:sym)
                             order by m.trained_at desc, m.horizon_sessions, m.model_name limit 300""", sym=symbol)


class ModelPatch(BaseModel):
    status: Literal["active", "archived"]


@router.patch("/models/{mid}")
def set_model_status(mid: int, body: ModelPatch, admin: CurrentUser = Depends(require_admin)):
    with service_tx(actor_id=admin.id) as conn:
        r = one(conn, "update model_versions set status=:s where id=:id returning id, model_name, version, status", s=body.status, id=mid)
        if r and body.status == "active":
            conn.execute(text("""update model_versions set status='archived' where id<>:id and status='active' and
                                 (stock_id, horizon_sessions, model_name) = (select stock_id, horizon_sessions, model_name
                                 from model_versions where id=:id)"""), {"id": mid})
    if not r:
        raise HTTPException(404, "Model version not found")
    return r


class TrainIn(BaseModel):
    symbol: str
    exchange: str | None = None
    horizons: list[Literal[1, 3, 5, 10, 30]] = [1, 3, 5, 10, 30]
    index_symbol: str | None = None


def _train(body: TrainIn):
    cmd = [sys.executable, "-m", "stockmind_ml.train", "--symbol", body.symbol, "--horizons", *map(str, body.horizons)]
    if body.exchange:
        cmd += ["--exchange", body.exchange]
    if body.index_symbol:
        cmd += ["--index-symbol", body.index_symbol]
    with record_job(f"train:{body.symbol}") as detail:
        p = subprocess.run(cmd, cwd=ROOT / "ml", capture_output=True, text=True, timeout=3600)
        detail["log_tail"] = (p.stdout + p.stderr)[-3000:]
        if p.returncode != 0:
            raise RuntimeError(detail["log_tail"][-800:])


@router.post("/train", status_code=202)
def train(body: TrainIn, bg: BackgroundTasks):
    bg.add_task(_train, body)
    return {"status": "queued", "symbol": body.symbol, "horizons": body.horizons}


@router.get("/usage")
def usage():
    with service_tx() as conn:
        return one(conn, """select (select count(*) from users where created_at > now() - interval '7 days') new_users_7d,
                                   (select count(*) from users where last_seen_at > now() - interval '24 hours') active_users_24h,
                                   (select count(*) from portfolio_transactions where executed_at > now() - interval '7 days') trades_7d,
                                   (select count(*) from backtest_runs where created_at > now() - interval '7 days') backtests_7d,
                                   (select count(*) from notification_logs where created_at > now() - interval '7 days') notifications_7d,
                                   (select count(*) from watchlist_items) watchlist_items""")


@router.post("/jobs/{name}", status_code=202)
def run_job(name: Literal["refresh_quotes", "evaluate_alerts", "evaluate_predictions", "refresh_daily_bars", "refresh_news"],
            bg: BackgroundTasks):
    from ..workers import jobs as j
    bg.add_task(getattr(j, name))
    return {"status": "queued", "job": name}
