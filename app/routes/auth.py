"""Kayıt, giriş, çıkış."""
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .. import config, demo, security
from ..db import get_db
from ..deps import client_ip, current_user, require_fetch

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str
    password: str


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        config.SESSION_COOKIE, token,
        max_age=config.SESSION_DAYS * 86_400,
        httponly=True,             # JavaScript okuyamaz -> XSS olsa bile çalınamaz
        secure=config.COOKIE_SECURE,
        samesite="lax",            # başka sitelerden gelen POST'larda gönderilmez
        path="/",
    )


@router.post("/register", dependencies=[Depends(require_fetch)])
def register(body: Credentials, request: Request, response: Response, conn=Depends(get_db)):
    username = body.username.strip()
    error = security.validate_credentials(username, body.password)
    if error:
        raise HTTPException(status_code=400, detail=error)

    key = f"register:{client_ip(request)}"
    if security.too_many(conn, key, config.REGISTER_MAX_PER_HOUR, 3600):
        raise HTTPException(status_code=429, detail="Çok fazla hesap açıldı. Biraz sonra tekrar dene.")

    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise HTTPException(status_code=409, detail="Bu kullanıcı adı alınmış.")

    cur = conn.execute("INSERT INTO users(username, password_hash, created_at) VALUES (?, ?, ?)",
                       (username, security.hash_password(body.password), int(time.time())))
    security.record_attempt(conn, key)
    _set_cookie(response, security.create_session(conn, cur.lastrowid))
    return {"username": username}


@router.post("/login", dependencies=[Depends(require_fetch)])
def login(body: Credentials, request: Request, response: Response, conn=Depends(get_db)):
    username = body.username.strip()
    ip_key = f"login:{client_ip(request)}:{username.lower()}"
    user_key = f"login-user:{username.lower()}"
    if (security.too_many(conn, ip_key, config.LOGIN_MAX_FAILS, config.LOGIN_WINDOW_SECONDS)
            or security.too_many(conn, user_key, config.LOGIN_MAX_FAILS_PER_USER,
                                 config.LOGIN_WINDOW_SECONDS)):
        raise HTTPException(status_code=429,
                            detail="Çok fazla hatalı deneme. 15 dakika sonra tekrar dene.")

    user = conn.execute("SELECT id, password_hash FROM users WHERE username = ?",
                        (username,)).fetchone()
    stored = user["password_hash"] if user else security.DUMMY_HASH
    if not security.verify_password(body.password, stored) or not user:
        security.record_attempt(conn, ip_key)
        security.record_attempt(conn, user_key)
        # Hangisinin yanlış olduğunu söylemiyoruz: kullanıcı adı tahmini zorlaşsın
        raise HTTPException(status_code=401, detail="Kullanıcı adı ya da parola yanlış.")

    security.clear_attempts(conn, ip_key)
    _set_cookie(response, security.create_session(conn, user["id"]))
    return {"username": username}


@router.post("/demo", dependencies=[Depends(require_fetch)])
def demo_login(request: Request, response: Response, conn=Depends(get_db)):
    """Kayıt olmadan denemek için geçici misafir hesabı (sadece demo modunda)."""
    if not config.DEMO_MODE:
        raise HTTPException(status_code=404, detail="Demo kapalı.")
    key = f"demo:{client_ip(request)}"
    if security.too_many(conn, key, 20, 3600):
        raise HTTPException(status_code=429, detail="Çok fazla demo hesabı açıldı. Biraz sonra tekrar dene.")
    security.record_attempt(conn, key)
    user_id, club_id = demo.create_guest(conn)
    _set_cookie(response, security.create_session(conn, user_id))
    return {"club_id": club_id}


@router.post("/logout", dependencies=[Depends(require_fetch)])
def logout(request: Request, response: Response, conn=Depends(get_db)):
    token = request.cookies.get(config.SESSION_COOKIE)
    if token:
        security.delete_session(conn, token)
    response.delete_cookie(config.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user), conn=Depends(get_db)):
    clubs = conn.execute(
        """SELECT c.id, c.name, c.invite_code, c.ends_at FROM clubs c
           JOIN memberships m ON m.club_id = c.id WHERE m.user_id = ? ORDER BY m.joined_at""",
        (user["id"],)).fetchall()
    return {"username": user["username"], "clubs": [dict(c) for c in clubs]}
