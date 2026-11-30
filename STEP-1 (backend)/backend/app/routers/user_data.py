"""/api/predictions, /api/screener, /api/watchlists, /api/alerts (+ notifications)."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from ..core.db import one, rows, service_tx, user_tx
from ..core.security import CurrentUser, get_current_user
from ..services.market_data import load_instrument

predictions = APIRouter(prefix="/api/predictions", tags=["predictions"])
screener = APIRouter(prefix="/api/screener", tags=["screener"])
watchlists = APIRouter(prefix="/api/watchlists", tags=["watchlists"])
alerts = APIRouter(prefix="/api/alerts", tags=["alerts"])

LIMITATIONS = [
    "Forecasts are statistical estimates from historical prices and indicators; they are not guarantees.",
    "Daily stock returns are close to unpredictable. Compare every model with the random-walk baseline shown.",
    "Intervals are empirical 80% ranges from out-of-sample errors; roughly 1 in 5 outcomes should fall outside.",
    "Models do not know about future news, earnings, policy changes or market shocks.",
]


# ------------------------------------------------------------------ predictions
@predictions.get("/{symbol}")
def get_predictions(symbol: str, exchange: str | None = None):
    inst, _ = load_instrument(symbol, exchange)
    with service_tx() as conn:
        r = rows(conn, """select p.id, m.model_name, m.version, m.trained_at, m.train_start, m.train_end, p.horizon_sessions,
                                 p.as_of_date, p.target_date, p.base_close, p.expected_return, p.predicted_price,
                                 p.lower_price, p.upper_price, p.interval_level, m.metrics, m.feature_importance
                          from predictions p join model_versions m on m.id=p.model_version_id
                          where p.stock_id=:s and m.status='active'
                            and p.as_of_date = (select max(as_of_date) from predictions where model_version_id=m.id)
                          order by p.horizon_sessions, m.model_name""", s=inst.id)
    out: dict[int, dict] = {}
    for x in r:
        h = x["horizon_sessions"]
        met = x["metrics"]
        entry = {"model_name": x["model_name"], "model_version": x["version"], "last_trained_at": x["trained_at"],
                 "training_window": [str(x["train_start"]), str(x["train_end"])],
                 "as_of_date": str(x["as_of_date"]), "target_date": str(x["target_date"]),
                 "base_close": float(x["base_close"]), "expected_return_pct": float(x["expected_return"]) * 100,
                 "predicted_price": float(x["predicted_price"]),
                 "forecast_range": [float(x["lower_price"]), float(x["upper_price"])],
                 "interval_level": float(x["interval_level"]),
                 "validation": {k: met.get(k) for k in ("mae_price", "rmse_price", "rmse_return", "mae_return",
                                                         "directional_accuracy", "interval_coverage", "n", "test_period",
                                                         "folds", "skill_vs_random_walk_pct", "beats_random_walk_rmse")},
                 "benchmark": {"random_walk": {k: met["baseline_random_walk"].get(k) for k in ("rmse_return", "mae_price", "rmse_price")},
                               "always_up_directional_rate": met.get("directional_baseline_always_up")},
                 "feature_importance": dict(list((x["feature_importance"] or {}).items())[:10])}
        out.setdefault(h, {"horizon_sessions": h, "models": []})["models"].append(entry)
    if not out:
        raise HTTPException(404, f"No trained models for {inst.symbol} yet. An administrator can train them from the admin panel.")
    for h, v in out.items():
        ens = next((m for m in v["models"] if m["model_name"] == "ensemble"), None)
        v["headline"] = ens
        v["warning"] = (None if ens and ens["validation"]["beats_random_walk_rmse"] else
                        "On unseen test data this ensemble did not beat a naive 'no change' forecast for this horizon.")
    return {"symbol": inst.symbol, "exchange": inst.exchange, "currency": inst.currency,
            "horizons": [out[k] for k in sorted(out)], "limitations": LIMITATIONS}


@predictions.get("/{symbol}/track-record")
def track_record(symbol: str, horizon: int = 1, limit: int = Query(60, le=500)):
    inst, _ = load_instrument(symbol)
    with service_tx() as conn:
        return rows(conn, """select p.as_of_date, p.target_date, p.base_close, p.predicted_price, p.lower_price, p.upper_price,
                                    e.actual_close, e.direction_correct, e.within_interval, m.model_name, m.version
                             from predictions p join model_versions m on m.id=p.model_version_id
                             left join prediction_evaluations e on e.prediction_id=p.id
                             where p.stock_id=:s and p.horizon_sessions=:h and m.model_name='ensemble'
                             order by p.as_of_date desc limit :n""", s=inst.id, h=horizon, n=limit)


# ------------------------------------------------------------------ screener
class Range(BaseModel):
    min: float | None = None
    max: float | None = None


class ScreenerQuery(BaseModel):
    exchange: str | None = "NSE"
    sectors: list[str] | None = None
    price: Range | None = None
    market_cap: Range | None = None
    volume: Range | None = None
    change_pct: Range | None = None
    rsi: Range | None = None
    macd_hist: Range | None = None
    pe: Range | None = None
    pb: Range | None = None
    roe: Range | None = None
    revenue_growth: Range | None = None
    profit_growth: Range | None = None
    volatility: Range | None = None
    search: str | None = None
    sort_by: Literal["symbol", "price", "change_pct", "volume", "market_cap", "rsi", "volatility", "pe"] = "symbol"
    sort_dir: Literal["asc", "desc"] = "asc"
    limit: int = Field(100, le=500)


SCREEN_SQL = """
with snap as (
  select distinct on (stock_id) stock_id, price, change_pct, volume, data_type, as_of
  from market_snapshots order by stock_id, as_of desc),
ti as (
  select distinct on (stock_id) stock_id, (values->>'rsi_14')::numeric rsi, (values->>'macd_hist')::numeric macd_hist
  from technical_indicators where interval='1day' order by stock_id, ts desc),
vol as (
  select stock_id, stddev_samp(lr) * sqrt(252) * 100 as volatility from (
    select stock_id, ln(close / lag(close) over (partition by stock_id order by ts)) lr,
           row_number() over (partition by stock_id order by ts desc) rn
    from historical_prices where interval='1day') x where rn <= 60 group by stock_id),
last_close as (
  select distinct on (stock_id) stock_id, close from historical_prices where interval='1day' order by stock_id, ts desc)
select s.symbol, s.name, e.code exchange, s.sector, s.currency, s.market_cap,
       coalesce(snap.price, last_close.close) price, snap.change_pct, snap.volume,
       coalesce(snap.data_type, case when last_close.close is not null then 'end_of_day' end) data_type,
       ti.rsi, ti.macd_hist, vol.volatility,
       (s.fundamentals->>'pe')::numeric pe, (s.fundamentals->>'pb')::numeric pb, (s.fundamentals->>'roe')::numeric roe,
       (s.fundamentals->>'revenue_growth')::numeric revenue_growth, (s.fundamentals->>'profit_growth')::numeric profit_growth
from stocks s join exchanges e on e.id=s.exchange_id
left join snap on snap.stock_id=s.id left join ti on ti.stock_id=s.id left join vol on vol.stock_id=s.id
left join last_close on last_close.stock_id=s.id
where s.is_active and s.instrument_type='equity'
"""
COLS = {"price": "coalesce(snap.price, last_close.close)", "market_cap": "s.market_cap", "volume": "snap.volume",
        "change_pct": "snap.change_pct", "rsi": "ti.rsi", "macd_hist": "ti.macd_hist", "volatility": "vol.volatility",
        "pe": "(s.fundamentals->>'pe')::numeric", "pb": "(s.fundamentals->>'pb')::numeric",
        "roe": "(s.fundamentals->>'roe')::numeric", "revenue_growth": "(s.fundamentals->>'revenue_growth')::numeric",
        "profit_growth": "(s.fundamentals->>'profit_growth')::numeric"}


@screener.post("/run")
def run_screener(q: ScreenerQuery):
    sql, p = SCREEN_SQL, {}
    if q.exchange:
        sql += " and e.code = :ex"
        p["ex"] = q.exchange
    if q.sectors:
        sql += " and s.sector = any(:sectors)"
        p["sectors"] = q.sectors
    if q.search:
        sql += " and (s.symbol ilike :srch or s.name ilike :srch)"
        p["srch"] = f"%{q.search}%"
    for f, col in COLS.items():
        rg: Range | None = getattr(q, f)
        if rg and rg.min is not None:
            sql += f" and {col} >= :{f}_min"
            p[f"{f}_min"] = rg.min
        if rg and rg.max is not None:
            sql += f" and {col} <= :{f}_max"
            p[f"{f}_max"] = rg.max
    order = "s.symbol" if q.sort_by == "symbol" else COLS[q.sort_by]
    sql += f" order by {order} {q.sort_dir} nulls last limit :lim"
    p["lim"] = q.limit
    with service_tx() as conn:
        res = rows(conn, sql, **p)
    fundamentals_loaded = any(r["pe"] is not None for r in res)
    return {"count": len(res), "results": res,
            "notes": [] if fundamentals_loaded else
            ["Fundamental fields (P/E, P/B, ROE, growth) are empty until a fundamentals provider is configured; "
             "filters on them will exclude stocks without data."]}


class Preset(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    query: ScreenerQuery


@screener.get("/presets")
def list_presets(user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        return one(conn, "select saved_screeners from user_preferences where user_id=:u", u=user.id)["saved_screeners"]


@screener.post("/presets", status_code=201)
def save_preset(body: Preset, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        cur = one(conn, "select saved_screeners from user_preferences where user_id=:u", u=user.id)["saved_screeners"]
        cur = [x for x in cur if x["name"] != body.name] + [body.model_dump()]
        conn.execute(text("update user_preferences set saved_screeners=cast(:s as jsonb) where user_id=:u"),
                     {"s": json.dumps(cur[-25:]), "u": user.id})
    return cur


@screener.delete("/presets/{name}")
def delete_preset(name: str, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        cur = one(conn, "select saved_screeners from user_preferences where user_id=:u", u=user.id)["saved_screeners"]
        cur = [x for x in cur if x["name"] != name]
        conn.execute(text("update user_preferences set saved_screeners=cast(:s as jsonb) where user_id=:u"),
                     {"s": json.dumps(cur), "u": user.id})
    return cur


# ------------------------------------------------------------------ watchlists
class WatchlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class ItemIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    exchange: str | None = None
    tracked_indicators: list[str] | None = None
    notes: str | None = Field(None, max_length=500)


class Reorder(BaseModel):
    ids: list[str]


@watchlists.get("")
def list_watchlists(user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        lists = rows(conn, "select id::text, name, position, created_at from watchlists order by position, created_at")
        items = rows(conn, """
          select i.id::text, i.watchlist_id::text, i.position, i.tracked_indicators, i.notes, s.symbol, s.name,
                 e.code exchange, s.currency, snap.price, snap.change, snap.change_pct, snap.data_type, snap.as_of,
                 ti.values as indicators
          from watchlist_items i join stocks s on s.id=i.stock_id join exchanges e on e.id=s.exchange_id
          left join lateral (select price, change, change_pct, data_type, as_of from market_snapshots m
                             where m.stock_id=s.id order by as_of desc limit 1) snap on true
          left join lateral (select values from technical_indicators t where t.stock_id=s.id and t.interval='1day'
                             order by ts desc limit 1) ti on true
          order by i.position, i.created_at""")
    for wl in lists:
        wl["items"] = [{**i, "indicators": {k: (i["indicators"] or {}).get(k) for k in i["tracked_indicators"]}}
                       for i in items if i["watchlist_id"] == wl["id"]]
    return lists


@watchlists.post("", status_code=201)
def create_watchlist(body: WatchlistIn, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        if one(conn, "select 1 x from watchlists where name=:n", n=body.name):
            raise HTTPException(409, "A watchlist with that name already exists")
        return one(conn, """insert into watchlists(user_id, name, position)
                            values (:u, :n, coalesce((select max(position)+1 from watchlists), 0))
                            returning id::text, name, position""", u=user.id, n=body.name)


@watchlists.patch("/{wid}")
def rename_watchlist(wid: str, body: WatchlistIn, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        r = one(conn, "update watchlists set name=:n where id=cast(:id as uuid) returning id::text, name", n=body.name, id=wid)
    if not r:
        raise HTTPException(404, "Watchlist not found")
    return r


@watchlists.delete("/{wid}", status_code=204)
def delete_watchlist(wid: str, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        if not one(conn, "delete from watchlists where id=cast(:id as uuid) returning id", id=wid):
            raise HTTPException(404, "Watchlist not found")


@watchlists.put("/order")
def reorder_watchlists(body: Reorder, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        for i, wid in enumerate(body.ids):
            conn.execute(text("update watchlists set position=:p where id=cast(:id as uuid)"), {"p": i, "id": wid})
    return {"status": "ok"}


@watchlists.post("/{wid}/items", status_code=201)
def add_item(wid: str, body: ItemIn, user: CurrentUser = Depends(get_current_user)):
    inst, _ = load_instrument(body.symbol, body.exchange)
    with user_tx(user.id) as conn:
        if not one(conn, "select 1 x from watchlists where id=cast(:id as uuid)", id=wid):
            raise HTTPException(404, "Watchlist not found")
        r = one(conn, """insert into watchlist_items(watchlist_id, user_id, stock_id, position, tracked_indicators, notes)
                         values (cast(:w as uuid), :u, :s,
                                 coalesce((select max(position)+1 from watchlist_items where watchlist_id=cast(:w as uuid)), 0),
                                 coalesce(:ti, array['rsi_14','macd']), :notes)
                         on conflict (watchlist_id, stock_id) do nothing returning id::text""",
                w=wid, u=user.id, s=inst.id, ti=body.tracked_indicators, notes=body.notes)
    if not r:
        raise HTTPException(409, f"{inst.symbol} is already in this watchlist")
    return {"id": r["id"], "symbol": inst.symbol}


@watchlists.delete("/{wid}/items/{item_id}", status_code=204)
def remove_item(wid: str, item_id: str, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        if not one(conn, "delete from watchlist_items where id=cast(:i as uuid) and watchlist_id=cast(:w as uuid) returning id",
                   i=item_id, w=wid):
            raise HTTPException(404, "Item not found")


@watchlists.put("/{wid}/items/order")
def reorder_items(wid: str, body: Reorder, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        for i, iid in enumerate(body.ids):
            conn.execute(text("update watchlist_items set position=:p where id=cast(:id as uuid) and watchlist_id=cast(:w as uuid)"),
                         {"p": i, "id": iid, "w": wid})
    return {"status": "ok"}


# ------------------------------------------------------------------ alerts & notifications
AlertType = Literal["price_above", "price_below", "pct_change_above", "pct_change_below", "rsi_above", "rsi_below",
                    "volume_spike", "technical_condition", "prediction_update", "news"]


class AlertIn(BaseModel):
    symbol: str
    exchange: str | None = None
    alert_type: AlertType
    threshold: float | None = None
    params: dict = Field(default_factory=dict)
    channels: list[Literal["in_app", "email"]] = ["in_app"]
    repeat: bool = False
    cooldown_minutes: int = Field(60, ge=0, le=10080)


class AlertPatch(BaseModel):
    status: Literal["active", "paused"] | None = None
    threshold: float | None = None
    channels: list[Literal["in_app", "email"]] | None = None
    repeat: bool | None = None


@alerts.get("")
def list_alerts(user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        return rows(conn, """select a.id::text, s.symbol, e.code exchange, a.alert_type, a.threshold, a.params, a.channels,
                                    a.status, a.repeat, a.cooldown_minutes, a.last_triggered_at, a.trigger_count, a.created_at
                             from price_alerts a join stocks s on s.id=a.stock_id join exchanges e on e.id=s.exchange_id
                             order by a.created_at desc""")


@alerts.post("", status_code=201)
def create_alert(body: AlertIn, user: CurrentUser = Depends(get_current_user)):
    needs_threshold = body.alert_type not in ("prediction_update", "news", "technical_condition")
    if needs_threshold and body.threshold is None:
        raise HTTPException(422, "threshold is required for this alert type")
    if body.alert_type == "technical_condition" and not {"indicator", "op"} <= body.params.keys():
        raise HTTPException(422, "technical_condition needs params.indicator and params.op (and threshold or params.compare_to)")
    inst, _ = load_instrument(body.symbol, body.exchange)
    with user_tx(user.id) as conn:
        return one(conn, """insert into price_alerts(user_id, stock_id, alert_type, threshold, params, channels, repeat, cooldown_minutes)
                            values (:u,:s,:t,:th,cast(:p as jsonb),:ch,:rep,:cd) returning id::text, status""",
                   u=user.id, s=inst.id, t=body.alert_type, th=body.threshold, p=json.dumps(body.params),
                   ch=body.channels, rep=body.repeat, cd=body.cooldown_minutes)


@alerts.patch("/{aid}")
def update_alert(aid: str, body: AlertPatch, user: CurrentUser = Depends(get_current_user)):
    data = body.model_dump(exclude_none=True)
    if not data:
        raise HTTPException(422, "nothing to update")
    with user_tx(user.id) as conn:
        r = one(conn, f"update price_alerts set {', '.join(f'{k}=:{k}' for k in data)} where id=cast(:id as uuid) "
                      "returning id::text, status", **data, id=aid)
    if not r:
        raise HTTPException(404, "Alert not found")
    return r


@alerts.delete("/{aid}", status_code=204)
def delete_alert(aid: str, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        if not one(conn, "delete from price_alerts where id=cast(:id as uuid) returning id", id=aid):
            raise HTTPException(404, "Alert not found")


@alerts.get("/notifications")
def notifications(unread_only: bool = False, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        return rows(conn, """select id::text, alert_id::text, channel, title, body, payload, status, created_at, read_at
                             from notification_logs where channel='in_app'""" +
                    (" and read_at is null" if unread_only else "") + " order by created_at desc limit 100")


@alerts.post("/notifications/read-all")
def read_all(user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        conn.execute(text("update notification_logs set status='read', read_at=now() where read_at is null"))
    return {"status": "ok"}
