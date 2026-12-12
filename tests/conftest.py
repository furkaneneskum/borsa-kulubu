import pytest
from fastapi.testclient import TestClient

from app import config, market as market_module

HEADERS = {"X-Requested-With": "fetch"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Her test kendi boş veritabanıyla başlar
    monkeypatch.setattr(config, "DATABASE_PATH", str(tmp_path / "test.db"))
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fixed_prices(monkeypatch):
    """Testlerde fiyatı biz belirleyelim: hesapları elle doğrulayabilelim."""
    prices = {s.symbol: s.base_price for s in market_module.STOCKS}
    monkeypatch.setattr(market_module.market, "price", lambda symbol, ts: prices[symbol])
    return prices


def register(client, username="furkan", password="gizli-parola-1"):
    r = client.post("/api/auth/register", json={"username": username, "password": password},
                    headers=HEADERS)
    assert r.status_code == 200, r.text
    return r


def new_client(app_client):
    """Aynı sunucuya bağlanan ikinci bir tarayıcı (ayrı çerezler)."""
    return TestClient(app_client.app)


def make_club(client, name="Yazılımcılar", days=30):
    r = client.post("/api/clubs", json={"name": name, "days": days}, headers=HEADERS)
    assert r.status_code == 200, r.text
    return r.json()
