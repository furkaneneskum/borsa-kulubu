"""Veritabanı bağlantısı ve tablo şeması.

Paralar kuruş cinsinden INTEGER tutulur (220,50 ₺ -> 22050).
Ondalıklı sayı (float) kullanmayız, çünkü 0.1 + 0.2 bile float'ta
tam olarak 0.3 etmez; para hesabında bu kabul edilemez.

Zamanlar Unix saniyesi (INTEGER) olarak tutulur.
"""
import os
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id  INTEGER PRIMARY KEY,
    key TEXT NOT NULL,
    at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_login_attempts ON login_attempts(key, at);

CREATE TABLE IF NOT EXISTS clubs (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    invite_code   TEXT NOT NULL UNIQUE,
    starting_cash INTEGER NOT NULL,
    starts_at     INTEGER NOT NULL,
    ends_at       INTEGER NOT NULL,
    owner_id      INTEGER NOT NULL REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS memberships (
    id        INTEGER PRIMARY KEY,
    club_id   INTEGER NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cash      INTEGER NOT NULL CHECK (cash >= 0),
    joined_at INTEGER NOT NULL,
    UNIQUE (club_id, user_id)
);

CREATE TABLE IF NOT EXISTS stocks (
    symbol     TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    sector     TEXT NOT NULL,
    base_price INTEGER NOT NULL
);

-- cost: bu hisse için ödenen toplam para (ortalama maliyet = cost / quantity)
CREATE TABLE IF NOT EXISTS holdings (
    membership_id INTEGER NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    symbol        TEXT NOT NULL REFERENCES stocks(symbol),
    quantity      INTEGER NOT NULL CHECK (quantity > 0),
    cost          INTEGER NOT NULL,
    PRIMARY KEY (membership_id, symbol)
);

-- request_id: tarayıcının her sipariş için ürettiği tek seferlik kimlik.
-- Aynı kimlikle ikinci istek gelirse (çift tıklama) yeni işlem açılmaz.
CREATE TABLE IF NOT EXISTS trades (
    id            INTEGER PRIMARY KEY,
    membership_id INTEGER NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    symbol        TEXT NOT NULL REFERENCES stocks(symbol),
    side          TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity      INTEGER NOT NULL CHECK (quantity > 0),
    price         INTEGER NOT NULL,
    total         INTEGER NOT NULL,
    realized      INTEGER NOT NULL DEFAULT 0,
    request_id    TEXT NOT NULL,
    created_at    INTEGER NOT NULL,
    UNIQUE (membership_id, request_id)
);
-- Uygulamanın kendi küçük ayarları (ör. demo kulübünün numarası)
CREATE TABLE IF NOT EXISTS app_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trades_membership ON trades(membership_id, created_at);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    """Yeni bir bağlantı açar.

    isolation_level=None: sqlite3 modülünün kendi kendine işlem (transaction)
    başlatmasını kapatır. İşlemleri aşağıdaki transaction() ile biz yönetiriz.
    """
    path = path or config.DATABASE_PATH
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row          # satırlara row["username"] diye erişmek için
    conn.execute("PRAGMA foreign_keys = ON")  # REFERENCES kurallarını gerçekten uygula
    conn.execute("PRAGMA journal_mode = WAL")  # okuma ve yazma birbirini daha az bekler
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    """Ya hep ya hiç.

    BEGIN IMMEDIATE yazma kilidini hemen alır. Böylece aynı anda gelen iki
    alım isteği aynı parayı ikisi birden "var" sanamaz; ikincisi birincinin
    bitmesini bekler. Hata olursa ROLLBACK ile hiçbir değişiklik kalmaz.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def init_db(conn: sqlite3.Connection) -> None:
    """Tabloları oluşturur ve hisse listesini doldurur (zaten varsa dokunmaz)."""
    from .market import STOCKS

    conn.executescript(SCHEMA)
    with transaction(conn):
        for s in STOCKS:
            conn.execute(
                "INSERT OR IGNORE INTO stocks(symbol, name, sector, base_price) VALUES (?, ?, ?, ?)",
                (s.symbol, s.name, s.sector, s.base_price),
            )


def get_db():
    """FastAPI bağımlılığı: her istek kendi bağlantısını alır, sonunda kapatılır."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
