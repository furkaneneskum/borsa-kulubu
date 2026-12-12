"""Kulüp kurma/katılma, portföy, sıralama, işlemler."""
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import config, security, trading
from ..db import get_db, transaction
from ..deps import current_user, get_membership, require_fetch
from ..market import DAY, STOCKS_BY_SYMBOL, market

router = APIRouter(prefix="/api/clubs", tags=["clubs"])

PORTFOLIO_PERIODS = {"1H": 7 * DAY, "1A": 30 * DAY, "3A": 90 * DAY, "Tümü": None}


class NewClub(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    days: int = Field(default=30)


class JoinClub(BaseModel):
    code: str = Field(min_length=3, max_length=20)


class NewTrade(BaseModel):
    symbol: str
    side: str
    quantity: int
    # Tarayıcı göndermezse sunucu üretir; ama çift tıklama koruması için
    # tarayıcının her sipariş penceresinde bir kez üretip göndermesi gerekir.
    request_id: str = Field(default_factory=lambda: uuid.uuid4().hex, max_length=64)


def _club_json(c, now):
    return {"id": c["id"], "name": c["name"], "invite_code": c["invite_code"],
            "starts_at": c["starts_at"], "ends_at": c["ends_at"],
            "starting_cash": c["starting_cash"], "ended": now >= c["ends_at"],
            "days_left": max(0, -(-(c["ends_at"] - now) // DAY))}


@router.post("", dependencies=[Depends(require_fetch)])
def create_club(body: NewClub, user=Depends(current_user), conn=Depends(get_db)):
    if body.days not in (7, 14, 30, 60, 90):
        raise HTTPException(status_code=400, detail="Süre 7, 14, 30, 60 ya da 90 gün olabilir.")
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Kulüp adı en az 2 karakter olmalı.")
    now = int(time.time())
    with transaction(conn):
        code = security.new_invite_code()
        while conn.execute("SELECT 1 FROM clubs WHERE invite_code = ?", (code,)).fetchone():
            code = security.new_invite_code()
        cur = conn.execute(
            """INSERT INTO clubs(name, invite_code, starting_cash, starts_at, ends_at, owner_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (name, code, config.STARTING_CASH, now, now + body.days * DAY, user["id"]))
        conn.execute("INSERT INTO memberships(club_id, user_id, cash, joined_at) VALUES (?, ?, ?, ?)",
                     (cur.lastrowid, user["id"], config.STARTING_CASH, now))
    return {"id": cur.lastrowid, "invite_code": code}


@router.post("/join", dependencies=[Depends(require_fetch)])
def join_club(body: JoinClub, user=Depends(current_user), conn=Depends(get_db)):
    key = f"join:{user['id']}"
    if security.too_many(conn, key, 20, 3600):
        raise HTTPException(status_code=429, detail="Çok fazla deneme. Biraz sonra tekrar dene.")
    code = body.code.strip().upper()
    club = conn.execute("SELECT * FROM clubs WHERE invite_code = ?", (code,)).fetchone()
    if not club:
        security.record_attempt(conn, key)
        raise HTTPException(status_code=404, detail="Bu davet kodu bulunamadı.")
    now = int(time.time())
    if now >= club["ends_at"]:
        raise HTTPException(status_code=400, detail="Bu kulübün yarışı bitmiş.")
    conn.execute(
        """INSERT OR IGNORE INTO memberships(club_id, user_id, cash, joined_at)
           VALUES (?, ?, ?, ?)""", (club["id"], user["id"], club["starting_cash"], now))
    return {"id": club["id"]}


@router.get("/{club_id}/portfolio")
def portfolio(club_id: int, period: str = Query("Tümü"), user=Depends(current_user),
              conn=Depends(get_db)):
    if period not in PORTFOLIO_PERIODS:
        raise HTTPException(status_code=400, detail="Geçersiz dönem.")
    m = get_membership(conn, club_id, user["id"])
    now = int(time.time())
    end = min(now, m["ends_at"])

    holdings = []
    for h in conn.execute("SELECT symbol, quantity, cost FROM holdings WHERE membership_id = ? "
                          "ORDER BY symbol", (m["membership_id"],)).fetchall():
        price = market.price(h["symbol"], end)
        value = price * h["quantity"]
        stock = STOCKS_BY_SYMBOL[h["symbol"]]
        holdings.append({
            "symbol": h["symbol"], "name": stock.name, "sector": stock.sector,
            "quantity": h["quantity"], "avg_cost": h["cost"] // h["quantity"], "price": price,
            "value": value, "pnl": value - h["cost"],
            "pnl_pct": round((value - h["cost"]) * 100 / h["cost"], 2) if h["cost"] else 0,
            "spark": [p["p"] for p in market.history(h["symbol"], end - DAY, end, 12)],
        })
    holdings_value = sum(h["value"] for h in holdings)
    total = m["cash"] + holdings_value

    span = PORTFOLIO_PERIODS[period]
    start = m["starts_at"] if span is None else max(m["starts_at"], end - span)
    trades = trading.member_trades(conn, m["membership_id"])
    times = trading.sample_times(start, end, 40)
    values = trading.value_series(m["starting_cash"], trades, times)
    yesterday = trading.value_series(m["starting_cash"], trades, [max(m["starts_at"], end - DAY)])[0]

    board = trading.leaderboard(conn, m, now)
    me = next(r for r in board if r["membership_id"] == m["membership_id"])
    return {
        "club": _club_json(m, now),
        "cash": m["cash"], "holdings_value": holdings_value, "total": total,
        "pnl": total - m["starting_cash"],
        "pnl_pct": round((total - m["starting_cash"]) * 100 / m["starting_cash"], 2),
        "today": total - yesterday,
        "holdings": holdings,
        "chart": {"period": period, "points": [{"t": t, "v": v} for t, v in zip(times, values)],
                  "change": values[-1] - values[0]},
        "rank": me["rank"], "members": len(board),
    }


@router.get("/{club_id}/leaderboard")
def leaderboard(club_id: int, user=Depends(current_user), conn=Depends(get_db)):
    m = get_membership(conn, club_id, user["id"])
    now = int(time.time())
    board = trading.leaderboard(conn, m, now)

    # Yarış grafiği: herkesin değerini kulübün başından bugüne 30 noktada hesapla
    times = trading.sample_times(m["starts_at"], min(now, m["ends_at"]), 30)
    for r in board:
        r["series"] = trading.value_series(m["starting_cash"],
                                           trading.member_trades(conn, r["membership_id"]), times)
        r["is_me"] = r["user_id"] == user["id"]
        del r["user_id"]
    return {"club": _club_json(m, now), "times": times, "rows": board}


@router.get("/{club_id}/trades")
def list_trades(club_id: int, user=Depends(current_user), conn=Depends(get_db)):
    m = get_membership(conn, club_id, user["id"])
    rows = conn.execute(
        """SELECT id, symbol, side, quantity, price, total, realized, created_at FROM trades
           WHERE membership_id = ? ORDER BY created_at DESC, id DESC LIMIT 200""",
        (m["membership_id"],)).fetchall()
    trades = [dict(r) | {"name": STOCKS_BY_SYMBOL[r["symbol"]].name} for r in rows]
    return {
        "club": _club_json(m, int(time.time())),
        "starting_cash": m["starting_cash"], "joined_at": m["joined_at"], "cash": m["cash"],
        "realized_total": sum(t["realized"] for t in trades if t["side"] == "sell"),
        "trades": trades,
    }


@router.post("/{club_id}/trades", dependencies=[Depends(require_fetch)])
def create_trade(club_id: int, body: NewTrade, user=Depends(current_user), conn=Depends(get_db)):
    m = get_membership(conn, club_id, user["id"])
    try:
        trade = trading.execute_trade(conn, m["membership_id"], body.symbol.upper(), body.side,
                                      body.quantity, body.request_id)
    except trading.TradeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cash = conn.execute("SELECT cash FROM memberships WHERE id = ?",
                        (m["membership_id"],)).fetchone()[0]
    trade.pop("membership_id", None)
    return {"trade": trade, "cash": cash}
