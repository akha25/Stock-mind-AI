"""Database access.

Every request that touches user data runs inside `user_tx(user_id)`, which switches
the connection to the Supabase `authenticated` role and sets `request.jwt.claims`,
so PostgreSQL Row Level Security enforces data isolation — the same mechanism
Supabase's own REST API uses. Trusted server operations (ingestion, trade engine,
alert worker) use `service_tx()`.
"""
import json
from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from .config import get_settings

_engine: Engine | None = None


def engine() -> Engine:
    global _engine
    if _engine is None:
        s = get_settings()
        _engine = create_engine(s.database_url, pool_size=s.db_pool_size, pool_pre_ping=True, future=True)
    return _engine


def _set_claims(conn: Connection, role: str, claims: dict[str, Any]) -> None:
    conn.execute(text("select set_config('request.jwt.claims', :c, true)"), {"c": json.dumps(claims)})
    conn.execute(text(f"set local role {role}"))


@contextmanager
def user_tx(user_id: str) -> Iterator[Connection]:
    with engine().begin() as conn:
        _set_claims(conn, "authenticated", {"sub": str(user_id), "role": "authenticated"})
        yield conn


@contextmanager
def anon_tx() -> Iterator[Connection]:
    with engine().begin() as conn:
        _set_claims(conn, "anon", {"role": "anon"})
        yield conn


@contextmanager
def service_tx(actor_id: str | None = None) -> Iterator[Connection]:
    with engine().begin() as conn:
        claims: dict[str, Any] = {"role": "service_role"}
        if actor_id:
            claims["sub"] = str(actor_id)   # recorded by audit triggers
        _set_claims(conn, "service_role", claims)
        yield conn


def rows(conn: Connection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def one(conn: Connection, sql: str, **params: Any) -> dict[str, Any] | None:
    r = conn.execute(text(sql), params).first()
    return dict(r._mapping) if r else None
