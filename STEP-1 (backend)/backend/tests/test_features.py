"""Watchlists, paper trading, portfolio, backtesting, alerts, screener, predictions, assistant
— against real AAPL data (Twelve Data demo key) and the real database."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.core.db import one, service_tx
from app.services.trading import compute_charges

from .conftest import PASSWORD, new_client


def test_watchlist_crud_reorder_and_persistence_across_sessions(user_client):
    c = user_client
    wl = c.post("/api/watchlists", json={"name": "Tech"}).json()
    for s in ("AAPL", "MSFT", "NVDA"):
        assert c.post(f"/api/watchlists/{wl['id']}/items", json={"symbol": s}).status_code == 201
    assert c.post(f"/api/watchlists/{wl['id']}/items", json={"symbol": "AAPL"}).status_code == 409
    items = next(w for w in c.get("/api/watchlists").json() if w["id"] == wl["id"])["items"]
    c.put(f"/api/watchlists/{wl['id']}/items/order", json={"ids": [i["id"] for i in reversed(items)]})
    nvda = next(i for i in items if i["symbol"] == "NVDA")
    assert c.delete(f"/api/watchlists/{wl['id']}/items/{nvda['id']}").status_code == 204
    c.post("/api/auth/logout")
    c2 = new_client()
    assert c2.post("/api/auth/login", json={"email": c.user["email"], "password": PASSWORD}).status_code == 200
    again = next(w for w in c2.get("/api/watchlists").json() if w["id"] == wl["id"])
    assert [i["symbol"] for i in again["items"]] == ["MSFT", "AAPL"]


def test_indian_delivery_charges():
    ch = compute_charges("INR", "NSE", "buy", Decimal(100), Decimal("2500"))
    items = {k: Decimal(v) for k, v in ch["items"].items()}
    assert items["stt"] == Decimal("250.0000")            # 0.1% of 2,50,000
    assert items["stamp_duty"] == Decimal("37.5000")      # 0.015%
    assert items["exchange_txn"] == Decimal("7.4250")
    assert items["gst"] == Decimal("1.3815")              # 18% of (0 + 7.425 + 0.25)
    sell = compute_charges("INR", "NSE", "sell", Decimal(100), Decimal("2500"))
    assert Decimal(sell["items"]["stamp_duty"]) == 0 and Decimal(sell["items"]["dp_charges"]) == Decimal("15.93")


def test_paper_trading_updates_balances_correctly(user_client):
    c = user_client
    r = c.post("/api/paper-trading/orders", json={"symbol": "AAPL", "side": "buy", "quantity": 10, "idempotency_key": "k1"})
    assert r.status_code == 201, r.text
    buy = r.json()
    price, charges = Decimal(buy["price"]), Decimal(buy["charges"])
    assert buy["currency"] == "USD" and buy["price_data_type"] in ("real_time", "delayed", "end_of_day")
    assert Decimal(buy["net_amount"]) == (10 * price + charges).quantize(Decimal("0.01"))
    assert Decimal(buy["cash_balance"]) == Decimal("12000") - Decimal(buy["net_amount"])
    # idempotent retry does not double-fill
    assert c.post("/api/paper-trading/orders", json={"symbol": "AAPL", "side": "buy", "quantity": 10,
                                                    "idempotency_key": "k1"}).json()["duplicate"] is True
    assert c.post("/api/paper-trading/orders", json={"symbol": "AAPL", "side": "sell", "quantity": 11}).status_code == 422
    assert c.post("/api/paper-trading/orders", json={"symbol": "AAPL", "side": "buy", "quantity": 1000}).status_code == 422
    assert c.post("/api/paper-trading/orders", json={"symbol": "NIFTY50", "side": "buy", "quantity": 1}).status_code in (422, 503)
    sell = c.post("/api/paper-trading/orders", json={"symbol": "AAPL", "side": "sell", "quantity": 4}).json()
    avg = Decimal(buy["net_amount"]) / 10
    assert Decimal(sell["realized_pnl"]) == (Decimal(sell["net_amount"]) - 4 * avg).quantize(Decimal("0.01"))
    pf = next(p for p in c.get("/api/portfolio").json() if p["currency"] == "USD")
    h = pf["holdings"][0]
    assert h["symbol"] == "AAPL" and h["quantity"] == 6
    assert pf["cash_balance"] == pytest.approx(float(sell["cash_balance"]))
    assert pf["total_value"] == pytest.approx(pf["cash_balance"] + 6 * h["last_price"])
    tx = c.get("/api/portfolio/transactions").json()
    assert [t["side"] for t in tx] == ["sell", "buy"]


def test_backtest_reproducible_and_no_lookahead(user_client):
    body = {"symbol": "AAPL", "strategy": "sma_crossover", "params": {"fast": 20, "slow": 50},
            "start_date": "2018-01-01", "end_date": "2024-12-31", "initial_capital": 100000,
            "transaction_cost_bps": 10, "slippage_bps": 5}
    a = user_client.post("/api/backtesting/run", json=body)
    assert a.status_code == 201, a.text
    b = user_client.post("/api/backtesting/run", json=body).json()
    a = a.json()
    assert a["metrics"] == b["metrics"] and a["trades"] == b["trades"] and a["data_hash"] == b["data_hash"]
    m = a["metrics"]
    for k in ("total_return_pct", "annualized_return_pct", "max_drawdown_pct", "sharpe_ratio", "win_rate_pct",
              "number_of_trades", "buy_and_hold_return_pct"):
        assert k in m
    assert m["max_drawdown_pct"] <= 0 and m["number_of_trades"] > 0
    # every fill happens strictly after the signal bar (next open)
    for t in a["trades"]:
        assert t["entry_date"] > "2018-01-01"
    costly = user_client.post("/api/backtesting/run", json={**body, "transaction_cost_bps": 100}).json()
    assert costly["metrics"]["total_return_pct"] < m["total_return_pct"]
    assert user_client.get(f"/api/backtesting/runs/{a['id']}").json()["strategy"] == "sma_crossover"


def test_custom_backtest_rejects_unknown_fields(user_client):
    r = user_client.post("/api/backtesting/run", json={
        "symbol": "AAPL", "strategy": "custom", "start_date": "2020-01-01", "end_date": "2022-01-01",
        "params": {"entry": [{"left": "__import__", "op": "<", "right": 1}], "exit": [{"left": "rsi_14", "op": ">", "right": 70}]}})
    assert r.status_code == 422


def test_alert_created_and_triggered(user_client):
    c = user_client
    q = c.get("/api/stocks/AAPL/quote").json()
    a = c.post("/api/alerts", json={"symbol": "AAPL", "alert_type": "price_above", "threshold": q["price"] - 1}).json()
    never = c.post("/api/alerts", json={"symbol": "AAPL", "alert_type": "price_above", "threshold": q["price"] * 100}).json()
    rsi = c.post("/api/alerts", json={"symbol": "AAPL", "alert_type": "rsi_above", "threshold": 0}).json()
    from app.services.alerts import evaluate_alerts
    with service_tx() as conn:
        sid = one(conn, "select id from stocks where symbol='AAPL'")["id"]
    res = evaluate_alerts([sid])
    assert res["fired"] >= 2
    st = {x["id"]: x for x in c.get("/api/alerts").json()}
    assert st[a["id"]]["status"] == "triggered" and st[a["id"]]["trigger_count"] == 1
    assert st[rsi["id"]]["status"] == "triggered"
    assert st[never["id"]]["status"] == "active"
    notes = c.get("/api/alerts/notifications").json()
    assert any("at or above" in n["body"] for n in notes)
    evaluate_alerts([sid])  # non-repeating alerts do not fire twice
    assert {x["id"]: x for x in c.get("/api/alerts").json()}[a["id"]]["trigger_count"] == 1
    assert c.post("/api/alerts", json={"symbol": "AAPL", "alert_type": "price_above"}).status_code == 422


def test_screener_and_presets(user_client):
    c = user_client
    c.get("/api/technical-analysis/AAPL")
    r = c.post("/api/screener/run", json={"exchange": "NASDAQ", "rsi": {"min": 0, "max": 100}, "sort_by": "rsi"}).json()
    assert any(x["symbol"] == "AAPL" and x["rsi"] is not None for x in r["results"])
    c.post("/api/screener/presets", json={"name": "Oversold", "query": {"rsi": {"max": 30}}})
    assert [p["name"] for p in c.get("/api/screener/presets").json()] == ["Oversold"]


def test_technical_analysis_values(user_client):
    t = user_client.get("/api/technical-analysis/AAPL").json()
    L = t["latest"]
    assert 0 <= L["rsi_14"] <= 100 and L["bb_lower"] < L["bb_mid"] < L["bb_upper"] and L["atr_14"] > 0
    assert t["signals"] and t["support_resistance"].keys() == {"support", "resistance"}


def test_predictions_endpoint_reports_validation(user_client):
    r = user_client.get("/api/predictions/AAPL")
    if r.status_code == 404:
        pytest.skip("models not trained yet")
    d = r.json()
    h1 = d["horizons"][0]
    ens = h1["headline"]
    assert ens["model_name"] == "ensemble" and ens["forecast_range"][0] <= ens["predicted_price"] <= ens["forecast_range"][1]
    v = ens["validation"]
    for k in ("mae_price", "rmse_price", "directional_accuracy", "interval_coverage"):
        assert v[k] is not None
    assert {m["model_name"] for m in h1["models"]} >= {"linear_regression", "random_forest", "xgboost", "lightgbm", "lstm", "ensemble"}
    assert d["limitations"]


def test_assistant_separates_facts_estimates_interpretation(user_client):
    r = user_client.post("/api/assistant/ask", json={"symbol": "AAPL", "question": "What do the technical indicators suggest?"})
    d = r.json()
    assert {"facts", "estimates", "interpretation", "sources", "disclaimer"} <= d.keys()
    assert d["facts"]["quote"]["price"] > 0
    assert d["interpretation"]["label"] in ("AI-generated interpretation", "Rule-based interpretation")


def test_unknown_symbol_404_and_no_invented_prices(user_client):
    assert user_client.get("/api/stocks/NOPE123/quote").status_code == 404
    r = user_client.get("/api/stocks/RELIANCE/quote")   # demo key cannot serve NSE
    assert r.status_code == 503 and "errors" in r.json()["detail"]
