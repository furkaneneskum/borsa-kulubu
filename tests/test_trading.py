import threading
import time

from app import config, db, trading
from tests.conftest import HEADERS, make_club, new_client, register

START = config.STARTING_CASH


def buy(client, club_id, symbol, qty, side="buy", request_id=None):
    body = {"symbol": symbol, "side": side, "quantity": qty}
    if request_id:
        body["request_id"] = request_id
    return client.post(f"/api/clubs/{club_id}/trades", json=body, headers=HEADERS)


def test_create_and_join_club(client):
    register(client)
    club = make_club(client)
    friend = new_client(client)
    register(friend, "ayse")
    r = friend.post("/api/clubs/join", json={"code": club["invite_code"].lower()}, headers=HEADERS)
    assert r.status_code == 200 and r.json()["id"] == club["id"]
    board = client.get(f"/api/clubs/{club['id']}/leaderboard").json()
    assert [row["username"] for row in board["rows"]] == ["ayse", "furkan"]  # eşitlikte alfabetik


def test_outsider_cannot_see_club(client):
    register(client)
    club = make_club(client)
    stranger = new_client(client)
    register(stranger, "yabanci")
    for path in ("portfolio", "trades", "leaderboard"):
        assert stranger.get(f"/api/clubs/{club['id']}/{path}").status_code == 404
    assert buy(stranger, club["id"], "ORNK", 1).status_code == 404


def test_bad_invite_code(client):
    register(client)
    r = client.post("/api/clubs/join", json={"code": "YOK-YOK"}, headers=HEADERS)
    assert r.status_code == 404


def test_buy_and_sell_math(client, fixed_prices):
    register(client)
    cid = make_club(client)["id"]
    r = buy(client, cid, "ORNK", 100)
    assert r.status_code == 200
    assert r.json()["cash"] == START - 100 * 22_000

    fixed_prices["ORNK"] = 24_000  # fiyat yükseldi
    p = client.get(f"/api/clubs/{cid}/portfolio").json()
    assert p["holdings"][0]["value"] == 2_400_000
    assert p["holdings"][0]["pnl"] == 200_000
    assert p["total"] == START + 200_000

    r = buy(client, cid, "ORNK", 40, side="sell")
    assert r.json()["trade"]["realized"] == 40 * (24_000 - 22_000)
    p = client.get(f"/api/clubs/{cid}/portfolio").json()
    assert p["holdings"][0]["quantity"] == 60
    assert p["holdings"][0]["avg_cost"] == 22_000

    buy(client, cid, "ORNK", 60, side="sell")
    p = client.get(f"/api/clubs/{cid}/portfolio").json()
    assert p["holdings"] == []
    assert p["cash"] == START + 100 * 2_000

    t = client.get(f"/api/clubs/{cid}/trades").json()
    assert len(t["trades"]) == 3
    assert t["realized_total"] == 200_000


def test_price_comes_from_server(client, fixed_prices):
    register(client)
    cid = make_club(client)["id"]
    r = client.post(f"/api/clubs/{cid}/trades", headers=HEADERS,
                    json={"symbol": "ORNK", "side": "buy", "quantity": 1, "price": 1})
    assert r.json()["trade"]["price"] == 22_000


def test_cannot_overspend_or_oversell(client, fixed_prices):
    register(client)
    cid = make_club(client)["id"]
    too_many = START // 22_000 + 1
    r = buy(client, cid, "ORNK", too_many)
    assert r.status_code == 400 and "nakd" in r.json()["detail"]
    r = buy(client, cid, "ORNK", 1, side="sell")
    assert r.status_code == 400
    for bad in ({"symbol": "YOK", "side": "buy", "quantity": 1},
                {"symbol": "ORNK", "side": "hold", "quantity": 1},
                {"symbol": "ORNK", "side": "buy", "quantity": 0},
                {"symbol": "ORNK", "side": "buy", "quantity": -5}):
        assert client.post(f"/api/clubs/{cid}/trades", json=bad, headers=HEADERS).status_code == 400
    assert client.get(f"/api/clubs/{cid}/portfolio").json()["cash"] == START


def test_double_click_creates_one_trade(client, fixed_prices):
    register(client)
    cid = make_club(client)["id"]
    a = buy(client, cid, "MAVI", 10, request_id="siparis-1")
    b = buy(client, cid, "MAVI", 10, request_id="siparis-1")
    assert a.json()["trade"]["id"] == b.json()["trade"]["id"]
    assert b.json()["trade"]["duplicate"] is True
    assert len(client.get(f"/api/clubs/{cid}/trades").json()["trades"]) == 1


def test_parallel_buys_cannot_spend_same_money(client, fixed_prices, tmp_path):
    """İki istek aynı anda gelse bile toplam harcama nakdi aşamaz."""
    register(client)
    cid = make_club(client)["id"]
    conn = db.connect()
    mid = conn.execute("SELECT id FROM memberships WHERE club_id = ?", (cid,)).fetchone()[0]
    conn.close()
    qty = (START // 22_000) * 2 // 3   # her biri paranın üçte ikisi
    results = []

    def worker(i):
        c = db.connect()
        try:
            trading.execute_trade(c, mid, "ORNK", "buy", qty, f"paralel-{i}")
            results.append("ok")
        except trading.TradeError:
            results.append("red")
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "red"]
    assert client.get(f"/api/clubs/{cid}/portfolio").json()["cash"] == START - qty * 22_000


def test_no_trading_after_race_ends(client, fixed_prices):
    register(client)
    cid = make_club(client, days=7)["id"]
    conn = db.connect()
    conn.execute("UPDATE clubs SET ends_at = ? WHERE id = ?", (int(time.time()) - 1, cid))
    conn.close()
    r = buy(client, cid, "ORNK", 1)
    assert r.status_code == 400 and "bitti" in r.json()["detail"]


def test_invalid_club_duration(client):
    register(client)
    r = client.post("/api/clubs", json={"name": "Deneme", "days": 3}, headers=HEADERS)
    assert r.status_code == 400


def test_replay_matches_current_value(client):
    """Geçmişi yeniden oynatarak bulunan değer, veritabanındaki değerle aynı olmalı."""
    register(client)
    cid = make_club(client)["id"]
    buy(client, cid, "ORNK", 50)
    buy(client, cid, "KZYB", 30)
    buy(client, cid, "ORNK", 20, side="sell")
    conn = db.connect()
    mid = conn.execute("SELECT id FROM memberships WHERE club_id = ?", (cid,)).fetchone()[0]
    now = int(time.time()) + 1
    replay = trading.value_series(START, trading.member_trades(conn, mid), [now])[0]
    assert replay == trading.current_value(conn, mid, now)
    conn.close()


def test_leaderboard_order(client, fixed_prices):
    register(client)
    club = make_club(client)
    friend = new_client(client)
    register(friend, "ayse")
    friend.post("/api/clubs/join", json={"code": club["invite_code"]}, headers=HEADERS)
    buy(friend, club["id"], "ORNK", 100)
    fixed_prices["ORNK"] = 30_000
    board = client.get(f"/api/clubs/{club['id']}/leaderboard").json()
    assert board["rows"][0]["username"] == "ayse"
    assert board["rows"][0]["pnl"] == 100 * 8_000
    assert board["rows"][1]["is_me"] is True
    assert len(board["rows"][0]["series"]) == len(board["times"])


def test_stock_endpoints(client):
    register(client)
    cid = make_club(client)["id"]
    stocks = client.get("/api/stocks").json()["stocks"]
    assert len(stocks) == 7 and all(s["price"] > 0 for s in stocks)
    for period in ("1G", "1H", "1A", "1Y"):
        d = client.get(f"/api/stocks/ORNK?period={period}&club_id={cid}").json()
        assert len(d["history"]) > 10
        assert d["position"]["cash"] == START
    assert client.get("/api/stocks/YOK").status_code == 404
    assert client.get("/api/stocks/ORNK?period=5Y").status_code == 400


def test_demo_is_off_by_default(client):
    assert client.get("/api/config").json() == {"demo": False}
    assert client.post("/api/auth/demo", headers=HEADERS).status_code == 404


def test_demo_guest_gets_filled_race(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    r = client.post("/api/auth/demo", headers=HEADERS)
    assert r.status_code == 200
    cid = r.json()["club_id"]
    me = client.get("/api/auth/me").json()
    assert me["username"].startswith("misafir_")
    p = client.get(f"/api/clubs/{cid}/portfolio").json()
    assert p["holdings"] and p["members"] == 5
    assert len(client.get(f"/api/clubs/{cid}/trades").json()["trades"]) == 5
    # İkinci misafir aynı kulübe girer, yeni kulüp kurulmaz
    other = new_client(client)
    assert other.post("/api/auth/demo", headers=HEADERS).json()["club_id"] == cid
    board = client.get(f"/api/clubs/{cid}/leaderboard").json()
    assert len(board["rows"]) == 6
    # Örnek oyuncuların adlarıyla kimse kayıt olamaz
    r = other.post("/api/auth/register", json={"username": "Can D.", "password": "12345678"},
                   headers=HEADERS)
    assert r.status_code == 400


def test_demo_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    for _ in range(20):
        assert new_client(client).post("/api/auth/demo", headers=HEADERS).status_code == 200
    assert client.post("/api/auth/demo", headers=HEADERS).status_code == 429


def test_client_ip_header_is_only_trusted_when_configured(client, monkeypatch):
    register(client)
    other = new_client(client)
    for i in range(config.LOGIN_MAX_FAILS):
        other.post("/api/auth/login", json={"username": "furkan", "password": "yanlis-parola"},
                   headers=HEADERS | {"True-Client-IP": f"1.2.3.{i}"})
    # Başlık ayarlı değilken uydurma IP işe yaramaz: sınıra takılır
    r = other.post("/api/auth/login", json={"username": "furkan", "password": "gizli-parola-1"},
                   headers=HEADERS | {"True-Client-IP": "9.9.9.9"})
    assert r.status_code == 429
