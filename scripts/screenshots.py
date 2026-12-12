"""README için ekran görüntüleri alır (örnek veriyle).

Kullanım:  python -m scripts.screenshots
"""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"


def main():
    tmp = tempfile.mkdtemp()
    env = dict(os.environ, DATABASE_PATH=f"{tmp}/demo.db")
    seed = subprocess.run([sys.executable, "-m", "scripts.demo_data"], cwd=ROOT, env=env,
                          capture_output=True, text=True, check=True)
    password = re.search(r"furkan / (\S+)", seed.stdout).group(1)
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8799"],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = "http://127.0.0.1:8799"
    try:
        for _ in range(50):
            try:
                httpx.get(url + "/api/health")
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        OUT.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              locale="tr-TR")

            def snap(name):
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT / f"{name}.png"))

            page.goto(url + "/#/giris")
            snap("1-giris")
            page.get_by_label("Kullanıcı adı").fill("furkan")
            page.get_by_label("Parola").fill(password)
            page.get_by_role("button", name="Giriş yap", exact=True).click()
            page.wait_for_url(re.compile("#/portfoy$"))
            snap("2-portfoy")
            page.goto(url + "/#/piyasa")
            snap("3-piyasa")
            page.goto(url + "/#/hisse/ORNK")
            page.locator("#qty").fill("10")
            snap("4-hisse")
            page.locator("#order").click()
            snap("4b-onay")
            page.goto(url + "/#/siralama")
            snap("5-siralama")
            page.goto(url + "/#/gecmis")
            snap("6-gecmis")
            b.close()
    finally:
        server.terminate()
    print("Kaydedildi:", OUT)


if __name__ == "__main__":
    main()
