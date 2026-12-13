import sqlite3

from app import config
from tests.conftest import HEADERS, new_client, register


def test_register_login_logout(client):
    register(client)
    assert client.get("/api/auth/me").json()["username"] == "furkan"

    client.post("/api/auth/logout", headers=HEADERS)
    assert client.get("/api/auth/me").status_code == 401

    r = client.post("/api/auth/login", json={"username": "FURKAN", "password": "gizli-parola-1"},
                    headers=HEADERS)
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_cookie_is_httponly(client):
    r = register(client)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_password_not_stored_in_plain_text(client):
    register(client, password="duz-metin-olmasin")
    conn = sqlite3.connect(config.DATABASE_PATH)
    stored = conn.execute("SELECT password_hash FROM users").fetchone()[0]
    assert "duz-metin-olmasin" not in stored
    # Oturum anahtarı da düz saklanmıyor
    token = client.cookies.get(config.SESSION_COOKIE)
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE token_hash = ?",
                        (token,)).fetchone()[0] == 0


def test_duplicate_username(client):
    register(client)
    other = new_client(client)
    r = other.post("/api/auth/register", json={"username": "Furkan", "password": "baska-parola"},
                   headers=HEADERS)
    assert r.status_code == 409


def test_invalid_registration(client):
    r = client.post("/api/auth/register", json={"username": "a", "password": "12345678"},
                    headers=HEADERS)
    assert r.status_code == 400
    r = client.post("/api/auth/register", json={"username": "furkan", "password": "kisa"},
                    headers=HEADERS)
    assert r.status_code == 400


def test_wrong_password_message_does_not_reveal_user(client):
    register(client)
    other = new_client(client)
    a = other.post("/api/auth/login", json={"username": "furkan", "password": "yanlis-parola"},
                   headers=HEADERS)
    b = other.post("/api/auth/login", json={"username": "yokboyle", "password": "yanlis-parola"},
                   headers=HEADERS)
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_is_rate_limited(client):
    register(client)
    other = new_client(client)
    for _ in range(config.LOGIN_MAX_FAILS):
        r = other.post("/api/auth/login", json={"username": "furkan", "password": "yanlis-parola"},
                       headers=HEADERS)
        assert r.status_code == 401
    # Doğru parola bile artık kabul edilmez
    r = other.post("/api/auth/login", json={"username": "furkan", "password": "gizli-parola-1"},
                   headers=HEADERS)
    assert r.status_code == 429


def test_requests_without_csrf_header_are_rejected(client):
    r = client.post("/api/auth/register", json={"username": "furkan", "password": "gizli-parola-1"})
    assert r.status_code == 403


def test_api_requires_login(client):
    for path in ("/api/auth/me", "/api/stocks", "/api/clubs/1/portfolio", "/api/clubs/1/trades"):
        assert client.get(path).status_code == 401


def test_security_headers_and_static_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_static_files_revalidate_but_fonts_cache(client):
    """Stil dosyası her seferinde doğrulanır; yazı tipleri önbellekte kalabilir."""
    assert client.get("/style.css").headers["cache-control"] == "no-cache"
    assert client.get("/api/health").headers["cache-control"] == "no-store"
    font = client.get("/fonts/source-sans-3-latin-wght-normal.woff2")
    assert font.status_code == 200
    assert "cache-control" not in font.headers
