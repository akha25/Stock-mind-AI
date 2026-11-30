"""Paper-trading engine. Virtual money only — there is no broker integration."""
from __future__ import annotations

import json
import os

from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import text

from ..core.config import get_settings
from ..core.db import one, rows, service_tx
from .market_data import get_quote

D = Decimal
TWO = D("0.01")
FOUR = D("0.0001")

# Charge schedules are approximations of published Indian (equity delivery) and US
# regulatory fees. They are configuration, not law — verify against current
# exchange/SEBI/SEC circulars before relying on them.
CHARGES = {
    "INR": {
        "brokerage_pct": D("0"),            # most discount brokers: zero brokerage on delivery
        "brokerage_cap": D("20"),
        "stt_pct": D("0.001"),              # 0.1% on buy and sell (delivery)
        "exchange_txn_pct": {"NSE": D("0.0000297"), "BSE": D("0.0000375")},
        "sebi_pct": D("0.000001"),          # ₹10 per crore
        "stamp_buy_pct": D("0.00015"),      # 0.015% on buy
        "gst_pct": D("0.18"),               # on brokerage + exchange + SEBI fees
        "dp_sell_flat": D("15.93"),         # depository charge per scrip per sell day (incl. GST)
    },
    "USD": {
        "sec_fee_sell_pct": D("0.0000278"),
        "taf_per_share": D("0.000166"),
        "taf_cap": D("8.30"),
    },
}


def compute_charges(currency: str, exchange: str, side: str, qty: D, price: D) -> dict:
    turnover = (qty * price)
    c: dict[str, D] = {}
    if currency == "INR":
        s = CHARGES["INR"]
        c["brokerage"] = min(turnover * s["brokerage_pct"], s["brokerage_cap"])
        c["stt"] = turnover * s["stt_pct"]
        c["exchange_txn"] = turnover * s["exchange_txn_pct"].get(exchange, D("0.0000297"))
        c["sebi"] = turnover * s["sebi_pct"]
        c["stamp_duty"] = turnover * s["stamp_buy_pct"] if side == "buy" else D(0)
        c["gst"] = (c["brokerage"] + c["exchange_txn"] + c["sebi"]) * s["gst_pct"]
        c["dp_charges"] = s["dp_sell_flat"] if side == "sell" else D(0)
    else:
        s = CHARGES["USD"]
        c["sec_fee"] = turnover * s["sec_fee_sell_pct"] if side == "sell" else D(0)
        c["finra_taf"] = min(qty * s["taf_per_share"], s["taf_cap"]) if side == "sell" else D(0)
    c = {k: v.quantize(FOUR, ROUND_HALF_UP) for k, v in c.items()}
    return {"items": {k: str(v) for k, v in c.items()}, "total": sum(c.values(), D(0)).quantize(FOUR, ROUND_HALF_UP)}


def ensure_portfolio(conn, user_id: str, currency: str) -> dict:
    p = one(conn, "select * from portfolios where user_id=:u and base_currency=:c order by is_default desc limit 1",
            u=user_id, c=currency)
    if p:
        return p
    s = get_settings()
    cash = s.paper_initial_cash if currency == "INR" else float(os.environ.get("PAPER_INITIAL_CASH_USD", "12000"))
    conn.execute(text("""insert into portfolios(user_id, name, base_currency, initial_cash, cash_balance, is_default)
                         values (:u, :n, :c, :cash, :cash, false) on conflict do nothing"""),
                 {"u": user_id, "n": f"Paper Portfolio ({currency})", "c": currency, "cash": cash})
    return one(conn, "select * from portfolios where user_id=:u and base_currency=:c limit 1", u=user_id, c=currency)


def place_order(user_id: str, symbol: str, side: str, quantity: float, idempotency_key: str | None = None,
                exchange: str | None = None) -> dict:
    if side not in ("buy", "sell"):
        raise HTTPException(422, "side must be buy or sell")
    qty = D(str(quantity))
    if qty <= 0 or qty != qty.to_integral_value():
        raise HTTPException(422, "quantity must be a positive whole number of shares")
    quote = get_quote(symbol, exchange)          # real provider quote; raises 503 if none
    if quote.get("stale"):
        raise HTTPException(409, "Only a stale stored price is available right now; order rejected to avoid "
                                 "filling at a price that may not reflect the market.")
    price = D(str(quote["price"])).quantize(FOUR)
    with service_tx(actor_id=user_id) as conn:
        if idempotency_key:
            dup = one(conn, "select id from portfolio_transactions where user_id=:u and idempotency_key=:k",
                      u=user_id, k=idempotency_key)
            if dup:
                return {"duplicate": True, "transaction_id": str(dup["id"])}
        stock = one(conn, """select s.id, s.instrument_type from stocks s join exchanges e on e.id=s.exchange_id
                             where s.symbol=:s and e.code=:e""", s=quote["symbol"], e=quote["exchange"])
        if stock["instrument_type"] == "index":
            raise HTTPException(422, "Indices cannot be traded")
        pf = ensure_portfolio(conn, user_id, quote["currency"])
        pf = one(conn, "select * from portfolios where id=:id for update", id=pf["id"])
        pos = one(conn, "select * from portfolio_positions where portfolio_id=:p and stock_id=:s for update",
                  p=pf["id"], s=stock["id"])
        gross = (qty * price).quantize(TWO, ROUND_HALF_UP)
        ch = compute_charges(quote["currency"], quote["exchange"], side, qty, price)
        cash = D(str(pf["cash_balance"]))
        realized = None
        if side == "buy":
            net = (gross + ch["total"]).quantize(TWO, ROUND_HALF_UP)
            if net > cash:
                raise HTTPException(422, f"Insufficient virtual cash: need {net}, available {cash}")
            old_q = D(str(pos["quantity"])) if pos else D(0)
            old_avg = D(str(pos["avg_cost"])) if pos else D(0)
            new_q = old_q + qty
            # average cost includes buy-side charges
            new_avg = ((old_q * old_avg + net) / new_q).quantize(FOUR, ROUND_HALF_UP)
            new_cash = cash - net
        else:
            held = D(str(pos["quantity"])) if pos else D(0)
            if qty > held:
                raise HTTPException(422, f"Cannot sell {qty}; you hold {held}")
            net = (gross - ch["total"]).quantize(TWO, ROUND_HALF_UP)
            avg = D(str(pos["avg_cost"]))
            realized = (net - qty * avg).quantize(TWO, ROUND_HALF_UP)
            new_q, new_avg = held - qty, avg if held - qty > 0 else D(0)
            new_cash = cash + net
        conn.execute(text("update portfolios set cash_balance=:c where id=:id"), {"c": new_cash, "id": pf["id"]})
        conn.execute(text("""
          insert into portfolio_positions(portfolio_id, user_id, stock_id, quantity, avg_cost, realized_pnl)
          values (:p, :u, :s, :q, :a, coalesce(:r, 0))
          on conflict (portfolio_id, stock_id) do update set quantity=:q, avg_cost=:a,
            realized_pnl = portfolio_positions.realized_pnl + coalesce(:r, 0)"""),
            {"p": pf["id"], "u": user_id, "s": stock["id"], "q": new_q, "a": new_avg, "r": realized})
        tx = one(conn, """
          insert into portfolio_transactions(portfolio_id, user_id, stock_id, side, quantity, price, gross_amount,
            charges, charges_breakdown, net_amount, realized_pnl, price_source, price_data_type, price_as_of, idempotency_key)
          values (:p,:u,:s,:side,:q,:price,:gross,:ch,cast(:cb as jsonb),:net,:r,:src,:dt,:asof,:k)
          returning id::text, executed_at""",
          p=pf["id"], u=user_id, s=stock["id"], side=side, q=qty, price=price, gross=gross, ch=ch["total"],
          cb=json.dumps(ch["items"]), net=net, r=realized, src=quote["provider"],
          dt=quote["data_type"], asof=quote["as_of"], k=idempotency_key)
    return {"transaction_id": tx["id"], "executed_at": tx["executed_at"], "symbol": quote["symbol"], "side": side,
            "quantity": str(qty), "price": str(price), "price_data_type": quote["data_type"],
            "price_as_of": quote["as_of"], "gross_amount": str(gross), "charges": str(ch["total"]),
            "charges_breakdown": ch["items"], "net_amount": str(net),
            "realized_pnl": str(realized) if realized is not None else None, "cash_balance": str(new_cash),
            "currency": quote["currency"]}


def reset_portfolio(user_id: str, currency: str = "INR") -> None:
    with service_tx(actor_id=user_id) as conn:
        pf = ensure_portfolio(conn, user_id, currency)
        conn.execute(text("delete from portfolio_positions where portfolio_id=:p"), {"p": pf["id"]})
        conn.execute(text("delete from portfolio_transactions where portfolio_id=:p"), {"p": pf["id"]})
        conn.execute(text("update portfolios set cash_balance=initial_cash where id=:p"), {"p": pf["id"]})


def latest_prices(conn, stock_ids: list[int]) -> dict[int, dict]:
    if not stock_ids:
        return {}
    r = rows(conn, """select distinct on (stock_id) stock_id, price, prev_close, data_type, as_of
                      from market_snapshots where stock_id = any(:ids) order by stock_id, as_of desc""", ids=stock_ids)
    out = {x["stock_id"]: x for x in r}
    missing = [i for i in stock_ids if i not in out]
    if missing:
        for x in rows(conn, """select distinct on (stock_id) stock_id, close as price, ts as as_of
                               from historical_prices where stock_id = any(:ids) and interval='1day'
                               order by stock_id, ts desc""", ids=missing):
            out[x["stock_id"]] = {**x, "prev_close": None, "data_type": "end_of_day"}
    return out
