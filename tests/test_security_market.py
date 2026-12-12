from app import security
from app.market import DAY, STOCKS, SimulatedMarket, day_stats


def test_password_is_hashed_and_verified():
    h = security.hash_password("cok-gizli-123")
    assert "cok-gizli-123" not in h
    assert h.startswith("scrypt$")
    assert security.verify_password("cok-gizli-123", h)
    assert not security.verify_password("yanlis-parola", h)


def test_same_password_gives_different_hashes():
    assert security.hash_password("ayni-parola") != security.hash_password("ayni-parola")


def test_broken_hash_does_not_crash():
    assert not security.verify_password("x", "bozuk")


def test_username_and_password_rules():
    assert security.validate_credentials("furkan", "12345678") is None
    assert security.validate_credentials("fu", "12345678")            # çok kısa
    assert security.validate_credentials("furkan<b>", "12345678")     # yasak karakter
    assert security.validate_credentials("furkan", "1234567")         # kısa parola


def test_invite_code_format():
    code = security.new_invite_code()
    assert len(code) == 7 and code[3] == "-"


def test_prices_are_deterministic_and_positive():
    m1, m2 = SimulatedMarket(), SimulatedMarket()
    for s in STOCKS:
        for ts in (0, 1_700_000_000, 1_800_000_000):
            p = m1.price(s.symbol, ts)
            assert p > 0
            assert p == m2.price(s.symbol, ts)


def test_prices_stay_in_a_reasonable_band():
    m = SimulatedMarket()
    for s in STOCKS:
        prices = [m.price(s.symbol, 1_800_000_000 + i * 3600) for i in range(24 * 365)]
        assert min(prices) > s.base_price * 0.4
        assert max(prices) < s.base_price * 2.5


def test_prices_move_smoothly():
    """15 dakikada fiyat %2'den fazla zıplamamalı."""
    m = SimulatedMarket()
    for s in STOCKS:
        for i in range(500):
            ts = 1_800_000_000 + i * 900
            a, b = m.price(s.symbol, ts), m.price(s.symbol, ts + 900)
            assert abs(b - a) / a < 0.02


def test_history_and_day_stats():
    m = SimulatedMarket()
    h = m.history("ORNK", 1_800_000_000 - DAY, 1_800_000_000, 48)
    assert len(h) == 48 and h[0]["t"] < h[-1]["t"]
    stats = day_stats("ORNK", 1_800_000_000)
    assert stats["low"] <= stats["price"] <= stats["high"]
