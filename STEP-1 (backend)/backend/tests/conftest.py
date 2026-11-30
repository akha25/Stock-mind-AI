"""Integration fixtures. Requires the local stack (Postgres + Supabase Auth + SMTP sink + Redis),
see scripts/dev_up.sh. Market-data tests that hit the network use Twelve Data's public `demo`
key (real AAPL data)."""
import email
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("TWELVEDATA_API_KEY", "demo")
# Isolated cache: tests must never write into the cache the running app reads from.
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import service_tx  # noqa: E402
from app.main import app  # noqa: E402

@pytest.fixture(scope="session", autouse=True)
def _clean_test_cache():
    from app.core.infra import r
    r().flushdb()
    yield
    r().flushdb()


MAIL_DIR = Path(os.environ.get("MAIL_DIR", "/tmp/mail"))
PASSWORD = "Corr3ct-horse-battery"


def latest_link(to: str, subject_contains: str, timeout: float = 10.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for f in sorted(MAIL_DIR.glob("*.eml"), reverse=True):
            m = email.message_from_bytes(f.read_bytes())
            if to in (m["To"] or "") and subject_contains.lower() in (m["Subject"] or "").lower():
                body = "".join(p.get_payload(decode=True).decode() for p in m.walk() if p.get_content_type() == "text/html")
                return re.findall(r'href="([^"]+)"', body)[0].replace("&amp;", "&")
        time.sleep(0.25)
    raise AssertionError(f"no '{subject_contains}' email for {to}")


def follow_auth_link(link: str) -> dict:
    """Open a Supabase Auth email link and return the tokens from the redirect fragment."""
    r = httpx.get(link, follow_redirects=False)
    assert r.status_code in (302, 303), r.text
    frag = urlparse(r.headers["location"]).fragment
    return {k: v[0] for k, v in parse_qs(frag).items()}


def new_client() -> TestClient:
    return TestClient(app)


def register_verified(client: TestClient, email_addr: str | None = None, password: str = PASSWORD) -> dict:
    email_addr = email_addr or f"user-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/register", json={"email": email_addr, "password": password, "display_name": "Test"})
    assert r.status_code == 201, r.text
    tokens = follow_auth_link(latest_link(email_addr, "confirm"))
    r = client.post("/api/auth/login", json={"email": email_addr, "password": password})
    assert r.status_code == 200, r.text
    return {"email": email_addr, "id": r.json()["user"]["id"], "token": r.json()["access_token"], "verify_tokens": tokens}


@pytest.fixture
def user_client():
    c = new_client()
    u = register_verified(c)
    c.user = u
    return c


@pytest.fixture
def admin_client():
    c = new_client()
    u = register_verified(c)
    with service_tx() as conn:
        from sqlalchemy import text
        conn.execute(text("update users set role='admin' where id=:id"), {"id": u["id"]})
    c.user = u
    return c
