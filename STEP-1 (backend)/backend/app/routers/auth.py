"""/api/auth — thin, validated proxy to Supabase Auth with httpOnly cookie sessions."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text

from ..core.config import get_settings
from ..core.db import one, user_tx
from ..core.security import ACCESS_COOKIE, REFRESH_COOKIE, CurrentUser, get_current_user, user_from_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class Register(Credentials):
    display_name: str | None = Field(None, max_length=80)


class EmailOnly(BaseModel):
    email: EmailStr


class SessionTokens(BaseModel):
    access_token: str
    refresh_token: str


class PasswordUpdate(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(None, max_length=80)
    country: str | None = Field(None, max_length=2)
    timezone: str | None = Field(None, max_length=64)
    bio: str | None = Field(None, max_length=500)


class PrefsUpdate(BaseModel):
    theme: str | None = Field(None, pattern="^(dark|light|system)$")
    default_exchange: str | None = Field(None, pattern="^(NSE|BSE|NASDAQ|NYSE)$")
    dashboard_layout: list[str] | None = None
    email_notifications: bool | None = None
    reduced_motion: bool | None = None


def _gotrue(method: str, path: str, token: str | None = None, **kw) -> httpx.Response:
    s = get_settings()
    headers = {"apikey": s.supabase_anon_key, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif s.supabase_anon_key:
        headers["Authorization"] = f"Bearer {s.supabase_anon_key}"
    try:
        return httpx.request(method, f"{s.auth_base}{path}", headers=headers, timeout=15, **kw)
    except httpx.HTTPError:
        raise HTTPException(503, "Authentication service unavailable")


def _err(r: httpx.Response) -> HTTPException:
    try:
        d = r.json()
        msg = d.get("msg") or d.get("error_description") or d.get("message") or d.get("error") or "Authentication error"
    except ValueError:
        msg = "Authentication error"
    return HTTPException(400 if r.status_code < 500 else 503, msg)


def _set_session(resp: Response, data: dict) -> dict:
    s = get_settings()
    common = {"httponly": True, "secure": s.auth_cookie_secure, "samesite": "lax", "path": "/", "domain": s.auth_cookie_domain}
    resp.set_cookie(ACCESS_COOKIE, data["access_token"], max_age=int(data.get("expires_in", 3600)), **common)
    resp.set_cookie(REFRESH_COOKIE, data["refresh_token"], max_age=60 * 60 * 24 * 30, **common)
    u = user_from_token(data["access_token"])
    return {"user": {"id": u.id, "email": u.email, "role": u.role}, "access_token": data["access_token"],
            "expires_in": data.get("expires_in", 3600)}


@router.post("/register", status_code=201)
def register(body: Register):
    s = get_settings()
    r = _gotrue("POST", f"/signup?redirect_to={s.site_url}/auth/callback",
                json={"email": body.email, "password": body.password, "data": {"display_name": body.display_name}})
    if r.status_code >= 400:
        raise _err(r)
    d = r.json()
    confirmed = bool(d.get("email_confirmed_at") or (d.get("user") or {}).get("email_confirmed_at"))
    return {"status": "verification_required" if not confirmed else "registered",
            "message": "Check your inbox to verify your email address." if not confirmed else "Account created."}


@router.post("/login")
def login(body: Credentials, response: Response):
    r = _gotrue("POST", "/token?grant_type=password", json={"email": body.email, "password": body.password})
    if r.status_code >= 400:
        raise _err(r)
    return _set_session(response, r.json())


@router.post("/session")
def adopt_session(body: SessionTokens, response: Response):
    """Used by /auth/callback after email verification or recovery links."""
    user_from_token(body.access_token)
    return _set_session(response, {"access_token": body.access_token, "refresh_token": body.refresh_token})


@router.post("/refresh")
def refresh(request: Request, response: Response):
    rt = request.cookies.get(REFRESH_COOKIE)
    if not rt:
        raise HTTPException(401, "No refresh token")
    r = _gotrue("POST", "/token?grant_type=refresh_token", json={"refresh_token": rt})
    if r.status_code >= 400:
        raise HTTPException(401, "Session expired, please sign in again")
    return _set_session(response, r.json())


@router.post("/logout")
def logout(request: Request, response: Response):
    tok = request.cookies.get(ACCESS_COOKIE) or (request.headers.get("authorization") or "")[7:]
    if tok:
        _gotrue("POST", "/logout", token=tok)
    s = get_settings()
    for c in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(c, path="/", domain=s.auth_cookie_domain)
    return {"status": "signed_out"}


@router.post("/password-reset")
def password_reset(body: EmailOnly):
    s = get_settings()
    _gotrue("POST", f"/recover?redirect_to={s.site_url}/auth/callback", json={"email": body.email})
    # Same response whether or not the account exists (no user enumeration).
    return {"status": "ok", "message": "If an account exists for that email, a reset link has been sent."}


@router.post("/password-update")
def password_update(body: PasswordUpdate, request: Request, user: CurrentUser = Depends(get_current_user)):
    tok = request.cookies.get(ACCESS_COOKIE) or request.headers["authorization"][7:]
    r = _gotrue("PUT", "/user", token=tok, json={"password": body.password})
    if r.status_code >= 400:
        raise _err(r)
    return {"status": "password_updated"}


@router.post("/resend-verification")
def resend(body: EmailOnly):
    _gotrue("POST", "/resend", json={"type": "signup", "email": body.email})
    return {"status": "ok"}


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user)):
    with user_tx(user.id) as conn:
        prof = one(conn, "select display_name, avatar_url, country, timezone, bio from profiles where user_id=:u", u=user.id)
        prefs = one(conn, "select theme, default_exchange, dashboard_layout, email_notifications, reduced_motion "
                          "from user_preferences where user_id=:u", u=user.id)
    return {"id": user.id, "email": user.email, "role": user.role, "profile": prof, "preferences": prefs}


@router.patch("/me/profile")
def update_profile(body: ProfileUpdate, user: CurrentUser = Depends(get_current_user)):
    data = body.model_dump(exclude_none=True)
    if data:
        sets = ", ".join(f"{k}=:{k}" for k in data)
        with user_tx(user.id) as conn:
            conn.execute(text(f"update profiles set {sets} where user_id=:u"), {**data, "u": user.id})
    return me(user)


@router.patch("/me/preferences")
def update_prefs(body: PrefsUpdate, user: CurrentUser = Depends(get_current_user)):
    import json
    data = body.model_dump(exclude_none=True)
    if "dashboard_layout" in data:
        data["dashboard_layout"] = json.dumps(data["dashboard_layout"])
    if data:
        sets = ", ".join(f"{k}=cast(:{k} as jsonb)" if k == "dashboard_layout" else f"{k}=:{k}" for k in data)
        with user_tx(user.id) as conn:
            conn.execute(text(f"update user_preferences set {sets} where user_id=:u"), {**data, "u": user.id})
    return me(user)
