"""Al/sat kuralları ve portföy hesapları.

Kurallar:
- Fiyatı her zaman sunucu belirler; tarayıcıdan gelen fiyata güvenilmez.
- Alımda yeterli nakit, satımda yeterli hisse olmalı.
- Kulübün süresi bittiyse işlem yapılamaz.
- Aynı request_id ile gelen ikinci istek yeni işlem açmaz.
"""
from __future__ import annotations

import time

from .db import transaction
from .market import DAY, STOCKS_BY_SYMBOL, market

MAX_QUANTITY = 1_000_000


class TradeError(Exception):
    """Kullanıcıya gösterilebilecek, anlaşılır bir hata."""


def execute_trade(conn, membership_id: int, symbol: str, side: str, quantity: int,
                  request_id: str, now: int | None = None) -> dict:
    now = now or int(time.time())
    if symbol not in STOCKS_BY_SYMBOL:
        raise TradeError("Böyle bir hisse yok.")
    if side not in ("buy", "sell"):
        raise TradeError("İşlem türü 'buy' ya da 'sell' olmalı.")
    if not (1 <= quantity <= MAX_QUANTITY):
        raise TradeError("Adet 1 ile 1.000.000 arasında olmalı.")

    with transaction(conn):
        # 1) Bu sipariş daha önce işlendiyse aynısını döndür (çift tıklama koruması)
        existing = conn.execute(
            "SELECT * FROM trades WHERE membership_id = ? AND request_id = ?",
            (membership_id, request_id)).fetchone()
        if existing:
            return dict(existing) | {"duplicate": True}

        member = conn.execute(
            """SELECT m.cash, c.ends_at FROM memberships m JOIN clubs c ON c.id = m.club_id
               WHERE m.id = ?""", (membership_id,)).fetchone()
        if now >= member["ends_at"]:
            raise TradeError("Yarış bitti, artık işlem yapılamaz.")

        price = market.price(symbol, now)
        total = price * quantity
        holding = conn.execute(
            "SELECT quantity, cost FROM holdings WHERE membership_id = ? AND symbol = ?",
            (membership_id, symbol)).fetchone()
        realized = 0

        if side == "buy":
            if member["cash"] < total:
                raise TradeError("Bu alım için nakdin yetmiyor.")
            conn.execute("UPDATE memberships SET cash = cash - ? WHERE id = ?", (total, membership_id))
            # Varsa üstüne ekle, yoksa yeni satır aç (UPSERT)
            conn.execute(
                """INSERT INTO holdings(membership_id, symbol, quantity, cost) VALUES (?, ?, ?, ?)
                   ON CONFLICT(membership_id, symbol)
                   DO UPDATE SET quantity = quantity + excluded.quantity, cost = cost + excluded.cost""",
                (membership_id, symbol, quantity, total))
        else:
            owned = holding["quantity"] if holding else 0
            if owned < quantity:
                raise TradeError(f"Elinde {owned} adet var, {quantity} adet satamazsın.")
            # Satılan kısmın maliyeti ortalama maliyetle hesaplanır
            if quantity == owned:
                cost_part = holding["cost"]
                conn.execute("DELETE FROM holdings WHERE membership_id = ? AND symbol = ?",
                             (membership_id, symbol))
            else:
                cost_part = holding["cost"] * quantity // owned
                conn.execute(
                    """UPDATE holdings SET quantity = quantity - ?, cost = cost - ?
                       WHERE membership_id = ? AND symbol = ?""",
                    (quantity, cost_part, membership_id, symbol))
            realized = total - cost_part
            conn.execute("UPDATE memberships SET cash = cash + ? WHERE id = ?", (total, membership_id))

        cur = conn.execute(
            """INSERT INTO trades(membership_id, symbol, side, quantity, price, total, realized,
                                  request_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (membership_id, symbol, side, quantity, price, total, realized, request_id, now))
        trade = conn.execute("SELECT * FROM trades WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(trade) | {"duplicate": False}


# ---------- Değer hesapları ----------

def current_value(conn, membership_id: int, now: int) -> int:
    cash = conn.execute("SELECT cash FROM memberships WHERE id = ?", (membership_id,)).fetchone()[0]
    rows = conn.execute("SELECT symbol, quantity FROM holdings WHERE membership_id = ?",
                        (membership_id,)).fetchall()
    return cash + sum(market.price(r["symbol"], now) * r["quantity"] for r in rows)


def value_series(start_cash: int, trades: list, times: list[int]) -> list[int]:
    """Geçmişteki her an için portföy değerini, işlemleri baştan oynatarak bulur.

    Değer geçmişini ayrıca saklamıyoruz: başlangıç parası + işlem listesi
    + fiyat fonksiyonu, herhangi bir andaki değeri yeniden hesaplamaya yeter.
    """
    trades = sorted(trades, key=lambda t: t["created_at"])
    cash, qty, i, out = start_cash, {}, 0, []
    for t in sorted(times):
        while i < len(trades) and trades[i]["created_at"] <= t:
            tr = trades[i]
            sign = 1 if tr["side"] == "buy" else -1
            cash -= sign * tr["total"]
            qty[tr["symbol"]] = qty.get(tr["symbol"], 0) + sign * tr["quantity"]
            i += 1
        out.append(cash + sum(market.price(s, t) * q for s, q in qty.items() if q))
    return out


def sample_times(start: int, end: int, points: int) -> list[int]:
    if end <= start:
        return [end]
    step = (end - start) / (points - 1)
    return [round(start + i * step) for i in range(points)]


def member_trades(conn, membership_id: int) -> list:
    return conn.execute(
        "SELECT symbol, side, quantity, total, created_at FROM trades WHERE membership_id = ?",
        (membership_id,)).fetchall()


def leaderboard(conn, club, now: int) -> list[dict]:
    members = conn.execute(
        """SELECT m.id, m.user_id, u.username FROM memberships m JOIN users u ON u.id = m.user_id
           WHERE m.club_id = ?""", (club["id"],)).fetchall()
    end = min(now, club["ends_at"])
    yesterday = max(club["starts_at"], end - DAY)
    rows = []
    for m in members:
        trades = member_trades(conn, m["id"])
        then, value = value_series(club["starting_cash"], trades, [yesterday, end])
        rows.append({"membership_id": m["id"], "user_id": m["user_id"], "username": m["username"],
                     "value": value, "value_yesterday": then})

    # Bugünkü ve dünkü sıraya göre kaç basamak yükseldiğini bul
    def ranks(key):
        ordered = sorted(rows, key=lambda r: (-r[key], r["username"].lower()))
        return {r["membership_id"]: i + 1 for i, r in enumerate(ordered)}

    now_rank, old_rank = ranks("value"), ranks("value_yesterday")
    for r in rows:
        r["rank"] = now_rank[r["membership_id"]]
        r["moved"] = old_rank[r["membership_id"]] - r["rank"]
        r["pnl"] = r["value"] - club["starting_cash"]
    return sorted(rows, key=lambda r: r["rank"])
