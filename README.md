# Borsa Kulübü

Arkadaş grupları için **sanal parayla borsa yarışı**. Bir kulüp kurulur, arkadaşlar davet koduyla katılır, herkes 100.000 ₺ sanal parayla başlar. Hisse alıp satılır, yarışın sonunda portföyü en değerli olan kazanır.

> *A virtual stock-trading competition for groups of friends, built with FastAPI, SQLite and vanilla JavaScript.*

**Canlı:** [borsa-kulubu.onrender.com](https://borsa-kulubu.onrender.com) · kayıt gerekmez, **"Demo ile dene"** düğmesine basman yeterli. Ücretsiz sunucu uykudaysa ilk açılış bir dakika kadar sürebilir.

| Portföy | Hisse ve al/sat | Sıralama |
|---|---|---|
| ![Portföy](docs/screenshots/2-portfoy.png) | ![Hisse](docs/screenshots/4-hisse.png) | ![Sıralama](docs/screenshots/5-siralama.png) |

Bilgisayarda yan menü ve iki sütunlu yerleşim kullanılır:

| Portföy | Hisse ve al/sat |
|---|---|
| ![Portföy, geniş ekran](docs/screenshots/masaustu-portfoy.png) | ![Hisse, geniş ekran](docs/screenshots/masaustu-hisse.png) |

| Giriş | Piyasa | Onay | Geçmiş |
|---|---|---|---|
| ![Giriş](docs/screenshots/1-giris.png) | ![Piyasa](docs/screenshots/3-piyasa.png) | ![Onay](docs/screenshots/4b-onay.png) | ![Geçmiş](docs/screenshots/6-gecmis.png) |

## Özellikler

- Hesap açma ve giriş, kulüp kurma, davet koduyla katılma
- 7 hisselik piyasa: arama, sektör filtresi, 24 saatlik değişim
- Hisse grafiği (1 gün / 1 hafta / 1 ay / 1 yıl), grafikte parmakla gezinme
- Al / sat, işlemden önce onay penceresi
- Portföy değeri grafiği, varlık dağılımı (halka grafik), yarış durumu özeti
- Piyasa özeti (yükselen/düşen hisseler) ve hissede 24 saatlik fiyat aralığı
- "Demo ile dene": kayıt olmadan, dolu bir örnek yarışla deneme
- Kulüp sıralaması, kürsü ve herkesin çizgisinin aynı grafikte olduğu yarış grafiği
- İşlem geçmişi ve satışlardan elde edilen kâr/zarar
- Telefonda alt menü, bilgisayarda yan menü ve iki sütunlu yerleşim

## Teknik notlar

| Konu | Yaklaşım |
|---|---|
| Backend | FastAPI, tek uygulama hem API'yi hem sayfayı sunar |
| Veritabanı | SQLite, 9 tablo. Para **kuruş cinsinden tam sayı** tutulur |
| Arayüz | Kütüphanesiz JavaScript, grafikler elle üretilen SVG |
| Fiyatlar | Sunucudaki deterministik bir piyasa simülatörü (`app/market.py`). `PriceProvider` arayüzü sayesinde gerçek bir veri servisine geçmek tek sınıf eklemek demek |
| Portföy geçmişi | Ayrıca saklanmaz; başlangıç parası + işlemler + fiyat fonksiyonu ile istenen ana göre yeniden hesaplanır |

**Güvenlik**

- Parolalar `scrypt` ile, her biri ayrı tuzla hash'lenir
- Oturum anahtarı rastgele üretilir, veritabanında yalnızca SHA-256 özeti tutulur; çerez `HttpOnly` ve `SameSite=Lax`
- 15 dakikada 5 hatalı girişten sonra geçici kilit; hesap açma ve davet kodu denemeleri de sınırlı
- Değişiklik yapan her istekte CSRF için özel başlık kontrolü
- İşlem fiyatını her zaman sunucu belirler, tarayıcıdan gelen fiyat yok sayılır
- `BEGIN IMMEDIATE` ile aynı anda gelen iki alım aynı parayı harcayamaz; `request_id` ile çift tıklama tek işlem olur
- Kullanıcı metinleri HTML'e kaçırılarak basılır; sıkı Content-Security-Policy
- Kodda gizli anahtar yoktur, ayarlar ortam değişkenlerinden okunur

## Çalıştırma

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Tarayıcıda `http://127.0.0.1:8000` adresini aç ve "Hesap aç" sekmesinden ilk hesabını oluştur. API belgeleri: `/api/docs`.

**Demo modu:** `DEMO_MODE=1 uvicorn app.main:app --reload` ile açarsan uygulama 20 gün önce başlamış örnek bir yarış kurar ve giriş ekranında **"Demo ile dene"** düğmesi çıkar. Bu düğme geçici bir misafir hesabı açar, hesabı hazır işlemlerle birlikte örnek yarışa ekler. Canlı site bu modda çalışıyor.

## Testler

```bash
pip install -r requirements-dev.txt
playwright install chromium      # tarayıcı testi için (isteğe bağlı)
pytest
```

40 test var: parola ve oturum güvenliği, giriş sınırı, al/sat hesapları, eşzamanlı alım, çift tıklama, kulüp yetkileri, ve gerçek bir tarayıcıda (telefon ve geniş ekran boyutlarında) her ekrandaki düğme ve bağlantıları deneyen uçtan uca testler.

## Ortam değişkenleri

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `DATABASE_PATH` | `data/borsa.db` | SQLite dosyası; canlıda kalıcı diske işaret etmeli |
| `COOKIE_SECURE` | `0` | HTTPS'te `1` |
| `CLIENT_IP_HEADER` | _(boş)_ | Vekil sunucunun gerçek IP'yi koyduğu başlık. Render'da `True-Client-IP`. Boşken hiçbir başlığa güvenilmez |
| `DEMO_MODE` | `0` | `1` ise örnek yarış ve "Demo ile dene" düğmesi |

## Proje yapısı

```
app/
  main.py        uygulama, güvenlik başlıkları, yönlendiriciler
  config.py      ayarlar
  db.py          bağlantı, tablo şeması, transaction
  security.py    parola, oturum, deneme sınırı
  market.py      fiyat simülatörü
  demo.py        demo yarışı ve misafir hesapları
  trading.py     al/sat kuralları, portföy ve sıralama hesapları
  deps.py        ortak kontroller (giriş, üyelik, CSRF)
  routes/        auth, clubs, stocks uç noktaları
static/          index.html, app.js, style.css
tests/           pytest + Playwright testleri
scripts/         ekran görüntüsü betiği
render.yaml      Render yayın ayarları
```

Kodun nasıl çalıştığı ve alınan kararların nedenleri [OGRENME_REHBERI.md](OGRENME_REHBERI.md) dosyasında.

> Bu bir eğitim projesidir. Şirketler ve fiyatlar hayalidir, gerçek para kullanılmaz ve yatırım tavsiyesi değildir.

## Lisans

MIT

## Yayın (Render)

`render.yaml` dosyası ücretsiz bir Render web servisini tanımlar. Ücretsiz planda iki sınır var: servis 15 dakika kullanılmazsa uyur ve ilk açılış yaklaşık bir dakika sürer. Ayrıca disk kalıcı olmadığı için veritabanı her yeniden başlatmada sıfırlanır. Demo modu bu yüzden açık. Kalıcı veri için bir sonraki adım SQLite yerine yönetilen bir PostgreSQL kullanmak.

## Tasarım ve yazı tipleri

Arayüz bilerek "defter" gibi sade tutuldu: açık kâğıt zemin, kutu yerine ince çizgiler, renk sadece anlam taşıyor (yeşil yükseliş, kırmızı düşüş, hardal "sen"). Yazı tipleri projeyle birlikte gelir, dışarıdan yüklenmez:

- Başlıklar ve rakamlar: [Newsreader](https://github.com/productiontype/Newsreader) (SIL Open Font License)
- Metin: [IBM Plex Sans](https://github.com/IBM/plex) (SIL Open Font License)

Lisans dosyaları `static/fonts/` içinde.
