'use strict';
/*
 * Borsa Kulübü arayüzü (kütüphanesiz, düz JavaScript).
 *
 * Yapı:
 *  1) Yardımcılar: para biçimi, HTML kaçırma (esc), sunucuya istek (api)
 *  2) Grafik çizen küçük fonksiyonlar (SVG metni üretir)
 *  3) Yönlendirici: adres çubuğundaki #/... kısmına göre ekranı seçer
 *  4) Ekranlar: giriş, kulüpler, portföy, piyasa, hisse, sıralama, geçmiş
 *
 * Güvenlik notu: Kullanıcının yazdığı her metin (kullanıcı adı, kulüp adı)
 * HTML'e konmadan önce esc() ile kaçırılır. Böylece biri adına <script>
 * yazsa bile kod olarak çalışmaz, düz yazı olarak görünür.
 */

const app = document.getElementById('app');
const nav = document.getElementById('nav');
let me = null;          // giriş yapan kullanıcı: { username, clubs: [...] }
let timer = null;       // otomatik yenileme zamanlayıcısı
let currentToken = 0;   // hangi ekranın en son açıldığını takip eder
let settings = null;    // sunucunun açık ayarları: { demo: true/false }

// ================= 1) Yardımcılar =================

const esc = (s) => String(s).replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const trNum = (n, d = 0) =>
  n.toLocaleString('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d });

// Sunucu parayı kuruş olarak gönderir: 1045000 -> "10.450 ₺"
const money = (k) => trNum(k / 100, Math.abs(k) >= 100000 ? 0 : 2) + ' ₺';
const whole = (k) => trNum(Math.round(k / 100)) + ' ₺';  // kuruşsuz, dar kutular için
const price = (k) => trNum(k / 100, 2) + ' ₺';
const signed = (k) => (k > 0 ? '+' : k < 0 ? '−' : '') + money(Math.abs(k));
const pct = (v) => (v >= 0 ? '▲ %' : '▼ %') + trNum(Math.abs(v), Math.abs(v) < 10 ? 2 : 1);
const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'neutral');
const date = (t) => new Date(t * 1000).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' });
const dateTime = (t) => new Date(t * 1000).toLocaleString('tr-TR',
  { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const greeting = () => {
  const h = new Date().getHours();
  return h < 5 ? 'İyi geceler' : h < 12 ? 'Günaydın' : h < 18 ? 'İyi günler' : 'İyi akşamlar';
};
const initials = (name) => name.split(/\s+/).slice(0, 2)
  .map((w) => w[0].toLocaleUpperCase('tr-TR')).join('');

function requestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),
    (b) => b.toString(16).padStart(2, '0')).join('');
}

function toast(text) {
  const el = document.createElement('div');
  el.className = 'toast';
  el.setAttribute('role', 'status');
  el.textContent = text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2500);
}

/** Sunucuya istek atar. Hata olursa Türkçe mesajla Error fırlatır. */
async function api(path, { method = 'GET', body } = {}) {
  // X-Requested-With: sunucunun CSRF kontrolü bu başlığı bekler
  const opts = { method, headers: { 'X-Requested-With': 'fetch' }, credentials: 'same-origin' };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new Error('Sunucuya ulaşılamadı. İnternet bağlantını kontrol et.');
  }
  let data = null;
  try { data = await res.json(); } catch { /* gövde JSON değil */ }

  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    me = null;
    go('#/giris');
    const e = new Error('Oturum kapandı.');
    e.silent = true;
    throw e;
  }
  if (!res.ok) {
    let msg = data && data.detail;
    if (Array.isArray(msg)) msg = 'Girdiğin bilgileri kontrol et.'; // FastAPI doğrulama hatası
    throw new Error(msg || 'Bir şeyler ters gitti. Tekrar dene.');
  }
  return data;
}

function clubId() {
  const saved = Number(localStorage.getItem('kulup'));
  const ids = me.clubs.map((c) => c.id);
  return ids.includes(saved) ? saved : ids[ids.length - 1];
}

/** Ekranı çizer; bu arada kullanıcı başka ekrana geçtiyse hiçbir şey yapmaz. */
function draw(token, html) {
  if (token !== currentToken) return false;
  app.innerHTML = html;
  return true;
}

const $ = (sel, root = app) => root.querySelector(sel);
const $$ = (sel, root = app) => Array.from(root.querySelectorAll(sel));

// ================= 2) Grafikler =================

function yScale(values, h, pad = 8) {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  return (v) => pad + (h - 2 * pad) * (1 - (v - min) / range);
}

function points(values, w, y) {
  const step = w / Math.max(1, values.length - 1);
  return values.map((v, i) => `${(i * step).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
}

/** Altı yarı saydam dolgulu çizgi grafiği. */
function areaChart(values, { w = 320, h = 120, color = '#1D6B45', id = 'g', label = '', cursor = false }) {
  const y = yScale(values, h);
  const pts = points(values, w, y);
  const area = `M${pts.split(' ').join(' L')} L${w},${h} L0,${h}Z`;
  const base = y(values[0]).toFixed(1);
  return `
  <svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="${color}" stop-opacity="0.16"/>
      <stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
    <path d="M0,${base}H${w}" stroke="#C9C2AF" stroke-dasharray="2 4"/>
    <path d="${area}" fill="url(#${id})"/>
    <polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.7" stroke-linejoin="round"/>
    ${cursor ? `<line id="cur-line" x1="0" x2="0" y1="0" y2="${h}" stroke="#8A8574" stroke-dasharray="3 3" visibility="hidden"/>
    <circle id="cur-dot" r="5" fill="#F3EFE6" stroke="${color}" stroke-width="2.5" visibility="hidden"/>` : ''}
  </svg>`;
}

function spark(values, color) {
  const y = yScale(values, 24, 3);
  return `<svg class="spark" viewBox="0 0 54 24" aria-hidden="true">
    <polyline points="${points(values, 54, y)}" fill="none" stroke="${color}" stroke-width="1.5"/></svg>`;
}

const PERSON_COLORS = ['#B97A00', '#2F5D8A', '#6B4E9B', '#2E7D6B', '#B0476A', '#8A6D3B', '#5E6B73'];
const DASHES = ['', '', '8 4', '2 4', '10 3 2 3', '4 3', '1 3'];
const ALLOC_COLORS = ['#1C1B18', '#B97A00', '#2F5D8A', '#2E7D6B', '#B0476A', '#6B4E9B', '#8A6D3B'];

function donut(parts) {
  const C = 2 * Math.PI * 38;
  let offset = 0;
  const total = parts.reduce((s, p) => s + p.value, 0) || 1;
  const arcs = parts.map((p) => {
    const len = (p.value / total) * C;
    const arc = `<circle cx="48" cy="48" r="38" stroke="${p.color}"
      stroke-dasharray="${Math.max(0, len - 2).toFixed(1)} ${C.toFixed(1)}" stroke-dashoffset="${(-offset).toFixed(1)}"/>`;
    offset += len;
    return arc;
  }).join('');
  return `<svg viewBox="0 0 96 96" width="96" height="96" role="img"
    aria-label="Dağılım: ${esc(parts.map((p) => `${p.name} yüzde ${Math.round(p.value * 100 / total)}`).join(', '))}">
    <g transform="rotate(-90 48 48)" fill="none" stroke-width="12">${arcs}</g></svg>`;
}

/** 24 saatlik en düşük–en yüksek aralığında şu anki fiyatın yerini gösterir. */
function rangeBar(low, high, now) {
  const r = Math.min(1, Math.max(0, (now - low) / ((high - low) || 1)));
  const x = (8 + r * 284).toFixed(1);
  return `<svg class="chart" viewBox="0 0 300 20" role="img" aria-label="Fiyat, 24 saatlik aralığın yüzde ${Math.round(r * 100)} seviyesinde">
    <rect x="8" y="8" width="284" height="4" rx="2" fill="#DDD6C4"/>
    <rect x="8" y="8" width="${(r * 284).toFixed(1)}" height="4" rx="0" fill="#1C1B18"/>
    <circle cx="${x}" cy="10" r="6" fill="#F3EFE6" stroke="#1C1B18" stroke-width="2.5"/></svg>`;
}

const swatch = (color) =>
  `<svg class="swatch" viewBox="0 0 10 10" aria-hidden="true"><rect width="10" height="10" rx="3" fill="${color}"/></svg>`;

const ICON = {
  back: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>',
  search: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>',
  brand: '<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="3 17 9 11 13 15 21 7"/><polyline points="15 7 21 7 21 13"/></svg>',
  check: '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#1D6B45" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10"/></svg>',
};

// ================= 3) Yönlendirici =================

const NAV_SCREENS = ['portfoy', 'piyasa', 'siralama', 'gecmis'];

function go(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

async function render() {
  clearInterval(timer);
  timer = null;
  document.querySelector('.backdrop')?.remove();
  const token = ++currentToken;
  const [name = 'portfoy', arg] = location.hash.replace(/^#\/?/, '').split('/');

  if (!me && name !== 'giris') {
    try {
      me = await api('/api/auth/me');
    } catch {
      if (token === currentToken) go('#/giris');
      return;
    }
  }
  if (token !== currentToken) return;
  if (me && name === 'giris') return go('#/portfoy');
  if (me && !me.clubs.length && name !== 'kulup') return go('#/kulup');

  const views = { giris: viewLogin, kulup: viewClubs, portfoy: viewPortfolio, piyasa: viewMarket,
    hisse: viewStock, siralama: viewRace, gecmis: viewHistory };
  const view = views[name] || viewPortfolio;
  const withNav = Boolean(me) && NAV_SCREENS.includes(name);          // telefondaki alt menü
  const sideNav = Boolean(me) && ['hisse', 'kulup', ...NAV_SCREENS].includes(name); // bilgisayardaki yan menü
  nav.hidden = !sideNav;
  nav.classList.toggle('desk-only', sideNav && !withNav);
  app.classList.toggle('no-nav', !withNav);
  document.querySelector('.shell').classList.toggle('with-nav', sideNav);
  if (sideNav) {
    const active = me.clubs.length ? me.clubs.find((c) => c.id === clubId()) : null;
    $('strong', $('#nav-user', nav)).textContent = me.username;
    $('span', $('#nav-user', nav)).textContent = active ? active.name : 'Kulüp seç';
  }
  $$('a', nav).forEach((a) => {
    if (a.dataset.tab === name) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  try {
    await view(token, arg ? decodeURIComponent(arg) : undefined);
  } catch (e) {
    if (!e.silent) {
      draw(token, `<h1>Bir sorun var</h1><p class="error" role="alert">${esc(e.message)}</p>
        <button class="btn" type="button" id="retry">Tekrar dene</button>`);
      $('#retry')?.addEventListener('click', render);
    }
  }
  window.scrollTo(0, 0);
}

window.addEventListener('hashchange', render);
document.addEventListener('DOMContentLoaded', render);

// ================= 4) Ekranlar =================

// ---------- Giriş / Hesap aç ----------
async function viewLogin(token) {
  if (!settings) {
    try { settings = await api('/api/config'); } catch { settings = { demo: false }; }
  }
  let mode = 'login';
  const values = { username: '', password: '', code: '' };

  const paint = () => {
    const signup = mode === 'signup';
    const hero = areaChart([70, 62, 66, 44, 52, 30, 36, 18, 10].map((v) => 100 - v),
      { w: 320, h: 92, color: '#1C1B18', id: 'hero' });
    draw(token, `<div class="auth"><div class="col">
      <div class="row"><span class="logo brand">${ICON.brand}</span><strong class="brand-name">Borsa Kulübü</strong></div>
      <div class="card hero" aria-hidden="true">${hero}<span class="pill up">▲ Canlı fiyatlar</span></div>
      <h1 class="h-hero">Arkadaşlarınla borsada <em>yarış</em></h1>
      <p class="muted">Herkes 100.000 ₺ sanal parayla başlar. Fiyatlar hareket eder, para gerçek değildir.</p>
      <div class="facts">
        <div><strong>100.000 ₺</strong><span>başlangıç parası</span></div>
        <div><strong>7 hisse</strong><span>kurgusal şirketler</span></div>
        <div><strong>1–3 ay</strong><span>yarış süresi</span></div>
      </div></div><div class="col">
      <div class="seg" role="tablist" aria-label="Giriş türü">
        <button type="button" role="tab" data-mode="login" aria-selected="${!signup}">Giriş yap</button>
        <button type="button" role="tab" data-mode="signup" aria-selected="${signup}">Hesap aç</button>
      </div>
      <form id="auth" class="stack" novalidate>
        <div class="field"><label for="u">Kullanıcı adı</label>
          <input class="input" id="u" name="username" autocomplete="username" autocapitalize="none"
            spellcheck="false" maxlength="20" placeholder="örnek: furkan" value="${esc(values.username)}"></div>
        <div class="field"><label for="p">Parola</label>
          <input class="input" id="p" name="password" type="password" maxlength="128"
            autocomplete="${signup ? 'new-password' : 'current-password'}" placeholder="En az 8 karakter"></div>
        ${signup ? `<div class="field"><label for="c">Davet kodu (yoksa boş bırak)</label>
          <input class="input" id="c" name="code" autocapitalize="characters" maxlength="20"
            placeholder="örnek: ABC-123" value="${esc(values.code)}"></div>` : ''}
        <p class="error" id="err" role="alert"></p>
        <button class="btn primary" type="submit">${signup ? 'Hesabı oluştur' : 'Giriş yap'}</button>
      </form>
      ${settings.demo ? `<div class="or"><span>ya da</span></div>
      <button class="btn ghost" type="button" id="demo">Demo ile dene · kayıt gerekmez</button>
      <p class="hint center">Bu bir demo sitesi: veriler zaman zaman sıfırlanır.</p>` : ''}
      <p class="hint center">Gerçek para kullanılmaz. Yatırım tavsiyesi değildir.</p></div></div>`);

    $('#demo')?.addEventListener('click', async (ev) => {
      const btn = ev.currentTarget;
      btn.disabled = true;
      btn.textContent = 'Demo hazırlanıyor…';
      try {
        const res = await api('/api/auth/demo', { method: 'POST' });
        localStorage.setItem('kulup', res.club_id);
        me = await api('/api/auth/me');
        go('#/portfoy');
      } catch (e) {
        $('#err').textContent = e.message;
        btn.disabled = false;
        btn.textContent = 'Demo ile dene · kayıt gerekmez';
      }
    });

    $$('[data-mode]').forEach((b) => b.addEventListener('click', () => {
      values.username = $('#u').value;
      values.code = $('#c')?.value || '';
      mode = b.dataset.mode;
      paint();
    }));

    $('#auth').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const btn = ev.submitter || $('#auth button[type=submit]');
      const err = $('#err');
      err.textContent = '';
      const username = $('#u').value.trim();
      const password = $('#p').value;
      if (username.length < 3) { err.textContent = 'Kullanıcı adı en az 3 karakter olmalı.'; return; }
      if (password.length < 8) { err.textContent = 'Parola en az 8 karakter olmalı.'; return; }
      btn.disabled = true;
      try {
        await api(`/api/auth/${mode === 'signup' ? 'register' : 'login'}`,
          { method: 'POST', body: { username, password } });
        const code = $('#c')?.value.trim();
        if (code) {
          try {
            const joined = await api('/api/clubs/join', { method: 'POST', body: { code } });
            localStorage.setItem('kulup', joined.id);
          } catch (e) {
            toast(`Hesap açıldı ama kulübe katılamadın: ${e.message}`);
          }
        }
        me = await api('/api/auth/me');
        go(me.clubs.length ? '#/portfoy' : '#/kulup');
      } catch (e) {
        err.textContent = e.message;
        btn.disabled = false;
      }
    });
  };
  paint();
}

// ---------- Kulüpler: kur, katıl, değiştir, çıkış ----------
function viewClubs(token) {
  const active = me.clubs.length ? clubId() : null;
  draw(token, `<div class="narrow stack kulup-wrap">
    <div class="between">
      <h1>Kulüpler</h1>
      ${me.clubs.length ? `<a class="link-btn" href="#/portfoy">Portföye dön</a>` : ''}
    </div>
    ${me.clubs.length ? `<div class="list">${me.clubs.map((c) => `
      <button type="button" class="item club-option ${c.id === active ? 'me' : ''}" data-club="${c.id}"
        aria-pressed="${c.id === active}">
        <span class="grow stack"><span class="title">${esc(c.name)}</span>
          <span class="sub">Davet kodu: ${esc(c.invite_code)}</span></span>
        <span class="sub">${c.id === active ? 'Seçili' : 'Seç'}</span>
      </button>`).join('')}</div>`
      : `<p class="muted">Yarışa başlamak için bir kulüp kur ya da arkadaşının davet koduyla katıl.</p>`}

    <form id="create" class="card" novalidate>
      <h2>Yeni kulüp kur</h2>
      <div class="field"><label for="cn">Kulüp adı</label>
        <input class="input" id="cn" maxlength="40" placeholder="örnek: Yazılımcılar"></div>
      <div class="field"><label for="cd">Yarış süresi</label>
        <select class="input select" id="cd">
          <option value="7">1 hafta</option><option value="14">2 hafta</option>
          <option value="30" selected>1 ay</option><option value="60">2 ay</option><option value="90">3 ay</option>
        </select></div>
      <p class="error" role="alert"></p>
      <button class="btn primary" type="submit">Kulübü kur</button>
    </form>

    <form id="join" class="card" novalidate>
      <h2>Davet koduyla katıl</h2>
      <div class="field"><label for="jc">Davet kodu</label>
        <input class="input" id="jc" maxlength="20" autocapitalize="characters" placeholder="örnek: ABC-123"></div>
      <p class="error" role="alert"></p>
      <button class="btn" type="submit">Katıl</button>
    </form>

    <p class="hint center">${esc(me.username)} olarak giriş yaptın.</p>
    <button class="btn ghost" type="button" id="logout">Çıkış yap</button></div>`);

  $$('[data-club]').forEach((b) => b.addEventListener('click', () => {
    localStorage.setItem('kulup', b.dataset.club);
    go('#/portfoy');
  }));

  const submit = (formId, run) => $(formId).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    const err = $('.error', form);
    const btn = $('button[type=submit]', form);
    err.textContent = '';
    btn.disabled = true;
    try {
      const club = await run();
      localStorage.setItem('kulup', club.id);
      me = await api('/api/auth/me');
      go('#/portfoy');
    } catch (e) {
      err.textContent = e.message;
      btn.disabled = false;
    }
  });

  submit('#create', () => {
    const name = $('#cn').value.trim();
    if (name.length < 2) return Promise.reject(new Error('Kulübe en az 2 harfli bir ad ver.'));
    return api('/api/clubs', { method: 'POST', body: { name, days: Number($('#cd').value) } });
  });
  submit('#join', () => {
    const code = $('#jc').value.trim();
    if (!code) return Promise.reject(new Error('Davet kodunu yaz.'));
    return api('/api/clubs/join', { method: 'POST', body: { code } });
  });

  $('#logout').addEventListener('click', async () => {
    try { await api('/api/auth/logout', { method: 'POST' }); } catch { /* yine de çık */ }
    me = null;
    localStorage.removeItem('kulup');
    go('#/giris');
  });
}

// ---------- Portföy ----------
async function viewPortfolio(token) {
  const period = sessionStorage.getItem('donem') || 'Tümü';
  const cid = clubId();
  const [p, race] = await Promise.all([
    api(`/api/clubs/${cid}/portfolio?period=${encodeURIComponent(period)}`),
    api(`/api/clubs/${cid}/leaderboard`),
  ]);
  const values = p.chart.points.map((x) => x.v);
  const periodLabel = { '1H': 'bu hafta', '1A': 'bu ay', '3A': 'son 3 ay', 'Tümü': 'başlangıçtan beri' }[period];
  const alloc = [{ name: 'Nakit', value: p.cash, color: '#B2AB98' },
    ...p.holdings.map((h, i) => ({ name: h.name, value: h.value, color: ALLOC_COLORS[i % ALLOC_COLORS.length] }))];
  const totalForPct = alloc.reduce((s, a) => s + a.value, 0) || 1;
  const chartColor = p.chart.change >= 0 ? '#1C1B18' : '#A8372C';

  // Yarış özeti: ilk üç + (üçte değilsem) ben
  let color = 1;
  race.rows.forEach((r) => { r.color = r.is_me ? 0 : Math.min(color++, PERSON_COLORS.length - 1); });
  const shown = race.rows.slice(0, 3);
  const mine = race.rows.find((r) => r.is_me);
  if (mine && !shown.includes(mine)) shown.push(mine);
  const leader = race.rows[0];
  const gap = mine && leader && mine !== leader ? leader.value - mine.value : 0;
  const c = race.club;
  const elapsed = c.ended ? 1 : Math.min(1, Math.max(0, (Date.now() / 1000 - c.starts_at) / (c.ends_at - c.starts_at)));
  const best = p.holdings.slice().sort((a, b) => b.pnl_pct - a.pnl_pct)[0];

  if (!draw(token, `
    <div class="between">
      <div class="stack"><span class="small muted">${greeting()}, ${esc(me.username)}</span><h1>Portföyüm</h1></div>
      <a class="club-pill" href="#/kulup" aria-label="Kulüp: ${esc(p.club.name)}, ${p.rank}. sıradasın. Kulüpleri yönet">
        <span class="dot"></span><span>${esc(p.club.name)} · ${p.rank}/${p.members}</span></a>
    </div>
    ${p.club.ended ? '<p class="banner">Bu yarış bitti. Sonuçları Sıralama ekranında görebilirsin.</p>' : ''}
    <div class="dash">
      <div class="col">
        <section class="card" aria-label="Toplam değer">
          <span class="eyebrow">Toplam değer</span>
          <div class="big-number">${money(p.total)}</div>
          <div class="row">
            <span class="pill ${tone(p.chart.change)}">${signed(p.chart.change)}${period === 'Tümü' ? ` · ${pct(p.pnl_pct)}` : ''}</span>
            <span class="small muted">${periodLabel}</span>
          </div>
          ${areaChart(values, { w: 320, h: 104, color: chartColor, id: 'pg', label: `Portföy değeri, ${periodLabel}` })}
          <div class="periods" role="group" aria-label="Grafik dönemi">
            ${['1H', '1A', '3A', 'Tümü'].map((k) => `<button type="button" data-period="${k}" aria-pressed="${k === period}">${k}</button>`).join('')}
          </div>
        </section>
        <div class="stat-grid">
          <div class="stat"><span>Nakit</span><strong>${whole(p.cash)}</strong></div>
          <div class="stat"><span>Hisseler</span><strong>${whole(p.holdings_value)}</strong></div>
          <div class="stat"><span>Son 24 saat</span><strong class="${tone(p.today)}">${p.today > 0 ? '▲ ' : p.today < 0 ? '▼ ' : ''}${whole(Math.abs(p.today))}</strong></div>
        </div>
      </div>
      <div class="col">
        <section class="card" aria-label="Yarış durumu">
          <div class="card-head"><h2>Yarış durumu</h2><a href="#/siralama">Tümü →</a></div>
          <div>${shown.map((r) => `
            <div class="mini-row ${r.is_me ? 'me' : ''}">
              <span class="rk num">${r.rank}</span>
              <span class="avatar p${r.color}" aria-hidden="true">${esc(r.username[0].toLocaleUpperCase('tr-TR'))}</span>
              <span class="grow">${r.is_me ? 'Sen' : esc(r.username)}</span>
              <strong class="num">${whole(r.value)}</strong>
            </div>`).join('')}</div>
          <p class="small muted">${gap > 0 ? `Lidere ${whole(gap)} uzaktasın.` : mine && race.rows.length > 1 ? 'Şu an öndesin.' : 'Arkadaşlarını davet et, yarış başlasın.'}</p>
          <div class="progress" aria-hidden="true"><i class="w-${Math.round(elapsed * 10) * 10}"></i></div>
          <span class="small muted">${race.club.ended ? 'Yarış bitti' : `${race.club.days_left} gün kaldı`}</span>
        </section>
        <section class="card" aria-label="Dağılım">
          <div class="card-head"><h2>Dağılım</h2>${best && best.pnl_pct !== 0 ? `<span class="small muted">En iyi: <strong class="${tone(best.pnl)}">${esc(best.symbol)} ${pct(best.pnl_pct)}</strong></span>` : ''}</div>
          <div class="row">
            <div class="donut-wrap">${donut(alloc)}
              <div class="donut-center"><strong>${alloc.length}</strong><span class="small muted">varlık</span></div></div>
            <div class="legend">${alloc.map((a) => `<div>${swatch(a.color)}<span class="name">${esc(a.name)}</span>
              <strong>%${Math.round(a.value * 100 / totalForPct)}</strong></div>`).join('')}</div>
          </div>
        </section>
      </div>
    </div>
    <div class="between"><h2>Hisselerim</h2><a class="link-btn" href="#/piyasa">Hisse bul →</a></div>
    <div class="list two">
      ${p.holdings.length ? p.holdings.map((h) => `
        <a class="item" href="#/hisse/${h.symbol}">
          <span class="logo ${h.symbol}" aria-hidden="true">${initials(h.name)}</span>
          <span class="grow stack"><span class="title">${esc(h.name)}</span>
            <span class="sub">${trNum(h.quantity)} adet · ${h.symbol}</span></span>
          ${spark(h.spark, h.spark[h.spark.length - 1] >= h.spark[0] ? '#1D6B45' : '#A8372C')}
          <span class="right"><strong class="num">${money(h.value)}</strong>
            <span class="small ${tone(h.pnl)}">${pct(h.pnl_pct)}</span></span>
        </a>`).join('')
      : `<div class="card empty">Henüz hissen yok.<br>Piyasa ekranından ilk hisseni alabilirsin.
          <a class="btn primary" href="#/piyasa">Piyasaya git</a></div>`}
    </div>`)) return;

  $$('[data-period]').forEach((b) => b.addEventListener('click', () => {
    sessionStorage.setItem('donem', b.dataset.period);
    render();
  }));
}

// ---------- Piyasa ----------
async function viewMarket(token) {
  let data = await api('/api/stocks');
  let cat = 'Tümü';
  let query = '';
  if (!draw(token, `
    <div class="stack"><h1>Piyasa</h1><span class="small muted" id="asof"></span></div>
    <div class="pulse" id="pulse" aria-label="Piyasa özeti"></div>
    <label class="search">${ICON.search}<span class="sr-only">Hisse ara</span>
      <input id="q" type="search" placeholder="Şirket adı ya da kısaltma" autocomplete="off"></label>
    <div class="chips" role="group" aria-label="Sektör">
      ${['Tümü', 'Teknoloji', 'Enerji', 'Banka'].map((k) => `<button type="button" data-cat="${k}" aria-pressed="${k === cat}">${k}</button>`).join('')}
    </div>
    <div class="between small muted"><span>Şirket</span><span>Fiyat · 24 saat</span></div>
    <div class="list two" id="stocks" aria-live="polite"></div>`)) return;

  const fold = (s) => s.toLocaleLowerCase('tr-TR');
  const paintList = () => {
    $('#asof').textContent = `Son güncelleme: ${new Date(data.as_of * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })} · 30 sn'de bir yenilenir`;
    const up = data.stocks.filter((x) => x.change_pct > 0).length;
    const sorted = data.stocks.slice().sort((a, b) => b.change_pct - a.change_pct);
    const top = sorted[0];
    const low = sorted[sorted.length - 1];
    $('#pulse').innerHTML = `
      <div><span>Yükselen / düşen</span><strong><b class="up">${up}</b> / <b class="down">${data.stocks.length - up}</b></strong></div>
      <div><span>Günün yükseleni</span><strong>${esc(top.symbol)}<small class="${tone(top.change_pct)}">${pct(top.change_pct)}</small></strong></div>
      <div><span>Günün düşeni</span><strong>${esc(low.symbol)}<small class="${tone(low.change_pct)}">${pct(low.change_pct)}</small></strong></div>`;
    const rows = data.stocks.filter((s) => (cat === 'Tümü' || s.sector === cat)
      && (!query || fold(s.name).includes(fold(query)) || fold(s.symbol).includes(fold(query))));
    $('#stocks').innerHTML = rows.length ? rows.map((s) => `
      <a class="item" href="#/hisse/${s.symbol}">
        <span class="logo ${s.symbol}" aria-hidden="true">${initials(s.name)}</span>
        <span class="grow stack"><span class="title">${esc(s.name)}</span><span class="sub">${s.symbol} · ${s.sector}</span></span>
        ${spark(s.spark, s.change_pct >= 0 ? '#1D6B45' : '#A8372C')}
        <span class="right"><strong class="num">${price(s.price)}</strong>
          <span class="pill ${tone(s.change_pct)}">${pct(s.change_pct)}</span></span>
      </a>`).join('') : '<p class="empty">Aramana uygun hisse yok.</p>';
  };
  paintList();

  $('#q').addEventListener('input', (e) => { query = e.target.value.trim(); paintList(); });
  $$('[data-cat]').forEach((b) => b.addEventListener('click', () => {
    cat = b.dataset.cat;
    $$('[data-cat]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    paintList();
  }));
  timer = setInterval(async () => {
    try { data = await api('/api/stocks'); if (token === currentToken) paintList(); } catch { /* sessiz */ }
  }, 30000);
}

// ---------- Hisse detayı ve al/sat ----------
async function viewStock(token, symbol) {
  const cid = clubId();
  let period = sessionStorage.getItem('hdonem') || '1A';
  let side = 'buy';
  let qty = 1;
  let s = await api(`/api/stocks/${encodeURIComponent(symbol)}?period=${period}&club_id=${cid}`);

  const maxQty = () => (side === 'buy'
    ? Math.floor(s.position.cash / s.day.price) : s.position.quantity);

  const paint = () => {
    const vals = s.history.map((h) => h.p);
    const color = s.period_change_pct >= 0 ? '#1D6B45' : '#A8372C';
    const pos = s.position;
    const periodText = { '1G': 'son 24 saat', '1H': 'bu hafta', '1A': 'bu ay', '1Y': 'bu yıl' }[period];
    if (!draw(token, `
      <div class="between">
        <a class="icon-btn" href="#/piyasa" aria-label="Piyasaya dön">${ICON.back}</a>
        <div class="row"><span class="logo sm ${s.symbol}" aria-hidden="true">${initials(s.name)}</span><strong>${s.symbol}</strong></div>
        <span class="icon-btn slot" aria-hidden="true"></span>
      </div>
      <div class="dash"><div class="col">
      <div class="stack">
        <span class="eyebrow">${esc(s.name)} · ${s.sector}</span>
        <div class="row"><span class="big-number">${price(s.day.price)}</span>
          <span class="${tone(s.period_change_pct)} small"><strong>${pct(s.period_change_pct)}</strong> ${periodText}</span></div>
      </div>
      <section class="card">
        <div class="chart-wrap chart-touch" id="chart">
          ${areaChart(vals, { w: 326, h: 130, color, id: 'sg', label: `${s.name} fiyat grafiği, ${periodText}`, cursor: true })}
          <div class="tip" id="tip" hidden></div>
        </div>
        <div class="periods" role="group" aria-label="Grafik dönemi">
          ${['1G', '1H', '1A', '1Y'].map((k) => `<button type="button" data-period="${k}" aria-pressed="${k === period}">${k}</button>`).join('')}
        </div>
      </section>
      <div class="mini-grid" aria-label="Son 24 saat">
        <div><span>24s düşük</span><strong>${trNum(s.day.low / 100, 2)}</strong></div>
        <div><span>24s yüksek</span><strong>${trNum(s.day.high / 100, 2)}</strong></div>
        <div><span>24s önce</span><strong>${trNum(s.day.open / 100, 2)}</strong></div>
        <div><span>24s</span><strong class="${tone(s.day.change_pct)}">${pct(s.day.change_pct)}</strong></div>
      </div>
      <section class="card range-card" aria-label="24 saatlik fiyat aralığı">
        <div class="card-head"><h2>24 saatlik aralık</h2><span class="small muted">şu an ${price(s.day.price)}</span></div>
        ${rangeBar(s.day.low, s.day.high, s.day.price)}
        <div class="between small muted"><span>${price(s.day.low)}</span><span>${price(s.day.high)}</span></div>
      </section>
      </div><div class="col">
      <section class="card" aria-label="Pozisyonun">
      <div class="between small"><span class="muted">Sende: <strong class="num">${trNum(pos.quantity)} adet</strong>${pos.quantity ? ` · ort. ${price(pos.avg_cost)}` : ''}</span>
        ${pos.quantity ? `<strong class="${tone(pos.pnl)}">${signed(pos.pnl)}</strong>` : ''}</div>
      </section>
      ${pos.ended ? '<p class="banner">Yarış bittiği için artık işlem yapılamıyor.</p>' : `
      <section class="card" aria-label="Sipariş">
        <div class="seg trade" role="tablist" aria-label="İşlem türü">
          <button type="button" role="tab" data-side="buy" aria-selected="${side === 'buy'}">Al</button>
          <button type="button" role="tab" data-side="sell" aria-selected="${side === 'sell'}">Sat</button>
        </div>
        <div class="between">
          <label for="qty" class="small">Adet <span class="muted">(en çok ${trNum(maxQty())})</span></label>
          <div class="stepper">
            <button type="button" id="minus" aria-label="Adedi azalt">−</button>
            <input id="qty" type="number" inputmode="numeric" min="1" step="1" value="${qty}">
            <button type="button" id="plus" aria-label="Adedi artır">+</button>
          </div>
        </div>
        <div class="between small muted"><span id="after-label"></span><span id="after" class="num"></span></div>
        <p class="error" id="order-err" role="alert"></p>
      </section>
      <button class="btn ${side}" type="button" id="order"></button>`}
      </div></div>`)) return;

    // Grafikte parmakla/fareyle gezince o anki fiyatı göster
    const chart = $('#chart');
    const svg = $('svg', chart);
    const tip = $('#tip');
    const y = yScale(vals, 130);
    const show = (clientX) => {
      const r = svg.getBoundingClientRect();
      const ratio = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
      const i = Math.round(ratio * (vals.length - 1));
      const x = (i / (vals.length - 1)) * 326;
      ['#cur-line', '#cur-dot'].forEach((id) => $(id, svg).setAttribute('visibility', 'visible'));
      $('#cur-line', svg).setAttribute('x1', x);
      $('#cur-line', svg).setAttribute('x2', x);
      $('#cur-dot', svg).setAttribute('cx', x);
      $('#cur-dot', svg).setAttribute('cy', y(vals[i]));
      tip.hidden = false;
      tip.textContent = `${period === '1G' || period === '1H' ? dateTime(s.history[i].t) : date(s.history[i].t)} · ${price(vals[i])}`;
      tip.style.left = `${Math.min(80, Math.max(20, ratio * 100))}%`;
    };
    chart.addEventListener('pointermove', (e) => show(e.clientX));
    chart.addEventListener('pointerdown', (e) => show(e.clientX));
    chart.addEventListener('pointerleave', () => {
      tip.hidden = true;
      ['#cur-line', '#cur-dot'].forEach((id) => $(id, svg).setAttribute('visibility', 'hidden'));
    });

    $$('[data-period]').forEach((b) => b.addEventListener('click', async () => {
      period = b.dataset.period;
      sessionStorage.setItem('hdonem', period);
      $$('[data-period]').forEach((x) => { x.disabled = true; });
      try {
        s = await api(`/api/stocks/${s.symbol}?period=${period}&club_id=${cid}`);
      } catch (e) { toast(e.message); }
      paint();
    }));

    if (pos.ended) return;
    const input = $('#qty');
    const update = () => {
      const max = maxQty();
      qty = Math.max(0, Math.min(Number.parseInt(input.value, 10) || 0, max));
      const total = qty * s.day.price;
      $('#after-label').textContent = side === 'buy' ? 'İşlemden sonra kalan nakit' : 'İşlemden sonra nakit';
      $('#after').textContent = money(side === 'buy' ? pos.cash - total : pos.cash + total);
      const btn = $('#order');
      btn.disabled = qty < 1;
      btn.textContent = qty < 1
        ? (side === 'buy' ? 'Bu hisse için nakdin yetmiyor' : 'Satacak hissen yok')
        : `${trNum(qty)} adet ${side === 'buy' ? 'al' : 'sat'} · ${money(total)}`;
    };
    if (qty > maxQty()) { qty = Math.max(maxQty() ? 1 : 0, Math.min(qty, maxQty())); input.value = qty; }
    update();
    input.addEventListener('input', update);
    input.addEventListener('change', () => { input.value = qty; update(); });
    $('#minus').addEventListener('click', () => { input.value = Math.max(1, qty - 1); update(); });
    $('#plus').addEventListener('click', () => { input.value = Math.min(maxQty(), qty + 1); update(); });
    $$('[data-side]').forEach((b) => b.addEventListener('click', () => {
      side = b.dataset.side;
      qty = Math.max(1, Math.min(qty, maxQty()));
      paint();
    }));
    $('#order').addEventListener('click', () => openSheet());
  };

  const openSheet = () => {
    const id = requestId(); // bu pencere için tek seferlik sipariş kimliği
    const backdrop = document.createElement('div');
    backdrop.className = 'backdrop';
    const close = () => { backdrop.remove(); document.removeEventListener('keydown', onKey); $('#order')?.focus(); };
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    backdrop.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

    const estimate = qty * s.day.price;
    backdrop.innerHTML = `
      <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title">
        <div class="handle"></div>
        <h2 id="sheet-title">Emin misin?</h2>
        <div class="line"><span class="muted">İşlem</span><span>${side === 'buy' ? 'Alım' : 'Satım'} · ${s.symbol}</span></div>
        <div class="line"><span class="muted">Adet × fiyat</span><span class="num">${trNum(qty)} × ${price(s.day.price)}</span></div>
        <div class="line"><span class="muted">Tahmini toplam</span><strong class="num">${money(estimate)}</strong></div>
        <p class="hint">Fiyat sürekli değişir. İşlem, onayladığın andaki fiyattan yapılır.</p>
        <p class="error" id="sheet-err" role="alert"></p>
        <div class="two">
          <button type="button" class="btn ghost" id="cancel">Vazgeç</button>
          <button type="button" class="btn ${side}" id="confirm">Onayla</button>
        </div>
      </div>`;
    document.body.appendChild(backdrop);
    $('#confirm', backdrop).focus();
    $('#cancel', backdrop).addEventListener('click', close);
    $('#confirm', backdrop).addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      $('#cancel', backdrop).disabled = true;
      try {
        const res = await api(`/api/clubs/${cid}/trades`, {
          method: 'POST', body: { symbol: s.symbol, side, quantity: qty, request_id: id } });
        const t = res.trade;
        $('.sheet', backdrop).innerHTML = `
          <div class="handle"></div>
          <div class="done-icon">${ICON.check}</div>
          <h2 id="sheet-title" class="center">İşlem tamam</h2>
          <p class="center muted">${trNum(t.quantity)} adet ${t.symbol} ${t.side === 'buy' ? 'alındı' : 'satıldı'}.<br>
            Fiyat ${price(t.price)} · Toplam ${money(t.total)}
            ${t.side === 'sell' ? `<br>Bu satıştan: <strong class="${tone(t.realized)}">${signed(t.realized)}</strong>` : ''}</p>
          <p class="center small muted">Kalan nakit: ${money(res.cash)}</p>
          <div class="two">
            <button type="button" class="btn ghost" id="again">Devam et</button>
            <a class="btn primary" href="#/portfoy" id="to-portfolio">Portföye dön</a>
          </div>`;
        $('#again', backdrop).focus();
        $('#again', backdrop).addEventListener('click', async () => {
          backdrop.remove();
          document.removeEventListener('keydown', onKey);
          s = await api(`/api/stocks/${s.symbol}?period=${period}&club_id=${cid}`);
          qty = 1;
          paint();
        });
      } catch (err) {
        $('#sheet-err', backdrop).textContent = err.message;
        $('#cancel', backdrop).disabled = false;
        $('#cancel', backdrop).textContent = 'Kapat';
      }
    });
  };

  paint();
}

// ---------- Sıralama ----------
async function viewRace(token) {
  const d = await api(`/api/clubs/${clubId()}/leaderboard`);
  const rows = d.rows;
  // Herkese sabit bir renk: ben her zaman sarı, diğerleri sırayla
  let next = 1;
  rows.forEach((r) => { r.color = r.is_me ? 0 : Math.min(next++, PERSON_COLORS.length - 1); });

  const avatar = (r, extra = '') =>
    `<span class="avatar p${r.color} ${extra}" aria-hidden="true">${esc(r.username[0].toLocaleUpperCase('tr-TR'))}</span>`;
  const slot = (r, place) => (r ? `
    <div class="${place === 1 ? 'first' : ''}">
      ${avatar(r)}
      <span class="name">${r.is_me ? 'Sen' : esc(r.username)}</span>
      <span class="small muted num">${money(r.value)}</span>
      <div class="block h-${place}">${place}</div>
    </div>` : '<div></div>');

  // Yarış grafiği
  const all = rows.flatMap((r) => r.series).concat([d.club.starting_cash]);
  const y = yScale(all, 140, 10);
  const lines = rows.slice().sort((a, b) => Number(a.is_me) - Number(b.is_me)).map((r) => `
    <polyline points="${points(r.series, 320, y)}" fill="none" stroke="${PERSON_COLORS[r.color]}"
      stroke-width="${r.is_me ? 3 : 1.8}" stroke-linejoin="round" ${DASHES[r.color] ? `stroke-dasharray="${DASHES[r.color]}"` : ''}/>`).join('');
  const baseY = y(d.club.starting_cash).toFixed(1);
  const lead = rows[0];
  const meRow = rows.find((r) => r.is_me);

  if (!draw(token, `
    <div class="between">
      <div class="stack"><h1>Yarış</h1><span class="small muted">${esc(d.club.name)} · ${rows.length} üye</span></div>
      <div class="countdown">${d.club.ended ? '<strong>Bitti</strong><span class="small muted">sonuçlar</span>'
        : `<strong>${d.club.days_left}</strong><span class="small muted">gün kaldı</span>`}</div>
    </div>
    <div class="dash even"><div class="col">
    <div class="podium">${slot(rows[1], 2)}${slot(rows[0], 1)}${slot(rows[2], 3)}</div>
    <section class="card">
      <div class="between"><h2>Yarış grafiği</h2><span class="small muted">${date(d.times[0])} – ${date(d.times[d.times.length - 1])}</span></div>
      <svg class="chart" viewBox="0 0 320 140" role="img"
        aria-label="Üyelerin portföy değeri zaman içinde. Önde: ${esc(lead.username)}. Sen ${meRow.rank}. sıradasın.">
        <path d="M0,${baseY}H320" stroke="#9C9584" stroke-dasharray="4 4"/>
        ${lines}
      </svg>
      <p class="hint">Kesikli yatay çizgi: başlangıç parası (${money(d.club.starting_cash)})</p>
      <div class="race-legend">${rows.map((r) => `<span><svg viewBox="0 0 18 6" aria-hidden="true">
        <line x1="0" y1="3" x2="18" y2="3" stroke="${PERSON_COLORS[r.color]}" stroke-width="${r.is_me ? 3 : 1.8}"
        ${DASHES[r.color] ? `stroke-dasharray="${DASHES[r.color]}"` : ''}/></svg>${r.is_me ? '<strong>Sen</strong>' : esc(r.username)}</span>`).join('')}</div>
    </section>
    </div><div class="col">
    <div class="list">${rows.map((r) => `
      <div class="item ${r.is_me ? 'me' : ''}">
        <strong class="muted num">${r.rank}</strong>${avatar(r)}
        <span class="grow stack"><span class="title">${r.is_me ? 'Sen' : esc(r.username)}</span>
          <span class="sub ${tone(r.pnl)}">${signed(r.pnl)}</span></span>
        <span class="small ${r.moved > 0 ? 'up' : r.moved < 0 ? 'down' : 'muted'}"
          aria-label="${r.moved > 0 ? `${r.moved} sıra yükseldi` : r.moved < 0 ? `${-r.moved} sıra düştü` : 'sıra değişmedi'}">
          ${r.moved > 0 ? `▲ ${r.moved}` : r.moved < 0 ? `▼ ${-r.moved}` : '–'}</span>
        <strong class="num">${money(r.value)}</strong>
      </div>`).join('')}</div>
    ${rows.length < 2 ? '<p class="hint center">Yarış arkadaşlarınla güzel. Davet kodunu paylaş!</p>' : ''}
    <button type="button" class="btn dashed" id="invite">Arkadaş davet et · ${esc(d.club.invite_code)}</button>
    </div></div>`)) return;

  $('#invite').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(d.club.invite_code);
      toast(`Davet kodu kopyalandı: ${d.club.invite_code}`);
    } catch {
      toast(`Davet kodu: ${d.club.invite_code}`);
    }
  });
}

// ---------- Geçmiş ----------
async function viewHistory(token) {
  const d = await api(`/api/clubs/${clubId()}/trades`);
  let filter = 'all';
  if (!draw(token, `
    <h1>Geçmiş</h1>
    <div class="dash side-left"><div class="col">
    <div class="stat-grid history-stats">
      <div class="stat"><span>Satışlardan kâr/zarar</span><strong class="${tone(d.realized_total)}">${signed(d.realized_total)}</strong></div>
      <div class="stat"><span>İşlem sayısı</span><strong>${d.trades.length}</strong></div>
      <div class="stat"><span>Nakit</span><strong>${money(d.cash)}</strong></div>
    </div>
    <div class="seg" role="tablist" aria-label="Filtre">
      <button type="button" role="tab" data-f="all" aria-selected="true">Tümü</button>
      <button type="button" role="tab" data-f="buy" aria-selected="false">Alımlar</button>
      <button type="button" role="tab" data-f="sell" aria-selected="false">Satışlar</button>
    </div>
    </div><div class="col"><div class="list" id="trades"></div></div></div>`)) return;

  const paintList = () => {
    const rows = d.trades.filter((t) => filter === 'all' || t.side === filter);
    const startRow = filter === 'all' ? `
      <div class="item"><span class="logo start" aria-hidden="true">+</span>
        <span class="grow stack"><span class="title">Başlangıç parası</span><span class="sub">${date(d.joined_at)} · kulübe katıldın</span></span>
        <span class="right"><strong class="up num">+${money(d.starting_cash)}</strong></span></div>` : '';
    $('#trades').innerHTML = rows.map((t) => `
      <div class="item">
        <span class="logo ${t.side}" aria-hidden="true">${t.side === 'buy' ? '↓' : '↑'}</span>
        <span class="grow stack"><span class="title">${t.side === 'buy' ? 'Alım' : 'Satım'} · ${esc(t.name)}</span>
          <span class="sub">${dateTime(t.created_at)} · ${trNum(t.quantity)} × ${price(t.price)}</span></span>
        <span class="right"><strong class="num ${t.side === 'sell' ? 'up' : ''}">${t.side === 'buy' ? '−' : '+'}${money(t.total)}</strong>
          ${t.side === 'sell' ? `<span class="small ${tone(t.realized)}">kâr ${signed(t.realized)}</span>` : ''}</span>
      </div>`).join('') + startRow
      || '<p class="empty">Bu filtrede işlem yok.</p>';
  };
  paintList();
  $$('[data-f]').forEach((b) => b.addEventListener('click', () => {
    filter = b.dataset.f;
    $$('[data-f]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
    paintList();
  }));
}
