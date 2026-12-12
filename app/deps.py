"""Uç noktaların (endpoint) ortak kullandığı kontroller.

FastAPI'de bir fonksiyonu Depends(...) ile parametre olarak istediğimizde,
FastAPI onu istekten önce çalıştırır. Hata fırlatırsa uç noktaya hiç girilmez.
"""
from fastapi import Depends, Header, HTTPException, Request

from . import config, security
from .db import get_db


def client_ip(request: Request) -> str:
    if config.CLIENT_IP_HEADER:
        real = request.headers.get(config.CLIENT_IP_HEADER)
        if real:
            return real.split(",")[0].strip()
    return request.client.host if request.client else "bilinmiyor"


def require_fetch(x_requested_with: str | None = Header(default=None)):
    """CSRF koruması.

    Başka bir site, kullanıcının tarayıcısına bizim sitemize form gönderttirse
    çerez de giderdi. Ama başka siteler bu özel başlığı ekleyemez (tarayıcı
    izin vermez). Değişiklik yapan her istekte bu başlığı şart koşuyoruz.
    """
    if x_requested_with != "fetch":
        raise HTTPException(status_code=403, detail="Geçersiz istek.")


def current_user(request: Request, conn=Depends(get_db)):
    user = security.user_from_token(conn, request.cookies.get(config.SESSION_COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="Önce giriş yapmalısın.")
    return user


def get_membership(conn, club_id: int, user_id: int):
    """Kullanıcı bu kulübün üyesi değilse 404 döner.

    403 yerine 404: başkasının kulübünün var olup olmadığı bile anlaşılmasın.
    """
    row = conn.execute(
        """SELECT m.id AS membership_id, m.cash, m.joined_at, c.*
           FROM memberships m JOIN clubs c ON c.id = m.club_id
           WHERE m.club_id = ? AND m.user_id = ?""", (club_id, user_id)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Kulüp bulunamadı.")
    return row
