"""Yerelde denemek için örnek veri oluşturur.

20 gün önce başlamış, 5 kişilik bir kulüp ve geçmiş tarihli işlemler kurar.
Böylece grafikler ve sıralama dolu görünür.

Kullanım:
    DATABASE_PATH=data/demo.db python -m scripts.demo_data

Kullanıcıların parolaları rastgele üretilir ve hiçbir yere kaydedilmez;
sadece "furkan" kullanıcısınınki bir kez ekrana yazılır.
Gerçek sunucuda ÇALIŞTIRMA.
"""
import secrets
import time

from app import config, db, security, trading
from app.market import DAY

USERS = ["furkan", "ayse", "mert", "elif", "can"]
PLAN = {  # (kaç gün önce, hisse, al/sat, adet)
    "furkan": [(19, "ORNK", "buy", 120), (15, "MAVI", "buy", 300), (9, "KZYB", "buy", 80),
               (6, "KZYB", "sell", 80), (3, "ADAY", "buy", 200)],
    "ayse": [(18, "ADAY", "buy", 600), (12, "BLTK", "buy", 250), (5, "ADAY", "sell", 300)],
    "mert": [(17, "KZYB", "buy", 300), (10, "GNSE", "buy", 900), (2, "GNSE", "sell", 400)],
    "elif": [(16, "LMNB", "buy", 800), (8, "MAVI", "buy", 400)],
    "can": [(14, "BLTK", "buy", 500), (7, "ORNK", "buy", 100), (4, "BLTK", "sell", 500)],
}


def main():
    conn = db.connect()
    db.init_db(conn)
    if conn.execute("SELECT 1 FROM users WHERE username = 'furkan'").fetchone():
        print("Örnek veri zaten var.")
        return
    now = int(time.time())
    start = now - 20 * DAY
    password = secrets.token_urlsafe(9)
    ids = {}
    for name in USERS:
        pw = password if name == "furkan" else secrets.token_urlsafe(16)
        ids[name] = conn.execute(
            "INSERT INTO users(username, password_hash, created_at) VALUES (?, ?, ?)",
            (name, security.hash_password(pw), start)).lastrowid
    club = conn.execute(
        """INSERT INTO clubs(name, invite_code, starting_cash, starts_at, ends_at, owner_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        ("Yazılımcılar", security.new_invite_code(), config.STARTING_CASH, start,
         start + 30 * DAY, ids["furkan"])).lastrowid
    for name, plan in PLAN.items():
        mid = conn.execute(
            "INSERT INTO memberships(club_id, user_id, cash, joined_at) VALUES (?, ?, ?, ?)",
            (club, ids[name], config.STARTING_CASH, start)).lastrowid
        for days_ago, symbol, side, qty in plan:
            trading.execute_trade(conn, mid, symbol, side, qty, secrets.token_hex(8),
                                  now=now - days_ago * DAY)
    print(f"Hazır. Giriş: furkan / {password}")


if __name__ == "__main__":
    main()
