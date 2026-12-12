"""Gerçek tarayıcı testi: her ekrandaki düğme ve bağlantıları tek tek dener.

Çalıştırmak için Playwright gerekir:
    pip install playwright && playwright install chromium
Yoksa bu test atlanır. SCREENSHOTS=1 verilirse docs/screenshots klasörüne
README için ekran görüntüsü kaydeder.
"""
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
PHONE = {"width": 390, "height": 844}


def start_server(db_dir, **extra_env):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_PATH=str(db_dir / "e2e.db"), **extra_env)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/api/health").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    return proc, url


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    proc, url = start_server(tmp_path_factory.mktemp("db"))
    yield url
    proc.terminate()
    proc.wait()


@pytest.fixture(scope="module")
def demo_server(tmp_path_factory):
    proc, url = start_server(tmp_path_factory.mktemp("demo"), DEMO_MODE="1")
    yield url
    proc.terminate()
    proc.wait()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def new_page(browser, errors):
    ctx = browser.new_context(viewport=PHONE, device_scale_factor=2, locale="tr-TR")
    ctx.grant_permissions(["clipboard-read", "clipboard-write"])
    page = ctx.new_page()
    # Tarayıcı, bilerek denediğimiz yanlış parola (401) ve yanlış davet kodu (404)
    # yanıtlarını da konsola "Failed to load resource" diye yazar; onlar beklenen
    # durumlar. Geri kalan her konsol hatası ve JavaScript hatası testi düşürür.
    page.on("console", lambda m: m.type == "error"
            and not m.text.startswith("Failed to load resource") and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    return page


def shot(page, name):
    if os.environ.get("SCREENSHOTS") == "1":
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.wait_for_timeout(200)
        page.screenshot(path=str(SHOTS / f"{name}.png"))


def no_sideways_scroll(page):
    assert page.evaluate("document.documentElement.scrollWidth") <= PHONE["width"], page.url


def test_full_flow(server, browser):
    errors = []
    page = new_page(browser, errors)

    # ---------- Giriş ekranı ----------
    page.goto(server + "/")
    expect(page).to_have_url(re.compile("#/giris$"))
    expect(page.get_by_role("heading", name="Arkadaşlarınla borsada yarış")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Demo ile dene"))).to_have_count(0)
    no_sideways_scroll(page)
    shot(page, "1-giris")

    page.get_by_role("tab", name="Hesap aç").click()
    expect(page.get_by_label("Davet kodu (yoksa boş bırak)")).to_be_visible()
    page.get_by_role("tab", name="Giriş yap").click()
    expect(page.get_by_label("Davet kodu (yoksa boş bırak)")).to_have_count(0)

    page.get_by_role("tab", name="Hesap aç").click()
    page.get_by_label("Kullanıcı adı").fill("furkan")
    page.get_by_label("Parola").fill("kisa")
    page.get_by_role("button", name="Hesabı oluştur").click()
    expect(page.get_by_role("alert")).to_have_text("Parola en az 8 karakter olmalı.")
    page.get_by_label("Parola").fill("gizli-parola-1")
    page.get_by_role("button", name="Hesabı oluştur").click()

    # ---------- Kulüp kur ----------
    expect(page).to_have_url(re.compile("#/kulup$"))
    page.get_by_role("button", name="Kulübü kur").click()
    expect(page.locator("#create .error")).to_have_text("Kulübe en az 2 harfli bir ad ver.")
    page.get_by_label("Davet kodu", exact=True).fill("YOK-YOK")
    page.get_by_role("button", name="Katıl").click()
    expect(page.locator("#join .error")).to_have_text("Bu davet kodu bulunamadı.")
    page.get_by_label("Kulüp adı").fill("Yazılımcılar")
    page.get_by_label("Yarış süresi").select_option("30")
    page.get_by_role("button", name="Kulübü kur").click()

    # ---------- Portföy (boş) ----------
    expect(page).to_have_url(re.compile("#/portfoy$"))
    expect(page.locator(".big-number")).to_have_text("100.000 ₺")
    expect(page.get_by_text("Henüz hissen yok.")).to_be_visible()
    for period in ("1H", "1A", "3A", "Tümü"):
        page.get_by_role("button", name=period, exact=True).click()
        expect(page.get_by_role("button", name=period, exact=True)).to_have_attribute("aria-pressed", "true")
    page.get_by_role("link", name="Piyasaya git").click()

    # ---------- Piyasa ----------
    expect(page).to_have_url(re.compile("#/piyasa$"))
    rows = page.locator("#stocks a.item")
    expect(rows).to_have_count(7)
    page.get_by_role("button", name="Enerji").click()
    expect(rows).to_have_count(2)
    page.get_by_role("button", name="Banka").click()
    expect(rows).to_have_count(2)
    page.get_by_role("button", name="Teknoloji").click()
    expect(rows).to_have_count(3)
    page.get_by_role("button", name="Tümü").click()
    page.get_by_placeholder("Şirket adı ya da kısaltma").fill("kuzey")
    expect(rows).to_have_count(1)
    page.get_by_placeholder("Şirket adı ya da kısaltma").fill("")
    expect(rows).to_have_count(7)
    no_sideways_scroll(page)
    shot(page, "3-piyasa")
    rows.filter(has_text="Örnek Teknoloji").click()

    # ---------- Hisse detayı ----------
    expect(page).to_have_url(re.compile("#/hisse/ORNK$"))
    for period in ("1G", "1H", "1Y", "1A"):
        page.get_by_role("button", name=period, exact=True).click()
        expect(page.get_by_role("button", name=period, exact=True)).to_have_attribute("aria-pressed", "true")
    box = page.locator("#chart").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + 40)
    expect(page.locator("#tip")).to_be_visible()
    page.mouse.move(0, 0)

    qty = page.locator("#qty")
    page.get_by_role("button", name="Adedi artır").click()
    expect(qty).to_have_value("2")
    page.get_by_role("button", name="Adedi azalt").click()
    expect(qty).to_have_value("1")
    qty.fill("10")
    expect(page.locator("#order")).to_contain_text("10 adet al")
    no_sideways_scroll(page)
    shot(page, "4-hisse")

    page.locator("#order").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.get_by_role("button", name="Vazgeç").click()
    expect(page.get_by_role("dialog")).to_have_count(0)

    page.locator("#order").click()
    shot(page, "4b-onay")
    page.get_by_role("button", name="Onayla").dblclick()  # çift tıklama tek işlem olmalı
    expect(page.get_by_role("heading", name="İşlem tamam")).to_be_visible()
    page.get_by_role("button", name="Devam et").click()
    expect(page.get_by_text("10 adet", exact=False).first).to_be_visible()

    page.get_by_role("tab", name="Sat").click()
    qty.fill("4")
    expect(page.locator("#order")).to_contain_text("4 adet sat")
    page.locator("#order").click()
    page.get_by_role("button", name="Onayla").click()
    expect(page.get_by_text("4 adet ORNK satıldı.")).to_be_visible()
    page.get_by_role("link", name="Portföye dön").click()

    # ---------- Portföy (dolu) ----------
    expect(page).to_have_url(re.compile("#/portfoy$"))
    holding = page.locator("a.item", has_text="Örnek Teknoloji")
    expect(holding).to_contain_text("6 adet")
    no_sideways_scroll(page)
    shot(page, "2-portfoy")
    holding.click()
    expect(page).to_have_url(re.compile("#/hisse/ORNK$"))
    page.get_by_role("link", name="Piyasaya dön").click()
    expect(page).to_have_url(re.compile("#/piyasa$"))

    # ---------- Alt menü: Geçmiş ----------
    page.get_by_role("navigation", name="Ana menü").get_by_role("link", name="Geçmiş").click()
    items = page.locator("#trades .item")
    expect(items).to_have_count(3)  # 1 alım + 1 satım + başlangıç parası
    page.get_by_role("tab", name="Alımlar").click()
    expect(items).to_have_count(1)
    page.get_by_role("tab", name="Satışlar").click()
    expect(items).to_have_count(1)
    page.get_by_role("tab", name="Tümü").click()
    no_sideways_scroll(page)
    shot(page, "6-gecmis")

    # ---------- İkinci kullanıcı davet koduyla katılır ----------
    page.get_by_role("navigation", name="Ana menü").get_by_role("link", name="Sıralama").click()
    invite = page.get_by_role("button", name=re.compile("Arkadaş davet et"))
    code = invite.inner_text().split("·")[-1].strip()
    invite.click()
    expect(page.get_by_role("status")).to_contain_text(code)

    friend = new_page(browser, errors)
    friend.goto(server + "/#/giris")
    friend.get_by_role("tab", name="Hesap aç").click()
    friend.get_by_label("Kullanıcı adı").fill("ayse")
    friend.get_by_label("Parola").fill("ayse-parola-9")
    friend.get_by_label("Davet kodu (yoksa boş bırak)").fill(code.lower())
    friend.get_by_role("button", name="Hesabı oluştur").click()
    expect(friend).to_have_url(re.compile("#/portfoy$"))
    expect(friend.locator(".club-pill")).to_contain_text("Yazılımcılar")

    page.reload()
    expect(page.locator(".podium .name")).to_have_count(2)
    expect(page.get_by_text("2 üye")).to_be_visible()
    no_sideways_scroll(page)
    shot(page, "5-siralama")

    # ---------- Kulüpler: ikinci kulüp, değiştirme, çıkış ----------
    page.get_by_role("navigation", name="Ana menü").get_by_role("link", name="Portföy").click()
    page.locator(".club-pill").click()
    expect(page).to_have_url(re.compile("#/kulup$"))
    page.get_by_label("Kulüp adı").fill("Hafta sonu")
    page.get_by_label("Yarış süresi").select_option("7")
    page.get_by_role("button", name="Kulübü kur").click()
    expect(page.locator(".club-pill")).to_contain_text("Hafta sonu")
    page.locator(".club-pill").click()
    page.locator("[data-club]", has_text="Yazılımcılar").click()
    expect(page.locator(".club-pill")).to_contain_text("Yazılımcılar")
    page.locator(".club-pill").click()
    page.get_by_role("link", name="Portföye dön").click()
    expect(page).to_have_url(re.compile("#/portfoy$"))
    page.locator(".club-pill").click()
    page.get_by_role("button", name="Çıkış yap").click()
    expect(page).to_have_url(re.compile("#/giris$"))

    # Korumalı sayfaya girişsiz gidilemez
    page.goto(server + "/#/portfoy")
    expect(page).to_have_url(re.compile("#/giris$"))

    # ---------- Tekrar giriş ----------
    page.get_by_label("Kullanıcı adı").fill("furkan")
    page.get_by_label("Parola").fill("yanlis-parola")
    page.get_by_role("button", name="Giriş yap", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("Kullanıcı adı ya da parola yanlış.")
    page.get_by_label("Parola").fill("gizli-parola-1")
    page.get_by_role("button", name="Giriş yap", exact=True).click()
    expect(page).to_have_url(re.compile("#/portfoy$"))

    # Çift tıklamaya rağmen ilk kulüpte tek alım kaydedilmiş olmalı
    page.locator(".club-pill").click()
    page.locator("[data-club]", has_text="Yazılımcılar").click()
    expect(page.locator(".club-pill")).to_contain_text("Yazılımcılar")
    page.get_by_role("navigation", name="Ana menü").get_by_role("link", name="Geçmiş").click()
    expect(page.locator("#trades .item", has_text="Alım")).to_have_count(1)

    assert errors == [], errors


def test_demo_button(demo_server, browser):
    errors = []
    page = new_page(browser, errors)
    page.goto(demo_server + "/")
    page.get_by_role("button", name=re.compile("Demo ile dene")).click()
    expect(page).to_have_url(re.compile("#/portfoy$"))
    expect(page.locator(".club-pill")).to_contain_text("Demo Yarışı")
    expect(page.locator(".list a.item")).to_have_count(3)  # ORNK, MAVI, ADAY
    no_sideways_scroll(page)
    page.get_by_role("navigation", name="Ana menü").get_by_role("link", name="Sıralama").click()
    expect(page.locator(".list .item")).to_have_count(5)
    expect(page.get_by_text("Ayşe K.").first).to_be_visible()
    page.get_by_role("navigation", name="Ana menü").get_by_role("link", name="Geçmiş").click()
    expect(page.locator("#trades .item")).to_have_count(6)
    assert errors == [], errors


def test_desktop_layout(demo_server, browser):
    """Geniş ekranda yan menü görünür, her ekran yatay kaydırma olmadan açılır."""
    errors = []
    ctx = browser.new_context(viewport={"width": 1366, "height": 820}, locale="tr-TR")
    page = ctx.new_page()
    page.on("console", lambda m: m.type == "error"
            and not m.text.startswith("Failed to load resource") and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))

    page.goto(demo_server + "/")
    expect(page.get_by_role("heading", name="Arkadaşlarınla borsada yarış")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 1366
    page.get_by_role("button", name=re.compile("Demo ile dene")).click()
    expect(page).to_have_url(re.compile("#/portfoy$"))

    menu = page.get_by_role("navigation", name="Ana menü")
    expect(menu).to_be_visible()
    box = menu.bounding_box()
    assert box["x"] == 0 and box["width"] < 300 and box["height"] > 700  # solda dikey menü
    expect(page.get_by_text("Yarış durumu")).to_be_visible()

    for name, heading in (("Piyasa", "Piyasa"), ("Sıralama", "Yarış"), ("Geçmiş", "Geçmiş"),
                          ("Portföy", "Portföyüm")):
        menu.get_by_role("link", name=name, exact=True).click()
        expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") <= 1366, name

    # Hisse sayfasında da yan menü durur; geri dönüş ve sipariş çalışır
    menu.get_by_role("link", name="Piyasa", exact=True).click()
    page.locator("#stocks a.item", has_text="Kuzey Banka").click()
    expect(page).to_have_url(re.compile("#/hisse/KZYB$"))
    expect(menu).to_be_visible()
    expect(page.get_by_text("24 saatlik aralık")).to_be_visible()
    page.locator("#order").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.get_by_role("button", name="Vazgeç").click()
    page.get_by_role("link", name="Piyasaya dön").click()
    expect(page).to_have_url(re.compile("#/piyasa$"))

    # Menüdeki kullanıcı kutusu kulüpler ekranına götürür
    page.locator("#nav-user").click()
    expect(page.get_by_role("heading", name="Kulüpler")).to_be_visible()
    expect(menu).to_be_visible()
    assert errors == [], errors
    ctx.close()


def test_phone_stock_page_has_no_bottom_menu(demo_server, browser):
    errors = []
    page = new_page(browser, errors)
    page.goto(demo_server + "/")
    page.get_by_role("button", name=re.compile("Demo ile dene")).click()
    expect(page.get_by_role("navigation", name="Ana menü")).to_be_visible()
    page.goto(demo_server + "/#/hisse/ORNK")
    expect(page.locator("#order")).to_be_visible()
    expect(page.get_by_role("navigation", name="Ana menü")).to_be_hidden()
    no_sideways_scroll(page)
    assert errors == [], errors
