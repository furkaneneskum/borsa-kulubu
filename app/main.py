"""Uygulamanın giriş noktası.

Çalıştırmak için:  uvicorn app.main:app --reload
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import config, db, demo
from .routes import auth, clubs, stocks

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Sunucu açılırken tabloları hazırla
    conn = db.connect()
    db.init_db(conn)
    if config.DEMO_MODE:
        demo.demo_club(conn)
    conn.close()
    yield


app = FastAPI(title="Borsa Kulübü", lifespan=lifespan, docs_url="/api/docs", redoc_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Her yanıta tarayıcıyı daha temkinli davranmaya zorlayan başlıklar ekler."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/docs"):
        # Sadece kendi sunucumuzdaki dosyalar çalışabilir (XSS'e karşı ek kat)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif not request.url.path.startswith("/fonts/"):
        # Sayfa, stil ve betik her açılışta "değişti mi?" diye sorulsun (değişmediyse
        # sunucu 304 döner). Böylece yeni sürüm yayınlanınca eski görünüm takılı kalmaz.
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def public_config():
    """Arayüzün bilmesi gereken, gizli olmayan ayarlar."""
    return {"demo": config.DEMO_MODE}


app.include_router(auth.router)
app.include_router(clubs.router)
app.include_router(stocks.router)

# En sonda: /api dışındaki her yol static klasöründen sunulur
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
