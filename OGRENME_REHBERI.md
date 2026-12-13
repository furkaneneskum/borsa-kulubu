# Öğrenme Rehberi: Borsa Kulübü

Bu rehberin amacı projeyi **okuyup anlatabilmen**. Sırayla oku. Her bölümün sonunda "Kendine sor" soruları var; cevabını yüksek sesle anlatamıyorsan o bölümün koduna geri dön.

Önerilen okuma sırası: `config.py` → `db.py` → `security.py` → `market.py` → `trading.py` → `deps.py` → `routes/` → `static/app.js` → `tests/`

---

## 1. Büyük resim

```
Telefon / tarayıcı                         Sunucu (FastAPI)                     SQLite
┌─────────────────┐   fetch('/api/...')   ┌──────────────────────┐   SQL    ┌──────────┐
│ index.html      │ ───────────────────▶  │ routes/*.py          │ ───────▶ │ borsa.db │
│ app.js (ekranlar)│ ◀───────────────────  │  ↳ deps.py (kontrol) │ ◀─────── │          │
│ style.css       │      JSON yanıt       │  ↳ trading.py (kural)│          └──────────┘
└─────────────────┘                       │  ↳ market.py (fiyat) │
                                          └──────────────────────┘
```

- **Tek sunucu, iki iş:** `/api/...` ile başlayan adresler JSON döner. Geri kalan her adres `static/` klasöründeki dosyaları verir (`main.py`'nin en son satırı).
- **Tek sayfa uygulaması (SPA):** Tarayıcı `index.html`'i bir kez yükler. Ekranlar arasında geçerken sayfa yenilenmez; `app.js` adres çubuğundaki `#/portfoy`, `#/piyasa` gibi kısmı okuyup doğru ekranı çizer.

**Bir alım isteğinin yolculuğu** (bunu anlatabiliyorsan projenin yarısını anlatabiliyorsun):

1. Kullanıcı "Onayla"ya basar. `app.js` şunu gönderir:
   `POST /api/clubs/3/trades` + `{symbol: "ORNK", side: "buy", quantity: 10, request_id: "..."}`
2. FastAPI `routes/clubs.py` içindeki `create_trade` fonksiyonunu bulur. Çalıştırmadan önce `Depends(...)` ile istenen kontrolleri yapar:
   - `require_fetch`: CSRF başlığı var mı?
   - `current_user`: çerezdeki oturum geçerli mi?
   - `get_membership`: bu kullanıcı 3 numaralı kulübün üyesi mi?
3. `trading.execute_trade` çağrılır. Veritabanı kilitlenir, fiyat **sunucuda** hesaplanır, nakit kontrol edilir, nakit düşülür, hisse eklenir, işlem kaydedilir, kilit bırakılır.
4. JSON yanıt döner, `app.js` "İşlem tamam" penceresini gösterir.

**Kendine sor:** Fiyatı neden tarayıcı göndermiyor? (İpucu: tarayıcıdaki her şey kullanıcı tarafından değiştirilebilir.)

---

## 2. Dosya dosya backend

### `app/config.py`: ayarlar
Değişebilecek her şey burada: veritabanı yolu, çerez ayarları, başlangıç parası, deneme sınırları. Hassas olabilecekler `os.environ.get(...)` ile **ortam değişkeninden** okunur. Bu yüzden kodda hiçbir gizli bilgi yok ve aynı kod hem senin bilgisayarında hem sunucuda farklı ayarlarla çalışabiliyor.

### `app/db.py`: veritabanı

**Tablolar ve ilişkiler:**

```
users ──< sessions          bir kullanıcının birden çok oturumu olabilir (telefon + bilgisayar)
users ──< memberships >── clubs     çoktan çoğa: bir kullanıcı birden çok kulüpte,
                                    bir kulüpte birden çok kullanıcı
memberships ──< holdings    üyeliğin elindeki hisseler (her hisse için bir satır)
memberships ──< trades      üyeliğin yaptığı her işlem
stocks                      hisse listesi
login_attempts              hatalı giriş kayıtları (deneme sınırı için)
```

Önemli kararlar:

| Karar | Neden |
|---|---|
| Para `INTEGER` ve **kuruş** cinsinden | `float` ondalıkları tam tutamaz (`0.1 + 0.2 = 0.30000000000000004`). 220,50 ₺ → `22050` |
| Nakit **üyelikte** (`memberships.cash`), kullanıcıda değil | Aynı kişi iki kulüpte iki ayrı yarış oynuyor, her birinde ayrı parası var |
| `holdings.cost` = toplam ödenen para | Ortalama maliyet = `cost / quantity`. Ortalamayı ayrı saklarsak yuvarlama hataları birikir |
| `CHECK (cash >= 0)` | Kodda hata olsa bile veritabanı eksi bakiyeyi kabul etmez. İkinci savunma hattı |
| `UNIQUE (membership_id, request_id)` | Aynı sipariş iki kez kaydedilemez |
| `COLLATE NOCASE` (username) | "Furkan" ile "furkan" aynı kullanıcı sayılır |
| Zamanlar Unix saniyesi | Karşılaştırması ve fiyat fonksiyonuna vermesi kolay |

**`transaction()` fonksiyonu** projedeki en önemli 10 satırdan biri:

```python
conn.execute("BEGIN IMMEDIATE")   # yazma kilidini HEMEN al
try:
    yield conn                    # içerideki kod çalışır
    conn.execute("COMMIT")        # hepsi başarılıysa kaydet
except BaseException:
    conn.execute("ROLLBACK")      # herhangi bir hata: hiçbir şey olmamış gibi geri al
    raise
```

Neden `IMMEDIATE`? Senaryo: 100.000 ₺'n var, iki sekmeden aynı anda 70.000 ₺'lik alım yapıyorsun. Kilit olmasaydı:

```
İstek A: nakit oku → 100.000 (yeterli)
İstek B: nakit oku → 100.000 (yeterli)     ← A henüz düşmedi!
İstek A: nakit = 30.000
İstek B: nakit = -40.000  ❌
```

`BEGIN IMMEDIATE` ile B, A bitene kadar bekler, sonra 30.000 okur ve reddedilir. Bu senaryonun testi: `test_parallel_buys_cannot_spend_same_money`.

### `app/security.py`: parola, oturum, deneme sınırı

**Parola saklama:**
`hash_password` → `scrypt$16384$8$1$<tuz>$<hash>`
- **Hash** tek yönlüdür: hash'ten parola geri çıkarılamaz. Girişte gelen parola aynı tuzla tekrar hash'lenir ve karşılaştırılır.
- **Tuz (salt)**: her kullanıcıya rastgele 16 bayt. Aynı parolayı seçen iki kişinin hash'i farklı olur, hazır "parola → hash" tabloları işe yaramaz.
- **Neden scrypt, SHA-256 değil?** SHA-256 çok hızlıdır; saldırgan saniyede milyarlarca deneme yapar. scrypt bilerek yavaş ve bellek isteyen bir fonksiyon. Python'un içinde geldiği için ek kütüphane de gerekmedi.
- `hmac.compare_digest`: normal `==` ilk farklı harfte durur, bu süre farkından bilgi sızabilir. Bu fonksiyon her zaman aynı sürede karşılaştırır.
- `DUMMY_HASH`: Olmayan bir kullanıcıyla giriş denendiğinde de scrypt çalıştırılır. Yoksa "kullanıcı yok" yanıtı çok hızlı gelir ve hangi kullanıcı adlarının kayıtlı olduğu anlaşılırdı.

**Oturum:**
1. Girişte `secrets.token_urlsafe(32)` ile tahmin edilemez bir anahtar üretilir.
2. Tarayıcıya **çerez** olarak verilir; veritabanına anahtarın **SHA-256 özeti** yazılır.
3. Her istekte çerezdeki anahtarın özeti alınıp veritabanında aranır.

Çerez ayarları:
- `httponly`: JavaScript bu çereze erişemez. Sitede bir XSS açığı olsa bile oturum çalınamaz.
- `samesite=lax`: Başka bir siteden gönderilen POST isteklerinde çerez gitmez.
- `secure`: Canlıda (HTTPS) açık, sadece şifreli bağlantıda gider.

**Deneme sınırı:** Her hatalı giriş `login_attempts` tablosuna yazılır. Son 15 dakikada aynı "IP + kullanıcı adı" için 5 kayıt varsa doğru parola bile reddedilir (429). Ayrıca IP fark etmeksizin bir kullanıcı adı için 10 sınırı var, böylece IP değiştirerek de sınırsız deneme yapılamaz. Sınır veritabanında tutulduğu için sunucu yeniden başlasa da sıfırlanmaz.

### `app/market.py`: fiyat motoru

Gerçek borsa verisi veren servisler genelde hesap ve API anahtarı istiyor, ücretsiz planların da istek sınırı var. Bu yüzden fiyatları bir formülle üretiyoruz:

```
fiyat(t) = taban_fiyat × e^( dalga₁(t) + dalga₂(t) + dalga₃(t) + gürültü(t) )
```

- **Üç sinüs dalgası:** biri aylarca süren büyük eğilim, biri haftalık, biri saatlik dalgalanma. Genlik, periyot ve faz her hisse için farklı.
- **Gürültü:** Her 15 dakikalık dilime `sha256(hisse, dilim)` ile sabit bir rastgele sayı verilir. İki dilim arası düz çizgiyle birleştirilir ki fiyat zıplamasın.
- **Neden `e^x`?** `e^x` her zaman pozitiftir, fiyat asla sıfırın altına düşmez. Ayrıca dalgalar yüzde gibi çalışır: `e^0.1 ≈ 1.105` → %10,5 yukarı.
- **Neden deterministik?** Aynı an için her zaman aynı fiyat çıkar. Böylece geçmişi saklamaya gerek kalmaz (`history` fonksiyonu sadece formülü farklı zamanlarla çağırır) ve testler her seferinde aynı sonucu verir.

**`PriceProvider` arayüzü (Protocol):** Uygulamanın geri kalanı fiyatın nereden geldiğini bilmez, sadece `market.price(symbol, ts)` ve `market.history(...)` çağırır. Gerçek bir servise geçmek için bu iki metodu yazan yeni bir sınıf yazıp `market = ...` satırını değiştirmek yeter. Buna **bağımlılıkları soyutlama** denir; mülakatta güzel bir konu.

### `app/trading.py`: iş kuralları

**`execute_trade` adım adım:**
1. Girdi kontrolü: hisse var mı, işlem türü doğru mu, adet 1 ile 1.000.000 arasında mı?
2. `transaction` başlar (kilit).
3. Bu `request_id` daha önce işlendiyse **aynı sonucu döndür** (çift tıklama). Buna **idempotency** denir: aynı isteği 1 kez de göndersen 5 kez de göndersen sonuç aynı.
4. Yarış bitti mi?
5. Fiyatı sunucu hesaplar.
6. Alım: nakit yeterli mi → nakit düş → hisseyi ekle (`INSERT ... ON CONFLICT DO UPDATE` = "varsa güncelle, yoksa ekle", yani UPSERT).
   Satım: elde yeterli hisse var mı → satılan kısmın maliyeti → kâr = satış tutarı - maliyet → nakit ekle.
7. İşlemi `trades` tablosuna yaz.

**Ortalama maliyetle kâr hesabı, örnek:**
100 adet ORNK'yi toplam 22.000 ₺'ye aldın (`cost = 2.200.000` kuruş). 40 adedi 240 ₺'den satıyorsun:
- Satılan kısmın maliyeti = `2.200.000 × 40 / 100 = 880.000` kuruş
- Satış tutarı = `24.000 × 40 = 960.000` kuruş
- Kâr = `80.000` kuruş = 800 ₺
- Kalan: 60 adet, cost = `1.320.000` → ortalama hâlâ 220 ₺ ✔

**`value_series`, yani geçmişi yeniden oynatma:**
Portföy grafiği ve yarış grafiği için "5 gün önce portföyüm kaç liraydı?" sorusunun cevabı lazım. Bunu her saat kaydetmek yerine:
- Başlangıç parasından başla
- O ana kadar yapılmış işlemleri sırayla uygula (nakit ve adetleri güncelle)
- O anın fiyatlarıyla çarp

Fiyat fonksiyonu deterministik olduğu için sonuç her zaman tutarlı. `test_replay_matches_current_value` testi, yeniden oynatılarak bulunan değerin veritabanındaki değerle aynı olduğunu kontrol eder.

**`leaderboard`:** Herkesin bugünkü ve 24 saat önceki değerini hesaplar, iki sıralama yapar, aradaki farkla "▲ 1 sıra yükseldi" bilgisini çıkarır.

### `app/demo.py`: demo modu
Canlı sitedeki ücretsiz sunucunun diski kalıcı değil, her yeniden başlatmada veritabanı sıfırlanıyor. Bu dosya o sınırı avantaja çeviriyor:
- `demo_club()`: 20 gün önce başlamış "Demo Yarışı" kulübünü ve 4 örnek oyuncuyu kurar. İşlemleri `execute_trade(..., now=geçmiş_zaman)` ile geçmiş tarihli yapar. Fiyat fonksiyonu deterministik olduğu için o günkü fiyatlar doğru çıkar. Kulübün numarası `app_state` tablosunda saklanır. Yarışın bitmesine 2 günden az kalmışsa yeni bir demo kulübü açılır.
- `create_guest()`: "Demo ile dene" düğmesinin arka yüzü. `misafir_xxxxxx` adlı geçici bir hesap açar, rastgele ve kimsenin bilmediği bir parola koyar, hazır işlemlerle yarışa ekler.
- Örnek oyuncuların adlarında boşluk ve nokta var ("Can D."). Kayıt kuralı bunlara izin vermediği için gerçek bir kullanıcı bu adlarla çakışamaz. Bunun da testi var.
- Kötüye kullanım sınırı: aynı IP'den saatte en fazla 20 demo hesabı.

**Gerçek IP nereden geliyor?** Canlıda istek önce Render'ın vekil sunucusuna gelir, bizim uygulama sadece vekilin IP'sini görür. Vekil, gerçek IP'yi `True-Client-IP` başlığına koyar. Ama kullanıcı da istediği başlığı uydurup gönderebilir. Bu yüzden başlığa sadece `CLIENT_IP_HEADER` ayarı açıkça verilmişse güveniyoruz. `test_client_ip_header_is_only_trusted_when_configured` testi, ayar kapalıyken uydurma IP'nin deneme sınırını atlatamadığını kontrol ediyor.

### `app/deps.py`: ortak kontroller
FastAPI'nin **dependency injection** özelliği: bir fonksiyonu `Depends(...)` ile parametre olarak istediğinde FastAPI onu önce çalıştırır. Hata fırlatırsa uç nokta hiç çalışmaz. Böylece "giriş yapmış mı?" kontrolünü her uç noktaya tekrar yazmıyoruz.

- `require_fetch` (CSRF koruması): Kötü niyetli bir site, senin tarayıcına bizim sitemize form gönderttirebilir; tarayıcı çerezi de ekler. Ama başka bir site isteğe özel başlık (`X-Requested-With`) **ekleyemez**, tarayıcı izin vermez. Değişiklik yapan her istekte bu başlığı şart koşuyoruz. `SameSite=Lax` çerezle birlikte iki kat koruma.
- `get_membership` üye değilse **404** döner, 403 değil. 403 "kulüp var ama giremezsin" demek olurdu; 404 başka kulüplerin varlığını bile ele vermez.

### `app/routes/`: uç noktalar

| Yöntem | Adres | Ne yapar |
|---|---|---|
| POST | `/api/auth/register` | Hesap aç + giriş yap |
| POST | `/api/auth/login` | Giriş |
| POST | `/api/auth/logout` | Çıkış (oturumu veritabanından siler) |
| GET | `/api/auth/me` | Ben kimim, hangi kulüplerdeyim |
| POST | `/api/clubs` | Kulüp kur |
| POST | `/api/clubs/join` | Davet koduyla katıl |
| GET | `/api/clubs/{id}/portfolio?period=1A` | Portföy, grafik, dağılım |
| GET | `/api/clubs/{id}/leaderboard` | Sıralama + yarış grafiği verisi |
| GET | `/api/clubs/{id}/trades` | İşlem geçmişi |
| POST | `/api/clubs/{id}/trades` | Al / sat |
| GET | `/api/stocks` | Hisse listesi |
| GET | `/api/stocks/{symbol}?period=1A&club_id=3` | Hisse detayı + elindeki miktar |

REST mantığı: adresler **isim** (kulüp, işlem), yöntemler **fiil** (GET oku, POST oluştur). Sunucu çalışırken `/api/docs` adresinde hepsini deneyebileceğin otomatik belge var.

**Pydantic modelleri** (`Credentials`, `NewTrade`...): Gelen JSON'u doğrular. `quantity` yerine `"abc"` gelirse kod hiç çalışmadan 422 döner. Modelde olmayan alanlar (ör. birinin eklediği `"price": 1`) yok sayılır.

### `app/main.py`: her şeyi birleştiren dosya
- `lifespan`: sunucu açılırken tabloları oluşturur.
- `security_headers` middleware'i her yanıta başlık ekler:
  - **Content-Security-Policy**: Sayfada sadece kendi sunucumuzdaki JS ve CSS çalışabilir. Birisi bir şekilde sayfaya `<script>` sokmayı başarsa bile tarayıcı onu çalıştırmaz. Bu yüzden HTML'de `style="..."` kullanmadık; renkler CSS sınıflarıyla veriliyor.
  - `X-Frame-Options: DENY`: Site başka bir sitenin içine gömülemez (clickjacking).
  - `Cache-Control: no-store` (API): Kişisel veriler tarayıcı önbelleğinde kalmaz.

---

## 3. Arayüz: `static/app.js`

Dosya dört bölümden oluşuyor:

1. **Yardımcılar**
   - `esc()`: `<`, `>`, `&`, `"`, `'` karakterlerini zararsız hale getirir. Kullanıcı adı `<img onerror=...>` olsa bile ekranda yazı olarak görünür, kod olarak çalışmaz (XSS koruması). **Kullanıcının yazdığı her şey HTML'e `esc()` ile girer.**
   - `money()`, `price()`, `pct()`: kuruşu "93.716 ₺" biçimine çevirir (`toLocaleString('tr-TR')`).
   - `api()`: her isteğe CSRF başlığını ekler, hataları Türkçe mesaja çevirir, 401 gelirse giriş ekranına yönlendirir.

2. **Grafikler**, kütüphane kullanmadan SVG metni üretir:
   - `yScale`: değeri piksele çevirir. En küçük değer alta, en büyük üste: `y = pad + (h - 2·pad) × (1 - (v - min) / (max - min))`. SVG'de y aşağı doğru arttığı için `1 - ...` var.
   - `areaChart`: çizgi + altı yarı saydam dolgu.
   - `donut`: halka grafik. Her dilim aynı çemberin `stroke-dasharray` ile çizilen bir parçası; `dashoffset` ile bir önceki dilimin bittiği yerden başlar.

3. **Yönlendirici** (`render`): `location.hash`'i okur, oturumu kontrol eder, doğru ekran fonksiyonunu çağırır. `currentToken` neden var? Hızlıca iki ekran arasında geçersen eski ekranın geç gelen verisi yeni ekranın üstüne çizilmesin diye. Her `draw()` çağrısı "ben hâlâ en son açılan ekran mıyım?" diye kontrol eder.

4. **Ekranlar:** Her ekran aynı kalıpta:
   ```
   veri = await api(...)      // sunucudan al
   draw(token, `...HTML...`)  // çiz
   $$('[data-...]').forEach(b => b.addEventListener('click', ...))  // düğmeleri bağla
   ```

**Telefon ve bilgisayar aynı kodla nasıl çalışıyor?** Önce telefon için yazıldı: her şey tek sütun, altta menü. `style.css`'in sonunda `@media (min-width: 960px)` bloğu var; ekran 960 pikselden genişse menü `position: fixed` ile sola yapışıp dikey bir yan menüye dönüşüyor ve içerik iki sütuna bölünüyor. Püf noktası `.dash > .col { display: contents; }`: telefonda `col` kutuları "yokmuş gibi" davranır, içindeki kartlar tek sütunda kaynak sırasıyla akar; geniş ekranda `.dash` bir CSS grid olur ve her `col` bir sütun. Böylece HTML'i iki kez yazmak gerekmedi. Hisse ve Kulüpler ekranlarında telefonda alt menü yok ama bilgisayarda yan menü var; bunun için menüye `desk-only` sınıfı ekleniyor. Aralık çubuğu, yarış ilerlemesi gibi yerlerde genişlik JavaScript'ten satır içi stille değil `w-50` gibi sınıflarla veriliyor, çünkü sıkı CSP satır içi stile izin vermiyor.

**Tasarım kararları:** Önce koyu lacivert zemin ve mor vurgu vardı. Bu, birçok sitede aynı görünen hazır bir kalıp olduğu için iki kez sadeleştirdim. Son hali açık gri zemin, beyaz yüzeyler ve tek bir yazı ailesi (Source Sans 3). Süslü başlık yazısı ve yapay "dergi" havası yok; rakamlar `tabular-nums` ile alt alta düzgün hizalanıyor. Kartların kutuları kalktı; bölümler üstte kalın bir çizgiyle, liste satırları ince çizgilerle ayrılıyor. Renk yalnızca anlam taşıyor: yeşil yükseliş, kırmızı düşüş, mavi sensin. Yazı tipi `static/fonts/` içinde ve `@font-face` ile yükleniyor; dışarıdaki bir siteden değil kendi sunucundan geldiği için sıkı CSP (`default-src 'self'`) bozulmuyor. `unicode-range` sayesinde tarayıcı Türkçe harfler (ğ, ş, ı, İ, ₺) için `latin-ext` dosyasını, diğerleri için `latin` dosyasını indiriyor.

**Çift tıklama koruması (arayüz tarafı):** Onay penceresi açılınca `requestId()` bir kez üretilir. "Onayla"ya iki kez basılsa da iki istek aynı kimlikle gider, sunucu ikincisini yeni işlem saymaz. Ayrıca düğme ilk tıklamada `disabled` olur.

**Erişilebilirlik:** Tıklanan her şey gerçek `<button>` ya da `<a>` (klavyeyle de çalışır). İkon düğmelerde `aria-label` var, sekmelerde `aria-selected`, onay penceresinde `role="dialog"` var ve Esc tuşuyla kapanıyor. Dokunma alanları en az 44px. Renklerin hepsi koyu zemin üzerinde okunabilir kontrastta. Yükseliş/düşüş sadece renkle değil, ▲▼ işaretiyle de belli.

---

## 4. Testler

```bash
pytest -v
```

| Dosya | Ne test ediyor |
|---|---|
| `test_security_market.py` | Parola hash'i, tuz, kullanıcı adı kuralları; fiyatların pozitif, deterministik ve yumuşak olması |
| `test_auth.py` | Kayıt/giriş/çıkış, parolanın düz saklanmaması, çerez ayarları, giriş sınırı, CSRF, yetkisiz erişim |
| `test_trading.py` | Al/sat hesapları, fiyatın sunucudan gelmesi, yetersiz bakiye, çift tıklama, **eşzamanlı alım**, yarış bitişi, yabancı kullanıcının kulübü görememesi, sıralama |
| `test_e2e_browser.py` | Gerçek Chromium'da kayıt → kulüp → alım → satım → sıralama → ikinci kullanıcı → çıkış/giriş. Her düğmeye basar, telefon genişliğinde yana kaydırma olmadığını ve JavaScript hatası çıkmadığını kontrol eder |

`conftest.py` içindeki `fixed_prices`, fiyatı sabitler. Böylece "100 adet × 220 ₺ = 22.000 ₺" gibi hesapları elle doğrulayabiliyoruz. Bu tekniğe **mocking** denir.

Tarayıcı testi ilk yazıldığında gerçek bir hata yakaladı: alt menü `hidden` olduğu halde CSS'teki `display: grid` yüzünden görünmeye devam ediyor ve "Çıkış yap" düğmesinin üstünü kapatıyordu. Çözüm `style.css`'in başındaki `[hidden] { display: none !important; }` satırı.

---

## 5. Mülakatta sorulabilecekler

1. *Para neden float değil?* → Bölüm 2, `db.py`
2. *İki istek aynı anda gelirse ne olur?* → `BEGIN IMMEDIATE`, test adı
3. *Kullanıcı butona iki kez basarsa?* → `request_id`, idempotency
4. *Parolaları nasıl saklıyorsun? Neden SHA-256 değil?* → scrypt, tuz, yavaşlık
5. *Biri tarayıcıdan fiyatı değiştirse?* → Fiyat sunucuda hesaplanıyor
6. *CSRF ve XSS nedir, nasıl korundun?* → Özel başlık + SameSite; `esc()` + CSP + HttpOnly
7. *Portföy geçmişini nasıl tutuyorsun?* → Tutmuyorum, yeniden oynatıyorum. Artısı: veri tekrarı yok. Eksisi: üye ve işlem sayısı çok artarsa hesap pahalılaşır; o zaman günlük özet tablosu eklenir.
8. *Gerçek borsa verisine nasıl geçersin?* → `PriceProvider`; ayrıca önbellek gerekir, çünkü dış servislerin istek sınırı var.
9. *Bu proje 10.000 kullanıcıya çıksa neyi değiştirirsin?* → SQLite yerine PostgreSQL, deneme sınırı için Redis, sıralamayı önbelleğe alma.

## 6. Kendin dene (alıştırmalar)

Kolaydan zora:
0. Canlı sitede veriler neden sıfırlanıyor? Kalıcı hale getirmek için ne değişmeli? (İpucu: README, "Yayın")
1. Başlangıç parasını 50.000 ₺ yap. Hangi testler bozuluyor, neden?
2. Yeni bir hisse ekle (`market.py` → `STOCKS`, `style.css` → logo rengi).
3. Hisse ekranına "takip listesine ekle" yıldızı ekle (yeni tablo + 2 uç nokta + test).
4. Kulüp sahibine "kulübü sil" yetkisi ver. Sadece sahip silebilmeli; bunun testini yaz.
5. Ücretsiz bir fiyat servisi için `PriceProvider` sınıfı yaz. Fiyatları 1 dakika önbelleğe al.

Kural hatırlatma: **Anlatamadığın kod, öğrenmediğin koddur.**
