"""Uygulama ayarları.

Hiçbir gizli bilgi koda yazılmaz. Değişebilecek her şey ortam
değişkeninden (environment variable) okunur; yoksa güvenli bir
varsayılan kullanılır.
"""
import os

# SQLite dosyasının yolu. Sunucuda kalıcı bir diske işaret etmeli.
DATABASE_PATH = os.environ.get("DATABASE_PATH", "data/borsa.db")

# HTTPS üzerinde çalışırken "1" yapılır: çerez sadece şifreli bağlantıda gider.
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

SESSION_COOKIE = "oturum"
SESSION_DAYS = 14

# Kulübe katılan herkesin başladığı para (kuruş cinsinden: 100.000,00 ₺)
STARTING_CASH = 10_000_000

# Giriş denemesi sınırı: 15 dakikada en fazla 5 hatalı deneme
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_SECONDS = 15 * 60

# Bir kullanıcı adına, IP fark etmeksizin 15 dakikada en fazla 10 hatalı deneme
LOGIN_MAX_FAILS_PER_USER = 10

# Sunucu bir vekil sunucunun (Railway gibi) arkasındaysa "1": gerçek IP
# X-Real-IP başlığından okunur. Değilse bu başlığa güvenilmez.
TRUST_PROXY = os.environ.get("TRUST_PROXY", "0") == "1"

# Aynı IP adresinden saatte en fazla 10 yeni hesap
REGISTER_MAX_PER_HOUR = 10
