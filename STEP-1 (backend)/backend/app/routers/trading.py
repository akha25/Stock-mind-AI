"""/api/portfolio, /api/paper-trading, /api/backtesting, /api/assistant."""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from ..core.db import one, rows, service_tx, user_tx
from ..core.security import CurrentUser, get_current_user
from ..services import assistant as assistant_svc
from ..services import trading as trade_svc
from ..services.analytics import portfolio_summary
from ..services.backtest import STRATEGIES, run_backtest
from ..services.market_data import fetch_and_store_bars, load_instrument
from ..services.providers.base import ProviderError

portfolio = APIRouter(prefix="/api/portfolio", tags=["portfolio"])
paper = APIRouter(prefix="/api/paper-trading", tags=["paper-trading"])
backtesting = APIRouter(prefix="/api/backtesting", tags=["backtesting"])
assistant = APIRouter(prefix="/api/assistant", tags=["assistant"])


@portfolio.get("")
def get_portfolio(user: CurrentUser = Depends(get_current_user)):
    return portfolio_summary(user.id)


@portfolio.get("/transactions")
def transactions(limit: int = Query(100, le=1000), user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        return rows(conn, """select t.id::text, s.symbol, e.code exchange, t.side, t.quantity, t.price, t.gross_amount, t.charges,
                                    t.charges_breakdown, t.net_amount, t.realized_pnl, t.price_data_type, t.price_as_of,
                                    t.executed_at, p.base_currency currency
                             from portfolio_transactions t join stocks s on s.id=t.stock_id
                             join exchanges e on e.id=s.exchange_id join portfolios p on p.id=t.portfolio_id
                             order by t.executed_at desc limit :n""", n=limit)


class Order(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    exchange: str | None = None
    side: Literal["buy", "sell"]
    quantity: int = Field(gt=0, le=1_000_000)
    idempotency_key: str | None = Field(None, max_length=64)


@paper.post("/orders", status_code=201)
def place(order: Order, user: CurrentUser = Depends(get_current_user)):
    return trade_svc.place_order(user.id, order.symbol, order.side, order.quantity, order.idempotency_key, order.exchange)


@paper.post("/preview")
def preview(order: Order, user: CurrentUser = Depends(get_current_user)):
    from decimal import Decimal
    from ..services.market_data import get_quote
    q = get_quote(order.symbol, order.exchange)
    ch = trade_svc.compute_charges(q["currency"], q["exchange"], order.side, Decimal(order.quantity), Decimal(str(q["price"])))
    gross = order.quantity * q["price"]
    return {"price": q["price"], "data_type": q["data_type"], "as_of": q["as_of"], "currency": q["currency"],
            "gross": gross, "charges": float(ch["total"]), "breakdown": ch["items"],
            "net": gross + float(ch["total"]) if order.side == "buy" else gross - float(ch["total"])}


class ResetBody(BaseModel):
    currency: Literal["INR", "USD"] = "INR"
    confirm: bool

    @model_validator(mode="after")
    def must_confirm(self):
        if not self.confirm:
            raise ValueError("confirm must be true")
        return self


@paper.post("/reset")
def reset(body: ResetBody, user: CurrentUser = Depends(get_current_user)):
    trade_svc.reset_portfolio(user.id, body.currency)
    return {"status": "reset"}


# ------------------------------------------------------------------ backtesting
class BacktestIn(BaseModel):
    symbol: str
    exchange: str | None = None
    strategy: Literal["sma_crossover", "rsi_reversion", "macd_crossover", "bollinger_reversion", "custom"]
    params: dict = Field(default_factory=dict)
    start_date: date
    end_date: date
    initial_capital: float = Field(1_000_000, gt=0, le=1e10)
    transaction_cost_bps: float = Field(10, ge=0, le=500)
    slippage_bps: float = Field(5, ge=0, le=500)
    stop_loss_pct: float | None = Field(None, gt=0, lt=100)
    take_profit_pct: float | None = Field(None, gt=0, le=1000)

    @model_validator(mode="after")
    def dates(self):
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


def _daily_frame(conn, stock_id: int) -> pd.DataFrame:
    r = rows(conn, "select ts, open, high, low, close, volume from historical_prices where stock_id=:s and interval='1day' order by ts",
             s=stock_id)
    if not r:
        return pd.DataFrame()
    df = pd.DataFrame(r).set_index("ts")
    df.index = pd.to_datetime(df.index, utc=True)
    return df.astype(float)


@backtesting.get("/strategies")
def strategies():
    return STRATEGIES


@backtesting.post("/run", status_code=201)
def run(body: BacktestIn, user: CurrentUser = Depends(get_current_user)):
    inst, _ = load_instrument(body.symbol, body.exchange)
    with service_tx() as conn:
        df = _daily_frame(conn, inst.id)
    if df.empty or df.index[0].date() > body.start_date:
        try:
            fetch_and_store_bars(inst, "1day", 5000)
        except ProviderError as e:
            if df.empty:
                raise HTTPException(503, f"No daily history for {inst.symbol}: {e}")
        with service_tx() as conn:
            df = _daily_frame(conn, inst.id)
    bench_sym = "NIFTY50" if inst.market == "IN" else "SPY"
    with service_tx() as conn:
        b = one(conn, "select id from stocks where symbol=:s", s=bench_sym)
        bench = _daily_frame(conn, b["id"]) if b else None
    try:
        res = run_backtest(df, body.strategy, body.params, body.start_date, body.end_date, body.initial_capital,
                           body.transaction_cost_bps, body.slippage_bps, body.stop_loss_pct, body.take_profit_pct, bench)
    except ValueError as e:
        raise HTTPException(422, str(e))
    params = {**res["params"], "stop_loss_pct": body.stop_loss_pct, "take_profit_pct": body.take_profit_pct}
    with user_tx(user.id) as conn:
        rid = one(conn, """insert into backtest_runs(user_id, stock_id, strategy, params, start_date, end_date, initial_capital,
                             transaction_cost_bps, slippage_bps, status, metrics, equity_curve, trades, data_hash)
                           values (:u,:s,:st,cast(:p as jsonb),:sd,:ed,:ic,:tc,:sl,'completed',cast(:m as jsonb),
                                   cast(:eq as jsonb),cast(:tr as jsonb),:h) returning id::text""",
                  u=user.id, s=inst.id, st=body.strategy, p=json.dumps(params), sd=body.start_date, ed=body.end_date,
                  ic=body.initial_capital, tc=body.transaction_cost_bps, sl=body.slippage_bps, m=json.dumps(res["metrics"]),
                  eq=json.dumps(res["equity_curve"]), tr=json.dumps(res["trades"]), h=res["data_hash"])["id"]
    return {"id": rid, "symbol": inst.symbol, "strategy": body.strategy, **res, "benchmark_symbol": bench_sym}


@backtesting.get("/runs")
def runs(user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        return rows(conn, """select b.id::text, s.symbol, b.strategy, b.params, b.start_date, b.end_date, b.metrics, b.created_at
                             from backtest_runs b join stocks s on s.id=b.stock_id order by b.created_at desc limit 50""")


@backtesting.get("/runs/{rid}")
def run_detail(rid: str, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        r = one(conn, """select b.*, b.id::text id, s.symbol from backtest_runs b join stocks s on s.id=b.stock_id
                         where b.id=cast(:id as uuid)""", id=rid)
    if not r:
        raise HTTPException(404, "Backtest not found")
    return r


@backtesting.delete("/runs/{rid}", status_code=204)
def delete_run(rid: str, user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        if not one(conn, "delete from backtest_runs where id=cast(:id as uuid) returning id", id=rid):
            raise HTTPException(404, "Backtest not found")


# ------------------------------------------------------------------ assistant
class Ask(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    question: str = Field(min_length=3, max_length=500)


@assistant.post("/ask")
def ask(body: Ask, user: CurrentUser = Depends(get_current_user)):
    return assistant_svc.ask(body.symbol, body.question)
