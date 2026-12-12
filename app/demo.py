"""Demo modu.

Canlı sitede veritabanı kalıcı değil (ücretsiz sunucu her yeniden başladığında
sıfırlanır). Bunu avantaja çeviriyoruz: uygulama açılırken 20 gün önce başlamış
örnek bir yarış kurar. "Demo ile dene" düğmesine basan kişi için geçici bir
hesap açılır ve bu yarışa, geçmiş işlemleriyle birlikte eklenir. Böylece
bakan kişi kayıt olmadan dolu ekranları görür.

Sadece DEMO_MODE=1 iken çalışır.
"""
import secrets
import time

from . import config, security, trading
from .db import transaction
from .market import DAY

DEMO_DAYS_AGO = 20
DEMO_LENGTH_DAYS = 30

# Örnek oyuncular. Adlarında boşluk ve nokta olduğu için gerçek bir kullanıcı
# bu adlarla kayıt olamaz (kayıt kuralı buna izin vermez), çakışma olmaz.
BOTS = {
    "Ayşe K.": [(18, "ADAY", "buy", 600), (12, "BLTK", "buy", 250), (5, "ADAY", "sell", 300)],
    "Mert Y.": [(17, "KZYB", "buy", 300), (10, "GNSE", "buy", 900), (2, "GNSE", "sell", 400)],
    "Elif S.": [(16, "LMNB", "buy", 800), (8, "MAVI", "buy", 400)],
    "Can D.": [(14, "BLTK", "buy", 500), (7, "ORNK", "buy", 100), (4, "BLTK", "sell", 500)],
}
# Misafirin hazır geçmişi: portföyü boş görünmesin
GUEST_PLAN = [(19, "ORNK", "buy", 120), (15, "MAVI", "buy", 300), (9, "KZYB", "buy", 80),
              (6, "KZYB", "sell", 80), (3, "ADAY", "buy", 200)]


def _add_member(conn, club, user_id, plan, now):
    mid = conn.execute(
        "INSERT INTO memberships(club_id, user_id, cash, joined_at) VALUES (?, ?, ?, ?)",
        (club["id"], user_id, club["starting_cash"], club["starts_at"])).lastrowid
    for days_ago, symbol, side, qty in plan:
        trading.execute_trade(conn, mid, symbol, side, qty, secrets.token_hex(8),
                              now=now - days_ago * DAY)
    return mid


def _new_user(conn, username, now):
    # Rastgele, kimsenin bilmediği bir parola: bu hesaplara parolayla girilemez
    return conn.execute(
        "INSERT INTO users(username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, security.hash_password(secrets.token_urlsafe(24)), now)).lastrowid


def demo_club(conn, now: int | None = None):
    """Demo kulübünü döner; yoksa ya da yarışı bittiyse yenisini kurar."""
    now = now or int(time.time())
    row = conn.execute("SELECT value FROM app_state WHERE key = 'demo_club'").fetchone()
    club = None
    if row:
        club = conn.execute("SELECT * FROM clubs WHERE id = ?", (int(row["value"]),)).fetchone()
    if club and club["ends_at"] - now > 2 * DAY:
        return club

    start = now - DEMO_DAYS_AGO * DAY
    owner = None
    with transaction(conn):
        for name in BOTS:
            existing = conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()
            uid = existing["id"] if existing else _new_user(conn, name, start)
            owner = owner or uid
        cid = conn.execute(
            """INSERT INTO clubs(name, invite_code, starting_cash, starts_at, ends_at, owner_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            ("Demo Yarışı", security.new_invite_code(), config.STARTING_CASH, start,
             start + DEMO_LENGTH_DAYS * DAY, owner)).lastrowid
        conn.execute("INSERT OR REPLACE INTO app_state(key, value) VALUES ('demo_club', ?)", (str(cid),))
    club = conn.execute("SELECT * FROM clubs WHERE id = ?", (cid,)).fetchone()
    # execute_trade kendi transaction'ını açtığı için işlemler dışarıda yapılır
    for name, plan in BOTS.items():
        uid = conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()["id"]
        _add_member(conn, club, uid, plan, now)
    return club


def create_guest(conn, now: int | None = None) -> tuple[int, int]:
    """Geçici bir misafir hesabı açar, demo kulübüne ekler. (user_id, club_id) döner."""
    now = now or int(time.time())
    club = demo_club(conn, now)
    while True:
        username = f"misafir_{secrets.token_hex(3)}"
        if not conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            break
    uid = _new_user(conn, username, now)
    _add_member(conn, club, uid, GUEST_PLAN, now)
    return uid, club["id"]
