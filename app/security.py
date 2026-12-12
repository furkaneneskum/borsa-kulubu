"""Parola, oturum ve giriş denemesi sınırı.

Parolalar asla düz metin saklanmaz. scrypt, Python'un içinde gelen ve
bilerek yavaş + bellek isteyen bir hash fonksiyonudur; veritabanı çalınsa
bile parolaları deneme-yanılmayla bulmak çok pahalı olur.
Her parolaya ayrı rastgele "tuz" (salt) eklenir: aynı parolayı seçen iki
kişinin hash'i bile farklı çıkar.
"""
import hashlib
import hmac
import re
import secrets
import time

from . import config

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.]{3,20}$")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    # Ayarları da yanına yazarız ki ileride değiştirirsek eski hash'ler bozulmasın
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex),
                                n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    # compare_digest: karşılaştırma süresi kaç harfin tuttuğunu ele vermez
    return hmac.compare_digest(digest.hex(), digest_hex)


# Kayıtlı kullanıcı yokken de aynı süre harcamak için kullanılan sahte hash.
# Böylece "bu kullanıcı adı var mı?" sorusu yanıt süresinden anlaşılamaz.
DUMMY_HASH = hash_password(secrets.token_hex(8))


def validate_credentials(username: str, password: str) -> str | None:
    """Sorun varsa kullanıcıya gösterilecek Türkçe mesajı döner."""
    if not USERNAME_RE.match(username):
        return "Kullanıcı adı 3-20 karakter olmalı; harf, rakam, nokta ve alt çizgi kullanılabilir."
    if len(password) < 8:
        return "Parola en az 8 karakter olmalı."
    if len(password) > 128:
        return "Parola en fazla 128 karakter olabilir."
    return None


# ---------- Oturumlar ----------
# Tarayıcıya rastgele bir anahtar (token) verilir. Veritabanında anahtarın
# kendisi değil SHA-256 özeti saklanır; veritabanı sızsa bile oturumlar
# ele geçirilemez.

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = int(time.time()) + config.SESSION_DAYS * 86_400
    conn.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                 (hash_token(token), user_id, expires))
    return token


def delete_session(conn, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))


def user_from_token(conn, token: str | None):
    if not token:
        return None
    return conn.execute(
        """SELECT u.id, u.username FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = ? AND s.expires_at > ?""",
        (hash_token(token), int(time.time())),
    ).fetchone()


# ---------- Deneme sınırı ----------

def too_many(conn, key: str, limit: int, window: int) -> bool:
    since = int(time.time()) - window
    count = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE key = ? AND at > ?",
                         (key, since)).fetchone()[0]
    return count >= limit


def record_attempt(conn, key: str) -> None:
    now = int(time.time())
    conn.execute("INSERT INTO login_attempts(key, at) VALUES (?, ?)", (key, now))
    # Tablo sonsuza kadar büyümesin: bir günden eski kayıtları sil
    conn.execute("DELETE FROM login_attempts WHERE at < ?", (now - 86_400,))


def clear_attempts(conn, key: str) -> None:
    conn.execute("DELETE FROM login_attempts WHERE key = ?", (key,))


def new_invite_code() -> str:
    # Karışabilecek harfler (0/O, 1/I) çıkarıldı
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"{raw[:3]}-{raw[3:]}"
