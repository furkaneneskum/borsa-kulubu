"""LinkedIn kapak görseli (1200x627): siteyle aynı yazı tipi ve renkler."""
import pathlib
from playwright.sync_api import sync_playwright

root = pathlib.Path(__file__).resolve().parent.parent
shots = root / "docs" / "screenshots"
fonts = root / "static" / "fonts"

html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: "SS3"; font-weight: 200 900;
  src: url("file://{fonts}/source-sans-3-latin-wght-normal.woff2"); unicode-range: U+0000-00FF,U+0131,U+2000-206F,U+20AC; }}
@font-face {{ font-family: "SS3"; font-weight: 200 900;
  src: url("file://{fonts}/source-sans-3-latin-ext-wght-normal.woff2"); unicode-range: U+0100-02BA,U+20A0-20C0; }}
* {{ box-sizing: border-box; margin: 0; }}
body {{ width: 1200px; height: 627px; background: #F4F5F7; font-family: "SS3", sans-serif; color: #1B2128; position: relative; overflow: hidden; }}
.left {{ position: absolute; left: 56px; top: 78px; width: 560px; }}
h1 {{ font-size: 76px; line-height: 1.02; font-weight: 700; letter-spacing: -.02em; }}
.sub {{ font-size: 28px; color: #5F6B76; margin-top: 22px; }}
.rule {{ width: 64px; height: 4px; background: #1F5FA8; margin: 30px 0 26px; }}
ul {{ padding: 0; }}
li {{ list-style: none; font-size: 25px; color: #38424C; margin-bottom: 8px; }}
.chips {{ position: absolute; left: 56px; bottom: 56px; display: flex; gap: 12px; }}
.chips span {{ border: 1.5px solid #1B2128; padding: 6px 16px; font-size: 20px; font-weight: 600; }}
.phone {{ position: absolute; top: 44px; width: 280px; height: 583px; border: 8px solid #1B2128; border-bottom: 0; background: #fff; overflow: hidden; }}
.phone img {{ width: 100%; display: block; }}
.p1 {{ left: 600px; }} .p2 {{ left: 904px; }}
.bar {{ position: absolute; left: 0; right: 0; bottom: 0; height: 14px; background: #1B2128; }}
.bar i {{ position: absolute; left: 0; top: 0; height: 14px; width: 33%; background: #1F5FA8; }}
</style></head><body>
<div class="left"><h1>Virtual<br>Stock Club</h1>
<div class="sub">Arkadaşlar için sanal borsa yarışı</div><div class="rule"></div>
<ul><li>Kulüp kur, davet koduyla katıl</li><li>Sanal parayla hisse al ve sat</li><li>Sıralama ve fiyat grafikleri</li></ul></div>
<div class="chips"><span>Python</span><span>FastAPI</span><span>SQLite</span><span>JavaScript</span></div>
<div class="phone p1"><img src="file://{shots}/2-portfoy.png"></div>
<div class="phone p2"><img src="file://{shots}/5-siralama.png"></div>
<div class="bar"><i></i></div></body></html>"""

tmp = root / "scripts" / "_cover.html"
tmp.write_text(html, encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1200, "height": 627})
    pg.goto(f"file://{tmp}")
    pg.wait_for_timeout(500)
    pg.screenshot(path=str(shots / "linkedin-kapak.png"))
    b.close()
tmp.unlink()
print("ok")
