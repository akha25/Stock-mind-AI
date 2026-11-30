"""Alert evaluation + notification delivery (in-app always; email optional via SMTP)."""
from __future__ import annotations

import json
import logging
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy import text

from ..core.config import get_settings
from ..core.db import one, rows, service_tx
from .market_data import get_quote
from .technical import analyze

log = logging.getLogger("alerts")
OPS = {">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}


def _check(alert: dict, ctx: dict) -> str | None:
    t, th = alert["alert_type"], float(alert["threshold"]) if alert["threshold"] is not None else None
    q, ta, sym = ctx.get("quote"), ctx.get("ta"), ctx["symbol"]
    price = q["price"] if q else None
    if t == "price_above" and price is not None and price >= th:
        return f"{sym} is at {price:,.2f}, at or above your target {th:,.2f}."
    if t == "price_below" and price is not None and price <= th:
        return f"{sym} is at {price:,.2f}, at or below your target {th:,.2f}."
    if t in ("pct_change_above", "pct_change_below") and q and q.get("change_pct") is not None:
        cp = q["change_pct"]
        if (t == "pct_change_above" and cp >= th) or (t == "pct_change_below" and cp <= -abs(th)):
            return f"{sym} has moved {cp:+.2f}% today (threshold {th}%)."
    if t in ("rsi_above", "rsi_below") and ta:
        r = ta["latest"].get("rsi_14")
        if r is not None and ((t == "rsi_above" and r >= th) or (t == "rsi_below" and r <= th)):
            return f"{sym} RSI(14) is {r:.1f} ({'≥' if t == 'rsi_above' else '≤'} {th})."
    if t == "volume_spike" and ta:
        rv = ta["volume_analysis"].get("relative_volume")
        if rv is not None and rv >= (th or 2.0):
            return f"{sym} volume is {rv:.1f}× its 20-day average."
    if t == "technical_condition" and ta:
        p = alert["params"]
        left = ta["latest"].get(p.get("indicator"))
        right = ta["latest"].get(p["compare_to"]) if p.get("compare_to") else th
        if left is not None and right is not None and p.get("op") in OPS and OPS[p["op"]](left, right):
            return f"{sym}: {p['indicator']} ({left:.2f}) {p['op']} {p.get('compare_to') or th} ({right:.2f})."
    since = alert["last_triggered_at"] or alert["created_at"]
    if t == "prediction_update":
        r = ctx["conn_one"]("""select p.expected_return, p.horizon_sessions, p.created_at from predictions p
                               join model_versions m on m.id=p.model_version_id
                               where p.stock_id=:s and m.model_name='ensemble' and p.created_at > :since
                               order by p.created_at desc limit 1""", s=alert["stock_id"], since=since)
        if r:
            return (f"New {sym} ensemble forecast ({r['horizon_sessions']}-session): expected return "
                    f"{float(r['expected_return']) * 100:+.2f}%. Forecasts are uncertain.")
    if t == "news":
        r = ctx["conn_one"]("""select a.headline from news_articles a join news_sentiment s on s.article_id=a.id
                               where s.stock_id=:s and a.created_at > :since order by a.published_at desc limit 1""",
                            s=alert["stock_id"], since=since)
        if r:
            return f"New {sym} headline: {r['headline']}"
    return None


def evaluate_alerts(stock_ids: list[int] | None = None) -> dict:
    with service_tx() as conn:
        alerts = rows(conn, """select a.*, s.symbol, e.code exchange, u.email from price_alerts a
                               join stocks s on s.id=a.stock_id join exchanges e on e.id=s.exchange_id
                               join users u on u.id=a.user_id
                               where a.status='active'""" + (" and a.stock_id = any(:ids)" if stock_ids else ""),
                      **({"ids": stock_ids} if stock_ids else {}))
    now = datetime.now(timezone.utc)
    by_stock: dict[int, list[dict]] = {}
    for a in alerts:
        if a["last_triggered_at"] and a["last_triggered_at"] > now - timedelta(minutes=a["cooldown_minutes"]):
            continue
        by_stock.setdefault(a["stock_id"], []).append(a)
    fired, errors = 0, []
    for sid, group in by_stock.items():
        sym, ex = group[0]["symbol"], group[0]["exchange"]
        ctx: dict = {"symbol": sym}
        need_ta = any(a["alert_type"] in ("rsi_above", "rsi_below", "volume_spike", "technical_condition") for a in group)
        need_q = any(a["alert_type"].startswith(("price", "pct")) for a in group)
        try:
            if need_q:
                ctx["quote"] = get_quote(sym, ex)
            if need_ta:
                ctx["ta"] = analyze(sym, "1day", 300)
        except HTTPException as e:
            errors.append(f"{sym}: {e.detail}")
            continue
        with service_tx() as conn:
            ctx["conn_one"] = lambda sql, **kw: one(conn, sql, **kw)
            for a in group:
                msg = _check(a, ctx)
                if msg:
                    notify(conn, a, msg, ctx.get("quote"))
                    fired += 1
    return {"checked": len(alerts), "fired": fired, "errors": errors}


def notify(conn, alert: dict, body: str, quote: dict | None) -> None:
    title = f"Alert: {alert['symbol']} {alert['alert_type'].replace('_', ' ')}"
    payload = {"symbol": alert["symbol"], "price": quote.get("price") if quote else None,
               "data_type": quote.get("data_type") if quote else None}
    conn.execute(text("""insert into notification_logs(user_id, alert_id, channel, title, body, payload, status, sent_at)
                         values (:u,:a,'in_app',:t,:b,cast(:p as jsonb),'sent',now())"""),
                 {"u": alert["user_id"], "a": alert["id"], "t": title, "b": body, "p": json.dumps(payload)})
    if "email" in alert["channels"]:
        status, err = "sent", None
        try:
            send_email(alert["email"], title, body + "\n\nThis is an automated StockMind AI alert. Not investment advice.")
        except Exception as e:  # noqa: BLE001
            status, err = "failed", str(e)[:300]
            log.warning("email alert failed: %s", err)
        conn.execute(text("""insert into notification_logs(user_id, alert_id, channel, title, body, status, error, sent_at)
                             values (:u,:a,'email',:t,:b,:s,:e, case when :s='sent' then now() end)"""),
                     {"u": alert["user_id"], "a": alert["id"], "t": title, "b": body, "s": status, "e": err})
    conn.execute(text("""update price_alerts set last_triggered_at=now(), trigger_count=trigger_count+1,
                         status = case when repeat then 'active' else 'triggered' end where id=:id"""), {"id": alert["id"]})


def send_email(to: str, subject: str, body: str) -> None:
    s = get_settings()
    if not s.smtp_host:
        raise RuntimeError("SMTP not configured")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)
