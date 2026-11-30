import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import anon_tx, one, rows, user_tx

from .conftest import PASSWORD, follow_auth_link, latest_link, new_client, register_verified


def test_register_requires_email_verification_then_login():
    c = new_client()
    addr = f"verify-{uuid.uuid4().hex[:8]}@example.com"
    assert c.post("/api/auth/register", json={"email": addr, "password": PASSWORD}).status_code == 201
    r = c.post("/api/auth/login", json={"email": addr, "password": PASSWORD})
    assert r.status_code == 400 and "not confirmed" in r.json()["detail"].lower()
    tokens = follow_auth_link(latest_link(addr, "confirm"))
    assert tokens.get("type") == "signup" and tokens.get("access_token")
    # callback page hands tokens to the API, which sets httpOnly cookies
    r = c.post("/api/auth/session", json={"access_token": tokens["access_token"], "refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert "sm_access" in r.headers.get("set-cookie", "") and "httponly" in r.headers["set-cookie"].lower()
    me = c.get("/api/auth/me").json()
    assert me["email"] == addr and me["role"] == "user" and me["profile"]["display_name"]


def test_new_user_is_provisioned_with_portfolio_and_watchlist(user_client):
    p = user_client.get("/api/portfolio").json()
    assert p[0]["currency"] == "INR" and p[0]["cash_balance"] == 1_000_000.0
    w = user_client.get("/api/watchlists").json()
    assert w[0]["name"] == "My Watchlist"


def test_wrong_password_and_bad_tokens_rejected():
    c = new_client()
    u = register_verified(c)
    assert new_client().post("/api/auth/login", json={"email": u["email"], "password": "wrong-password"}).status_code == 400
    assert new_client().get("/api/auth/me").status_code == 401
    assert new_client().get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
    forged = u["token"][:-4] + ("AAAA" if not u["token"].endswith("AAAA") else "BBBB")
    assert new_client().get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_logout_clears_session(user_client):
    assert user_client.get("/api/auth/me").status_code == 200
    user_client.post("/api/auth/logout")
    assert user_client.get("/api/auth/me").status_code == 401


def test_password_reset_flow():
    c = new_client()
    u = register_verified(c)
    r = new_client().post("/api/auth/password-reset", json={"email": u["email"]})
    assert r.status_code == 200
    # unknown emails get the identical response (no enumeration)
    assert new_client().post("/api/auth/password-reset", json={"email": "nobody-xyz@example.com"}).json() == r.json()
    tokens = follow_auth_link(latest_link(u["email"], "reset"))
    assert tokens["type"] == "recovery"
    c2 = new_client()
    c2.post("/api/auth/session", json={"access_token": tokens["access_token"], "refresh_token": tokens["refresh_token"]})
    assert c2.post("/api/auth/password-update", json={"password": "Brand-new-pass-99"}).status_code == 200
    assert new_client().post("/api/auth/login", json={"email": u["email"], "password": PASSWORD}).status_code == 400
    assert new_client().post("/api/auth/login", json={"email": u["email"], "password": "Brand-new-pass-99"}).status_code == 200


def test_rls_isolates_users_at_database_level():
    a, b = new_client(), new_client()
    ua, ub = register_verified(a), register_verified(b)
    wid = a.get("/api/watchlists").json()[0]["id"]
    a.post(f"/api/watchlists/{wid}/items", json={"symbol": "AAPL"})
    # API level: B cannot see or modify A's watchlist
    assert all(w["id"] != wid for w in b.get("/api/watchlists").json())
    assert b.patch(f"/api/watchlists/{wid}", json={"name": "hijacked"}).status_code == 404
    assert b.delete(f"/api/watchlists/{wid}").status_code == 404
    assert b.post(f"/api/watchlists/{wid}/items", json={"symbol": "MSFT"}).status_code == 404
    # DB level, as B's role: rows invisible, writes affect nothing
    with user_tx(ub["id"]) as conn:
        assert one(conn, "select * from watchlists where id=cast(:id as uuid)", id=wid) is None
        assert rows(conn, "select * from watchlist_items where user_id=:u", u=ua["id"]) == []
        assert conn.execute(text("update watchlists set name='x' where id=cast(:id as uuid)"), {"id": wid}).rowcount == 0
        assert {r["id"] for r in rows(conn, "select id::text from users")} == {ub["id"]}


def test_users_cannot_edit_money_or_role_directly():
    c = new_client()
    u = register_verified(c)
    with pytest.raises(ProgrammingError):
        with user_tx(u["id"]) as conn:
            conn.execute(text("update portfolios set cash_balance = 99999999 where user_id=:u"), {"u": u["id"]})
    with pytest.raises(ProgrammingError):
        with user_tx(u["id"]) as conn:
            conn.execute(text("update users set role='admin' where id=:u"), {"u": u["id"]})
    with pytest.raises(ProgrammingError):
        with user_tx(u["id"]) as conn:
            conn.execute(text("insert into portfolio_transactions(portfolio_id,user_id,stock_id,side,quantity,price,"
                              "gross_amount,net_amount,price_source,price_data_type,price_as_of) select id,:u,1,'sell',1,1,1,1,'x','x',now() "
                              "from portfolios where user_id=:u"), {"u": u["id"]})


def test_anon_can_read_market_data_but_not_user_data():
    with anon_tx() as conn:
        assert one(conn, "select count(*) n from stocks")["n"] > 0
    with pytest.raises(ProgrammingError):
        with anon_tx() as conn:
            conn.execute(text("select * from watchlists"))


def test_admin_endpoints_require_admin_role(user_client, admin_client):
    assert user_client.get("/api/admin/health").status_code == 403
    assert new_client().get("/api/admin/health").status_code == 401
    r = admin_client.get("/api/admin/health")
    assert r.status_code == 200 and r.json()["database"] is True
    assert admin_client.get("/api/admin/users").status_code == 200
    # admin cannot demote themselves
    assert admin_client.patch(f"/api/admin/users/{admin_client.user['id']}", json={"role": "user"}).status_code == 422


def test_audit_log_records_role_change(admin_client, user_client):
    admin_client.patch(f"/api/admin/users/{user_client.user['id']}", json={"status": "suspended"})
    assert user_client.get("/api/auth/me").status_code == 403   # suspended accounts are blocked
    from app.core.db import service_tx
    with service_tx() as conn:
        log = one(conn, "select actor_id::text, new_data->>'status' s from audit_logs where table_name='users' "
                        "and record_id=:id order by id desc limit 1", id=user_client.user["id"])
    assert log == {"actor_id": admin_client.user["id"], "s": "suspended"}


def test_input_validation():
    c = new_client()
    assert c.post("/api/auth/register", json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert c.post("/api/auth/register", json={"email": "a@b.co", "password": "short"}).status_code == 422
    assert c.get("/api/stocks/search", params={"q": ""}).status_code == 422
