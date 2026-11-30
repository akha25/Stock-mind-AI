"""Supabase JWT verification and FastAPI auth dependencies."""
from dataclasses import dataclass

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import text

from .config import get_settings
from .db import one, service_tx

ACCESS_COOKIE = "sm_access"
REFRESH_COOKIE = "sm_refresh"

_jwks_client: jwt.PyJWKClient | None = None


@dataclass
class CurrentUser:
    id: str
    email: str
    role: str  # 'user' | 'admin'


def _decode(token: str) -> dict:
    s = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if s.supabase_jwt_secret and header.get("alg") == "HS256":
            return jwt.decode(token, s.supabase_jwt_secret, algorithms=["HS256"], audience=s.jwt_audience)
        global _jwks_client
        if _jwks_client is None:
            _jwks_client = jwt.PyJWKClient(f"{s.auth_base}/.well-known/jwks.json", cache_keys=True)
        key = _jwks_client.get_signing_key_from_jwt(token)
        return jwt.decode(token, key.key, algorithms=["RS256", "ES256"], audience=s.jwt_audience)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    except (jwt.InvalidTokenError, httpx.HTTPError, jwt.PyJWKClientError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")


def token_from_request(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(ACCESS_COOKIE)


def user_from_token(token: str) -> CurrentUser:
    claims = _decode(token)
    if claims.get("role") != "authenticated" or not claims.get("sub"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    with service_tx() as conn:
        u = one(conn, "select id::text, email, role, status from public.users where id = :id", id=claims["sub"])
        if u:
            conn.execute(text("update public.users set last_seen_at = now() where id = :id "
                              "and (last_seen_at is null or last_seen_at < now() - interval '5 minutes')"),
                         {"id": claims["sub"]})
    if not u:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not provisioned")
    if u["status"] != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended")
    return CurrentUser(id=u["id"], email=u["email"], role=u["role"])


def get_current_user(request: Request) -> CurrentUser:
    token = token_from_request(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user = user_from_token(token)
    request.state.user_id = user.id
    return user


def get_optional_user(request: Request) -> CurrentUser | None:
    token = token_from_request(request)
    if not token:
        return None
    try:
        return get_current_user(request)
    except HTTPException:
        return None


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")
    return user
