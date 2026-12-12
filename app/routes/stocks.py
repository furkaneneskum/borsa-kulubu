"""Hisse listesi ve hisse detayı."""
import time

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import get_db
from ..deps import current_user, get_membership
from ..market import DAY, PERIODS, STOCKS, STOCKS_BY_SYMBOL, day_stats, market

router = APIRouter(prefix="/api/stocks", tags=["stocks"])


@router.get("")
def list_stocks(user=Depends(current_user)):
    now = int(time.time())
    out = []
    for s in STOCKS:
        stats = day_stats(s.symbol, now)
        out.append({"symbol": s.symbol, "name": s.name, "sector": s.sector,
                    "price": stats["price"], "change_pct": stats["change_pct"],
                    "spark": [p["p"] for p in market.history(s.symbol, now - DAY, now, 12)]})
    return {"stocks": out, "as_of": now}


@router.get("/{symbol}")
def stock_detail(symbol: str, period: str = Query("1A"), club_id: int | None = None,
                 user=Depends(current_user), conn=Depends(get_db)):
    symbol = symbol.upper()
    stock = STOCKS_BY_SYMBOL.get(symbol)
    if not stock:
        raise HTTPException(status_code=404, detail="Hisse bulunamadı.")
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="Geçersiz dönem.")
    now = int(time.time())
    span, points = PERIODS[period]
    history = market.history(symbol, now - span, now, points)
    result = {
        "symbol": symbol, "name": stock.name, "sector": stock.sector,
        "day": day_stats(symbol, now), "period": period, "history": history,
        "period_change_pct": round((history[-1]["p"] - history[0]["p"]) * 100 / history[0]["p"], 2),
        "position": None,
    }
    if club_id is not None:
        m = get_membership(conn, club_id, user["id"])
        h = conn.execute("SELECT quantity, cost FROM holdings WHERE membership_id = ? AND symbol = ?",
                         (m["membership_id"], symbol)).fetchone()
        price = result["day"]["price"]
        result["position"] = {
            "cash": m["cash"],
            "quantity": h["quantity"] if h else 0,
            "avg_cost": h["cost"] // h["quantity"] if h else 0,
            "pnl": (price * h["quantity"] - h["cost"]) if h else 0,
            "ended": now >= m["ends_at"],
        }
    return result
