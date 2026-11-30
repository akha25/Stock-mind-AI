"""Background jobs + scheduler.  Run: python -m app.workers.jobs"""
from __future__ import annotations

import json
import logging
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import text

from ..core.db import one, rows, service_tx

log = logging.getLogger("worker")


@contextmanager
def record_job(name: str):
    with service_tx() as conn:
        jid = conn.execute(text("insert into job_runs(job_name, status) values (:n,'running') returning id"), {"n": name}).scalar()
    detail: dict = {}
    try:
        yield detail
    except Exception as e:  # noqa: BLE001
        with service_tx() as conn:
            conn.execute(text("update job_runs set status='failed', error=:e, detail=cast(:d as jsonb), finished_at=now() where id=:id"),
                         {"e": f"{e}\n{traceback.format_exc()[-1500:]}", "d": json.dumps(detail, default=str), "id": jid})
        log.exception("job failed", extra={"job": name})
        return
    with service_tx() as conn:
        conn.execute(text("update job_runs set status='succeeded', detail=cast(:d as jsonb), finished_at=now() where id=:id"),
                     {"d": json.dumps(detail, default=str), "id": jid})


def _active_stocks(conn) -> list[dict]:
    return rows(conn, """select distinct s.id, s.symbol, e.code exchange, e.timezone, e.open_time, e.close_time
                         from stocks s join exchanges e on e.id=s.exchange_id
                         where s.id in (select stock_id from watchlist_items union select stock_id from price_alerts
                                        where status='active' union select stock_id from portfolio_positions where quantity>0
                                        union select stock_id from model_versions where status='active')
                            or s.instrument_type='index'""")


def refresh_quotes(only_open: bool = True):
    from ..services.market_data import get_quote, market_status
    with record_job("refresh_quotes") as d:
        with service_tx() as conn:
            stocks = _active_stocks(conn)
        ok, fail = 0, []
        for s in stocks:
            if only_open and not market_status(s["timezone"], s["open_time"], s["close_time"])["is_open"]:
                continue
            try:
                get_quote(s["symbol"], s["exchange"])
                ok += 1
            except Exception as e:  # noqa: BLE001
                fail.append(f"{s['symbol']}: {getattr(e, 'detail', e)}"[:200])
        d.update({"refreshed": ok, "failed": fail[:20]})


def refresh_daily_bars():
    from ..services.market_data import fetch_and_store_bars, load_instrument
    with record_job("refresh_daily_bars") as d:
        with service_tx() as conn:
            stocks = _active_stocks(conn)
        ok, fail = 0, []
        for s in stocks:
            try:
                inst, _ = load_instrument(s["symbol"], s["exchange"])
                fetch_and_store_bars(inst, "1day", 30)
                ok += 1
            except Exception as e:  # noqa: BLE001
                fail.append(f"{s['symbol']}: {e}"[:200])
        d.update({"updated": ok, "failed": fail[:20]})


def evaluate_alerts():
    from ..services.alerts import evaluate_alerts as ev
    with record_job("evaluate_alerts") as d:
        d.update(ev())


def refresh_news():
    from ..services.news import refresh_news as rn
    with record_job("refresh_news") as d:
        with service_tx() as conn:
            stocks = rows(conn, "select distinct s.symbol from stocks s join watchlist_items w on w.stock_id=s.id")
        d["results"] = []
        for s in stocks:
            try:
                d["results"].append(rn(s["symbol"]))
            except Exception as e:  # noqa: BLE001
                d["results"].append({"symbol": s["symbol"], "error": str(e)[:200]})


def evaluate_predictions():
    """Score matured predictions against the actual close h sessions after as_of_date."""
    with record_job("evaluate_predictions") as d:
        with service_tx() as conn:
            pending = rows(conn, """select p.id, p.stock_id, p.horizon_sessions h, p.as_of_date, p.base_close, p.predicted_price,
                                           p.lower_price, p.upper_price
                                    from predictions p left join prediction_evaluations e on e.prediction_id=p.id
                                    where e.id is null and p.as_of_date < current_date""")
            done = 0
            for p in pending:
                actual = one(conn, """select close from (select close, row_number() over (order by ts) rn from historical_prices
                                      where stock_id=:s and interval='1day' and ts::date > :d) x where rn=:h""",
                             s=p["stock_id"], d=p["as_of_date"], h=p["h"])
                if not actual:
                    continue
                a, b, pp = float(actual["close"]), float(p["base_close"]), float(p["predicted_price"])
                conn.execute(text("""insert into prediction_evaluations(prediction_id, actual_close, actual_return, abs_error,
                                       direction_correct, within_interval) values (:id,:a,:r,:e,:dc,:wi)
                                     on conflict (prediction_id) do nothing"""),
                             {"id": p["id"], "a": a, "r": a / b - 1, "e": abs(a - pp),
                              "dc": (a - b) * (pp - b) > 0, "wi": float(p["lower_price"]) <= a <= float(p["upper_price"])})
                done += 1
        d["evaluated"] = done


def main():
    from apscheduler.schedulers.blocking import BlockingScheduler

    from ..core.config import get_settings
    from ..core.infra import setup_logging
    setup_logging(get_settings().log_level)
    sched = BlockingScheduler(timezone=timezone.utc)
    sched.add_job(refresh_quotes, "interval", minutes=1, id="refresh_quotes", max_instances=1, coalesce=True)
    sched.add_job(evaluate_alerts, "interval", minutes=1, id="evaluate_alerts", max_instances=1, coalesce=True)
    sched.add_job(refresh_news, "interval", hours=1, id="refresh_news", max_instances=1, coalesce=True)
    # after NSE close (10:30 UTC) and after US close (21:30 UTC)
    sched.add_job(refresh_daily_bars, "cron", hour="10,21", minute=45, id="refresh_daily_bars")
    sched.add_job(evaluate_predictions, "cron", hour="11,22", minute=0, id="evaluate_predictions")
    log.info("worker started at %s", datetime.now(timezone.utc).isoformat())
    sched.start()


if __name__ == "__main__":
    main()
