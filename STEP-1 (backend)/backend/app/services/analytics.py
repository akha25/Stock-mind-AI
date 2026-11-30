"""Portfolio valuation and risk analytics from the transaction ledger + stored daily closes."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..core.db import rows, user_tx
from .trading import latest_prices

BENCHMARK = {"INR": "NIFTY50", "USD": "SPY"}


def portfolio_summary(user_id: str) -> list[dict]:
    with user_tx(user_id) as conn:
        pfs = rows(conn, "select * from portfolios where user_id=:u order by is_default desc, created_at", u=user_id)
        out = []
        for pf in pfs:
            pos = rows(conn, """select p.*, s.symbol, s.name, s.sector, e.code exchange from portfolio_positions p
                                join stocks s on s.id=p.stock_id join exchanges e on e.id=s.exchange_id
                                where p.portfolio_id=:p order by s.symbol""", p=pf["id"])
            prices = latest_prices(conn, [p["stock_id"] for p in pos])
            holdings, invested, value, day_pnl, realized = [], 0.0, 0.0, 0.0, 0.0
            for p in pos:
                realized += float(p["realized_pnl"])
                q = float(p["quantity"])
                if q == 0:
                    continue
                px = prices.get(p["stock_id"], {})
                last = float(px["price"]) if px.get("price") is not None else None
                prev = float(px["prev_close"]) if px.get("prev_close") is not None else None
                cost = q * float(p["avg_cost"])
                mv = q * last if last is not None else None
                invested += cost
                value += mv if mv is not None else cost
                if last is not None and prev:
                    day_pnl += q * (last - prev)
                holdings.append({"symbol": p["symbol"], "name": p["name"], "exchange": p["exchange"], "sector": p["sector"],
                                 "quantity": q, "avg_cost": float(p["avg_cost"]), "last_price": last,
                                 "price_data_type": px.get("data_type"), "price_as_of": px.get("as_of"),
                                 "market_value": mv, "unrealized_pnl": (mv - cost) if mv is not None else None,
                                 "unrealized_pnl_pct": ((mv / cost - 1) * 100) if mv is not None and cost else None,
                                 "realized_pnl": float(p["realized_pnl"])})
            cash = float(pf["cash_balance"])
            total = cash + value
            for h in holdings:
                h["weight_pct"] = (h["market_value"] or 0) / total * 100 if total else 0
            sectors: dict[str, float] = {}
            for h in holdings:
                sectors[h["sector"] or "Other"] = sectors.get(h["sector"] or "Other", 0) + (h["market_value"] or 0)
            out.append({
                "id": str(pf["id"]), "name": pf["name"], "currency": pf["base_currency"],
                "initial_cash": float(pf["initial_cash"]), "cash_balance": cash, "invested_cost": invested,
                "holdings_value": value, "total_value": total, "total_return": total - float(pf["initial_cash"]),
                "total_return_pct": (total / float(pf["initial_cash"]) - 1) * 100,
                "unrealized_pnl": value - invested, "realized_pnl": realized, "day_pnl": day_pnl,
                "holdings": holdings,
                "asset_allocation": [{"name": "Cash", "value": cash}] + [{"name": h["symbol"], "value": h["market_value"] or 0} for h in holdings],
                "sector_allocation": [{"name": k, "value": v} for k, v in sorted(sectors.items(), key=lambda x: -x[1])],
                "risk": equity_curve_metrics(conn, pf),
            })
        return out


def equity_curve_metrics(conn, pf: dict) -> dict:
    tx = rows(conn, """select t.stock_id, t.side, t.quantity, t.net_amount, t.executed_at from portfolio_transactions t
                       where t.portfolio_id=:p order by executed_at""", p=pf["id"])
    if not tx:
        return {"note": "No trades yet."}
    start = pd.Timestamp(tx[0]["executed_at"]).tz_convert("UTC").normalize()
    ids = sorted({t["stock_id"] for t in tx})
    px = rows(conn, """select stock_id, ts, close from historical_prices where interval='1day' and stock_id = any(:ids)
                       and ts >= :s - interval '7 days' order by ts""", ids=ids, s=start.to_pydatetime())
    if not px:
        return {"note": "Daily closes for held stocks are not yet stored; risk metrics unavailable."}
    closes = pd.DataFrame(px).pivot(index="ts", columns="stock_id", values="close").astype(float).ffill()
    closes.index = pd.to_datetime(closes.index, utc=True).normalize()
    days = closes.index[closes.index >= start]
    if len(days) < 2:
        return {"note": "Fewer than 2 trading days since first trade; risk metrics need more history."}
    holdings = {i: 0.0 for i in ids}
    cash = float(pf["initial_cash"])
    ti = 0
    vals = []
    for d in days:
        while ti < len(tx) and pd.Timestamp(tx[ti]["executed_at"]).tz_convert("UTC").normalize() <= d:
            t = tx[ti]
            q = float(t["quantity"])
            holdings[t["stock_id"]] += q if t["side"] == "buy" else -q
            cash += -float(t["net_amount"]) if t["side"] == "buy" else float(t["net_amount"])
            ti += 1
        vals.append(cash + sum(holdings[i] * closes.at[d, i] for i in ids if not np.isnan(closes.at[d, i])))
    eq = pd.Series(vals, index=days)
    r = eq.pct_change().dropna()
    dd = eq / eq.cummax() - 1
    bench = BENCHMARK.get(pf["base_currency"])
    b = rows(conn, """select h.ts, h.close from historical_prices h join stocks s on s.id=h.stock_id
                      where s.symbol=:b and h.interval='1day' and h.ts >= :s order by h.ts""", b=bench, s=days[0].to_pydatetime())
    bench_ret = (float(b[-1]["close"]) / float(b[0]["close"]) - 1) * 100 if len(b) >= 2 else None
    return {"days": len(eq), "volatility_annualized_pct": float(r.std() * np.sqrt(252) * 100) if len(r) > 1 else None,
            "max_drawdown_pct": float(dd.min() * 100), "period_return_pct": float((eq.iloc[-1] / eq.iloc[0] - 1) * 100),
            "benchmark": bench, "benchmark_return_pct": bench_ret,
            "equity_curve": [{"time": int(d.timestamp()), "value": round(v, 2)} for d, v in eq.items()]}
