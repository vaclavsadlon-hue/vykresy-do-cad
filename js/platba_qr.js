/* Platba QR kódem – česká „QR Platba“ (formát SPAYD, https://qr-platba.cz/pro-vyvojare/specifikace-formatu/).
   QR kód se kreslí bez externí služby přibalenou knihovnou js/lib/qrcode-generator.js (MIT, Kazuhiko Arase).

   Použití:
     PlatbaQR.zobraz(el, { iban, castka, vs, zprava, prijemce })  → { spayd, canvas }
     PlatbaQR.spayd({ iban, castka, vs, zprava, prijemce })          → 'SPD*1.0*ACC:…*AM:500.00*CC:CZK*X-VS:…*MSG:…'
     PlatbaQR.ucetNaIban('123-4567890/0800')                          → 'CZ…'  (pro ruční údaje / ACC)
   Číslo účtu se do modulu předává zvenku (z konfigurace), v repu ani v kódu není. */
'use strict';
(function (glob) {
  const MAX = { MSG: 60, RN: 35, VS: 10, AM: 10 };

  /** odstraní diakritiku (SPAYD připouští jen ISO-8859-1, banky nejspolehlivěji čtou ASCII) */
  const bezDiakritiky = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '');

  /** hodnota pole SPAYD: jen tisknutelné ASCII, bez okrajových mezer, '%' → %25 a '*' → %2A (spec. dovoluje URL kódování),
      ořez na max. délku tak, aby se nerozdělila sekvence %xx */
  function hodnota(s, max) {
    let t = bezDiakritiky(s).replace(/[\r\n\t]+/g, ' ').replace(/[^\x20-\x7e]/g, '').trim();
    t = t.slice(0, max).trim();                                   // délka se počítá v původních znacích
    return t.replace(/%/g, '%25').replace(/\*/g, '%2A');
  }

  /** IBAN bez mezer, velkými písmeny, s kontrolou mod 97; vyhodí chybu, když nesedí */
  function normIban(iban) {
    const t = String(iban ?? '').replace(/\s+/g, '').toUpperCase();
    if (!/^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$/.test(t)) throw new Error('Neplatný IBAN');
    if (t.startsWith('CZ') && t.length !== 24) throw new Error('Český IBAN má 24 znaků');
    const r = t.slice(4) + t.slice(0, 4);
    let m = 0;
    for (const ch of r) {
      const v = /\d/.test(ch) ? ch : String(ch.charCodeAt(0) - 55);
      for (const d of v) m = (m * 10 + Number(d)) % 97;
    }
    if (m !== 1) throw new Error('IBAN nemá správnou kontrolní číslici');
    return t;
  }

  /** české číslo účtu (předčíslí-číslo/kód banky) → IBAN */
  function ucetNaIban(ucet) {
    const m = String(ucet ?? '').replace(/\s+/g, '').match(/^(?:(\d{1,6})-)?(\d{2,10})\/(\d{4})$/);
    if (!m) throw new Error('Číslo účtu musí mít tvar [předčíslí-]číslo/kód banky');
    const bban = m[3] + (m[1] || '').padStart(6, '0') + m[2].padStart(10, '0');
    let mod = 0;
    for (const d of bban + '123500') mod = (mod * 10 + Number(d)) % 97;   // 'CZ' = 12 35, + '00'
    return 'CZ' + String(98 - mod).padStart(2, '0') + bban;
  }

  /** český IBAN → 'předčíslí-číslo/kód' (předčíslí jen když není nulové) */
  function ibanNaUcet(iban) {
    const t = normIban(iban);
    if (!t.startsWith('CZ')) return '';
    const kod = t.slice(4, 8), pred = t.slice(8, 14).replace(/^0+/, ''), cis = t.slice(14).replace(/^0+/, '');
    return (pred ? pred + '-' : '') + cis + '/' + kod;
  }

  /** částka → '500.00' (tečka, 2 desetinná místa); přijme i '500,5' */
  function normCastka(castka) {
    const n = typeof castka === 'number' ? castka : Number(String(castka ?? '').replace(/\s+/g, '').replace(',', '.'));
    if (!Number.isFinite(n) || n <= 0) throw new Error('Částka musí být kladné číslo');
    const t = (Math.round(n * 100) / 100).toFixed(2);
    if (t.length > MAX.AM) throw new Error('Částka je příliš velká');
    return t;
  }

  function normVs(vs) {
    const t = String(vs ?? '').replace(/\s+/g, '');
    if (!t) return '';
    if (!/^\d{1,10}$/.test(t)) throw new Error('Variabilní symbol má 1–10 číslic');
    return t;
  }

  /** SPAYD řetězec pro QR Platbu */
  function spayd({ iban, castka, vs, zprava, prijemce, mena = 'CZK' } = {}) {
    const casti = ['SPD', '1.0', 'ACC:' + normIban(iban), 'AM:' + normCastka(castka), 'CC:' + String(mena).toUpperCase()];
    const v = normVs(vs);
    if (v) casti.push('X-VS:' + v);
    const rn = hodnota(prijemce, MAX.RN);
    if (rn) casti.push('RN:' + rn);
    const msg = hodnota(zprava, MAX.MSG);
    if (msg) casti.push('MSG:' + msg);
    return casti.join('*');
  }

  /** matice QR kódu (true = tmavý modul); úroveň opravy M podle specifikace QR Platby */
  function matice(text) {
    if (typeof glob.qrcode !== 'function') throw new Error('Chybí knihovna js/lib/qrcode-generator.js');
    const qr = glob.qrcode(0, 'M');                 // 0 = nejmenší verze, do které se data vejdou
    qr.addData(text, 'Byte');
    qr.make();
    const n = qr.getModuleCount(), m = [];
    for (let r = 0; r < n; r++) { const radek = []; for (let c = 0; c < n; c++) radek.push(qr.isDark(r, c)); m.push(radek); }
    return m;
  }

  /** nakreslí QR do canvasu: tichá zóna 4 moduly, pod kódem rámeček s nápisem „QR platba“ (grafický manuál QR Platby) */
  function kresli(text, { modul = 6, popisek = true } = {}) {
    const m = matice(text), n = m.length, q = 4;            // q = tichá zóna 4T uvnitř rámečku
    const okraj = popisek ? 2 : 0;                          // vnější okraj za rámečkem (v modulech)
    const strana = (n + 2 * q + 2 * okraj) * modul;
    const cv = document.createElement('canvas');
    cv.width = strana; cv.height = strana + (popisek ? 2 * modul : 0);   // místo pod rámečkem pro spodní půlku nápisu
    const g = cv.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, cv.width, cv.height);
    g.fillStyle = '#000';
    const o = (q + okraj) * modul;
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (m[r][c]) g.fillRect(o + c * modul, o + r * modul, modul, modul);
    if (popisek) {
      const lw = Math.max(1, Math.round(modul / 4));
      const x0 = okraj * modul, y0 = okraj * modul, w = strana - 2 * okraj * modul;
      g.lineWidth = lw; g.strokeStyle = '#000';
      g.strokeRect(x0 + lw / 2, y0 + lw / 2, w - lw, w - lw);
      // nápis „QR platba“ přerušuje spodní hranu rámečku, zarovnaný na levou hranu QR kódu
      g.font = `bold ${Math.round(modul * 3)}px Arial, Helvetica, sans-serif`;
      g.textBaseline = 'middle'; g.textAlign = 'left';
      const ty = y0 + w - lw / 2, tw = g.measureText('QR platba').width;
      g.fillStyle = '#fff'; g.fillRect(o - modul, ty - modul * 2, tw + 2 * modul, modul * 4);
      g.fillStyle = '#000'; g.fillText('QR platba', o, ty);
    }
    return cv;
  }

  async function kopiruj(text, tl) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (_) {
      const ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
      ta.remove();
    }
    if (tl) { const puv = tl.dataset.puv || tl.textContent; tl.dataset.puv = puv; tl.textContent = ok ? 'Zkopírováno' : 'Nejde kopírovat'; setTimeout(() => { tl.textContent = puv; }, 1600); }
    return ok;
  }

  const el = (tag, attrs = {}, ...deti) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (k === 'class') e.className = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v);
    for (const d of deti) e.append(d);
    return e;
  };

  /** sdílení obrázku QR do bankovní aplikace (Web Share API se souborem), jinak stažení PNG */
  async function sdilejObrazek(cv, nazev) {
    const blob = await new Promise((res) => cv.toBlob(res, 'image/png'));
    const soubor = new File([blob], nazev, { type: 'image/png' });
    if (navigator.canShare && navigator.canShare({ files: [soubor] })) {
      try { await navigator.share({ files: [soubor], title: 'QR platba' }); return 'sdileno'; } catch (e) { if (e && e.name === 'AbortError') return 'zruseno'; }
    }
    const a = el('a', { href: URL.createObjectURL(blob), download: nazev });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    return 'stazeno';
  }

  /** vykreslí QR platbu s údaji pro ruční zadání do prvku el; vrátí { spayd, canvas } */
  function zobraz(cil, opt = {}) {
    const s = spayd(opt);
    const iban = normIban(opt.iban), castka = normCastka(opt.castka), vs = normVs(opt.vs);
    const ucet = ibanNaUcet(iban);
    const zprava = hodnota(opt.zprava, MAX.MSG).replace(/%2A/g, '*').replace(/%25/g, '%');
    const cv = kresli(s, { modul: opt.modul || 6 });
    cv.className = 'platba-qr-kod';
    cv.setAttribute('role', 'img');
    cv.setAttribute('aria-label', `QR platba ${castka.replace('.', ',')} Kč`);
    cv.style.maxWidth = '100%'; cv.style.height = 'auto'; cv.style.imageRendering = 'pixelated';

    const radek = (popis, hodn, kopie) => el('div', { class: 'platba-qr-radek' },
      el('span', { class: 'platba-qr-popis' }, popis),
      el('strong', { class: 'platba-qr-hodnota' }, hodn),
      el('button', { type: 'button', class: 'btn platba-qr-kopirovat', 'data-pole': popis, onclick: (e) => kopiruj(kopie ?? hodn, e.currentTarget) }, 'Kopírovat'));

    const castkaCz = castka.replace('.', ',') + ' ' + (opt.mena || 'CZK');
    const udaje = el('div', { class: 'platba-qr-udaje' },
      ...(ucet ? [radek('Číslo účtu', ucet)] : []),
      radek('IBAN', iban.replace(/(.{4})/g, '$1 ').trim(), iban),
      radek('Částka', castkaCz, castka.replace('.', ',')),
      ...(vs ? [radek('Variabilní symbol', vs)] : []),
      ...(zprava ? [radek('Zpráva pro příjemce', zprava)] : []));

    const nazev = `qr-platba${vs ? '-' + vs : ''}.png`;
    const sdilet = el('button', { type: 'button', class: 'btn primary platba-qr-sdilet', onclick: () => sdilejObrazek(cv, nazev) },
      'Otevřít v bankovní aplikaci');
    const napoveda = el('p', { class: 'platba-qr-napoveda' },
      'Na jiném zařízení naskenujte kód v bankovní aplikaci (Platba → QR). Na tomto telefonu klepněte na tlačítko: obrázek se sdílí do bankovní aplikace, ' +
      'nebo se uloží a v aplikaci ho načtete z galerie. Jednotný odkaz, který by platbu otevřel přímo v každé bance, v ČR neexistuje.');

    const obal = el('div', { class: 'platba-qr' }, el('div', { class: 'platba-qr-obrazek' }, cv), udaje, sdilet, napoveda);
    if (!document.getElementById('platba-qr-styl')) {
      const st = el('style', { id: 'platba-qr-styl' });
      st.textContent = `.platba-qr{display:flex;flex-direction:column;gap:12px;max-width:420px}
.platba-qr-obrazek{background:#fff;padding:8px;border-radius:8px;align-self:center}
.platba-qr-obrazek canvas{display:block;width:260px}
.platba-qr-udaje{display:flex;flex-direction:column;gap:6px}
.platba-qr-radek{display:grid;grid-template-columns:1fr auto;grid-template-areas:"p b" "h b";align-items:center;column-gap:8px;padding:6px 0;border-bottom:1px solid rgba(127,127,127,.25)}
.platba-qr-popis{grid-area:p;font-size:.85em;opacity:.75}
.platba-qr-hodnota{grid-area:h;word-break:break-all;font-variant-numeric:tabular-nums}
.platba-qr-kopirovat{grid-area:b;min-height:40px}
.platba-qr-sdilet{min-height:44px}
.platba-qr-napoveda{font-size:.85em;opacity:.8;margin:0}`;
      document.head.appendChild(st);
    }
    cil.replaceChildren(obal);
    return { spayd: s, canvas: cv };
  }

  glob.PlatbaQR = { zobraz, spayd, matice, kresli, ucetNaIban, ibanNaUcet, normIban, normCastka, hodnota, kopiruj };
})(typeof window !== 'undefined' ? window : globalThis);
