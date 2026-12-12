"""Fiyat motoru.

Gerçek borsa servisleri API anahtarı ve hesap istediği için bu sürümde
fiyatları kendimiz üretiyoruz. Uygulamanın geri kalanı yalnızca
PriceProvider arayüzünü bilir; ileride gerçek bir servis için aynı iki
metodu (price ve history) yazan yeni bir sınıf eklemek yeterlidir.

Simülatör nasıl çalışır?
    fiyat(t) = taban_fiyat * e^(dalgalar(t) + gürültü(t))

- Dalgalar: farklı uzunlukta üç sinüs dalgası (aylar, haftalar, saatler).
- Gürültü: her 15 dakikalık dilime sabit, rastgele görünen küçük bir sayı;
  dilimler arası düz çizgiyle birleştirilir ki fiyat zıplamasın.
- Her şey hisse koduyla tohumlanır (seed). Aynı an için aynı fiyat çıkar.
  Bu sayede geçmişi veritabanında saklamaya gerek kalmaz ve testler
  her çalıştırmada aynı sonucu verir.
- e üzeri kullanmak fiyatın asla sıfırın altına düşmemesini sağlar.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Protocol

DAY = 86_400


@dataclass(frozen=True)
class Stock:
    symbol: str
    name: str
    sector: str
    base_price: int  # kuruş


STOCKS = [
    Stock("ORNK", "Örnek Teknoloji", "Teknoloji", 22_000),
    Stock("ADAY", "Ada Yazılım", "Teknoloji", 6_450),
    Stock("BLTK", "Bulut Telekom", "Teknoloji", 9_700),
    Stock("MAVI", "Mavi Enerji", "Enerji", 8_100),
    Stock("GNSE", "Güneş Enerji", "Enerji", 3_920),
    Stock("KZYB", "Kuzey Banka", "Banka", 12_800),
    Stock("LMNB", "Liman Bankası", "Banka", 5_210),
]
STOCKS_BY_SYMBOL = {s.symbol: s for s in STOCKS}

# Grafik dönemleri: (geriye kaç saniye, kaç nokta)
PERIODS = {
    "1G": (DAY, 48),
    "1H": (7 * DAY, 56),
    "1A": (30 * DAY, 60),
    "1Y": (365 * DAY, 73),
}


class PriceProvider(Protocol):
    def price(self, symbol: str, ts: int) -> int: ...
    def history(self, symbol: str, start: int, end: int, points: int) -> list[dict]: ...


def _unit(*parts) -> float:
    """Verilen parçalardan 0 ile 1 arasında, hep aynı çıkan bir sayı üretir."""
    raw = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(raw[:8], "big") / 2**64


class SimulatedMarket:
    BUCKET = 15 * 60  # gürültü dilimi: 15 dakika

    def __init__(self, stocks=STOCKS):
        self.stocks = {s.symbol: s for s in stocks}
        # Her hisseye kendine özgü dalga boyları ve genlikler
        self.params = {}
        for s in stocks:
            u = lambda i: _unit(s.symbol, i)  # noqa: E731
            self.params[s.symbol] = [
                # (genlik, periyot gün, faz)
                (0.12 + 0.18 * u(1), 120 + 200 * u(2), 2 * math.pi * u(3)),
                (0.04 + 0.06 * u(4), 9 + 20 * u(5), 2 * math.pi * u(6)),
                (0.008 + 0.015 * u(7), 0.6 + 1.5 * u(8), 2 * math.pi * u(9)),
            ]

    def _noise(self, symbol: str, ts: int) -> float:
        k, frac = divmod(ts, self.BUCKET)
        a = _unit(symbol, "n", k) - 0.5
        b = _unit(symbol, "n", k + 1) - 0.5
        return 0.012 * (a + (b - a) * frac / self.BUCKET)

    def price(self, symbol: str, ts: int) -> int:
        stock = self.stocks[symbol]
        days = ts / DAY
        wave = sum(a * math.sin(2 * math.pi * days / period + phase)
                   for a, period, phase in self.params[symbol])
        return max(1, round(stock.base_price * math.exp(wave + self._noise(symbol, ts))))

    def history(self, symbol: str, start: int, end: int, points: int) -> list[dict]:
        if points < 2 or end <= start:
            return [{"t": end, "p": self.price(symbol, end)}]
        step = (end - start) / (points - 1)
        times = [round(start + i * step) for i in range(points)]
        return [{"t": t, "p": self.price(symbol, t)} for t in times]


# Uygulamanın kullandığı tek fiyat kaynağı. Gerçek servise geçerken
# sadece bu satır değişir.
market: PriceProvider = SimulatedMarket()


def day_stats(symbol: str, now: int) -> dict:
    """Son 24 saatin açılış, en düşük, en yüksek fiyatı ve değişim yüzdesi."""
    samples = market.history(symbol, now - DAY, now, 97)  # 15 dakikada bir
    prices = [s["p"] for s in samples]
    open_ = prices[0]
    last = prices[-1]
    return {
        "open": open_,
        "low": min(prices),
        "high": max(prices),
        "price": last,
        "change_pct": round((last - open_) * 100 / open_, 2),
    }
