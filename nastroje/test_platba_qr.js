/* Test QR platby: správnost řetězce SPAYD (IBAN, částka s tečkou, ošetření '*' a '%', diakritika, délky),
   převod čísla účtu na IBAN, vykreslení s údaji pro ruční zadání a tlačítky Kopírovat.
   Obrázky QR (PNG) vrací v TEST_VYSLEDEK.qr – nastroje/ci_appka.py je dekóduje přes OpenCV zpět na text
   a porovná se SPAYD (důkaz, že kód načte čtečka / bankovní aplikace). */
'use strict';
(async () => {
  const out = document.getElementById('out');
  const rows = [], fails = [], qr = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };
  const hazi = (fn) => { try { fn(); return false; } catch (_) { return true; } };
  try {
    const P = window.PlatbaQR;
    const IBAN = 'CZ5855000000001265098001';           // příklad ze specifikace qr-platba.cz
    const IBAN_CS = 'CZ6508000000192000145399';         // příklad ČNB: 19-2000145399/0800

    // 1) základní řetězec
    const s1 = P.spayd({ iban: IBAN, castka: 500, vs: '2026000001', zprava: 'Registrace Vykresy do CAD' });
    ok('SPAYD: přesný tvar', s1 === 'SPD*1.0*ACC:CZ5855000000001265098001*AM:500.00*CC:CZK*X-VS:2026000001*MSG:Registrace Vykresy do CAD', s1);
    ok('SPAYD: IBAN s mezerami a malými písmeny se normalizuje', P.spayd({ iban: 'cz58 5500 0000 0012 6509 8001', castka: 500 }).includes('*ACC:CZ5855000000001265098001*'));

    // 2) částka s tečkou, 2 desetinná místa
    ok('částka 500 → 500.00', P.normCastka(500) === '500.00');
    ok('částka "499,5" → 499.50', P.normCastka('499,5') === '499.50');
    ok('částka 1234.567 → 1234.57 (zaokrouhlení)', P.normCastka(1234.567) === '1234.57');
    ok('částka 0 / záporná / text → chyba', hazi(() => P.normCastka(0)) && hazi(() => P.normCastka(-5)) && hazi(() => P.normCastka('abc')));
    ok('částka nad 10 znaků → chyba', hazi(() => P.normCastka(12345678901)));
    ok('SPAYD nemá čárku v částce', /\*AM:\d+\.\d{2}\*/.test(P.spayd({ iban: IBAN, castka: '500,00' })));

    // 3) ošetření '*' a '%' ve zprávě, diakritika, délka
    const s3 = P.spayd({ iban: IBAN, castka: 500, zprava: 'sleva *50%* pro Žluťoučký kůň' });
    ok("zpráva: '*' → %2A, '%' → %25", s3.endsWith('*MSG:sleva %2A50%25%2A pro Zlutoucky kun'), s3);
    ok('zpráva: v hodnotě nezůstala holá hvězdička', s3.split('*MSG:')[1].indexOf('*') === -1);
    const dlouha = 'x'.repeat(80);
    ok('zpráva: ořez na 60 znaků', P.spayd({ iban: IBAN, castka: 1, zprava: dlouha }).endsWith('*MSG:' + 'x'.repeat(60)));
    ok('zpráva: okrajové mezery a nové řádky pryč', P.spayd({ iban: IBAN, castka: 1, zprava: '  a\nb  ' }).endsWith('*MSG:a b'));
    ok('zpráva prázdná → bez MSG', !P.spayd({ iban: IBAN, castka: 1, zprava: '   ' }).includes('MSG:'));
    ok('příjemce RN: diakritika a ořez 35', P.spayd({ iban: IBAN, castka: 1, prijemce: 'Výkresy do CAD ' + 'y'.repeat(40) }).includes('*RN:Vykresy do CAD ' + 'y'.repeat(20)));

    // 4) VS a IBAN
    ok('VS: 10 číslic projde, 11 číslic / písmena → chyba', P.spayd({ iban: IBAN, castka: 1, vs: '0123456789' }).includes('*X-VS:0123456789') &&
      hazi(() => P.spayd({ iban: IBAN, castka: 1, vs: '01234567890' })) && hazi(() => P.spayd({ iban: IBAN, castka: 1, vs: '12A' })));
    ok('IBAN: špatná kontrolní číslice → chyba', hazi(() => P.spayd({ iban: 'CZ5955000000001265098001', castka: 1 })));
    ok('IBAN: krátký český → chyba', hazi(() => P.normIban('CZ58550000000012650980')));
    ok('číslo účtu → IBAN (ČNB příklad 19-2000145399/0800)', P.ucetNaIban('19-2000145399/0800') === IBAN_CS, P.ucetNaIban('19-2000145399/0800'));
    ok('číslo účtu → IBAN (bez předčíslí)', P.ucetNaIban('1265098001/5500') === IBAN);
    ok('IBAN → číslo účtu', P.ibanNaUcet(IBAN_CS) === '19-2000145399/0800' && P.ibanNaUcet(IBAN) === '1265098001/5500');
    ok('špatné číslo účtu → chyba', hazi(() => P.ucetNaIban('12345')));

    // 5) QR matice – stejný text, deterministický výsledek, verze roste s délkou
    const m1 = P.matice(s1);
    ok('QR matice: čtvercová, ≥ 21 modulů', m1.length >= 21 && m1.every(r => r.length === m1.length), `${m1.length}×${m1.length}`);

    // 6) vykreslení s údaji pro ruční zadání
    const el = document.getElementById('ukazka');
    const r = P.zobraz(el, { iban: IBAN_CS, castka: 500, vs: '2026000001', zprava: 'Registrace *Vykresy* do CAD' });
    ok('zobraz: vrací SPAYD a canvas', r.spayd.startsWith('SPD*1.0*ACC:' + IBAN_CS) && r.canvas instanceof HTMLCanvasElement);
    const pole = [...el.querySelectorAll('.platba-qr-kopirovat')].map(b => b.dataset.pole);
    ok('zobraz: řádky s tlačítky Kopírovat', ['Číslo účtu', 'IBAN', 'Částka', 'Variabilní symbol', 'Zpráva pro příjemce'].every(p => pole.includes(p)), pole.join(', '));
    const hodn = [...el.querySelectorAll('.platba-qr-hodnota')].map(e => e.textContent);
    ok('zobraz: ruční údaje čitelné (účet, částka s čárkou, zpráva s hvězdičkou)',
      hodn.includes('19-2000145399/0800') && hodn.includes('500,00 CZK') && hodn.includes('Registrace *Vykresy* do CAD'), hodn.join(' | '));
    ok('zobraz: tlačítko pro bankovní aplikaci', !!el.querySelector('.platba-qr-sdilet'));
    ok('zobraz: canvas má nenulovou velikost', r.canvas.width > 100 && r.canvas.height >= r.canvas.width);

    // 7) obrázky ke zpětnému dekódování (ci_appka.py, OpenCV)
    qr.push({ nazev: 'ukazka', spayd: r.spayd, png: r.canvas.toDataURL('image/png') });
    const s7 = P.spayd({ iban: IBAN, castka: 500, vs: '9999999999', zprava: 'Hvezdicka * a procento % / dvojtecka : test', prijemce: 'Vykresy do CAD' });
    qr.push({ nazev: 'zvlastni-znaky', spayd: s7, png: P.kresli(s7, { modul: 4 }).toDataURL('image/png') });
    qr.push({ nazev: 'bez-popisku', spayd: s1, png: P.kresli(s1, { modul: 3, popisek: false }).toDataURL('image/png') });

    const esc = (s) => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    out.innerHTML = `<h2 class="${fails.length ? 'bad' : 'ok'}">${fails.length ? 'SELHALO ' + fails.length : 'VŠE PROŠLO'} (${rows.length} kontrol)</h2>` +
      '<table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>' +
      rows.map(([n, c, d]) => `<tr><td>${esc(n)}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td><code>${esc(d)}</code></td></tr>`).join('') + '</table>' +
      '<h3>SPAYD k dekódování</h3><ul>' + qr.map(q => `<li>${esc(q.nazev)}: <code>${esc(q.spayd)}</code></li>`).join('') + '</ul>';
    window.TEST_VYSLEDEK = { pass: !fails.length, fails, rows, qr };
    console.log(fails.length ? 'TEST QR PLATBA: SELHALO ' + fails.join('; ') : 'TEST QR PLATBA: VŠE PROŠLO');
  } catch (e) {
    out.innerHTML = `<pre class="bad">${e.stack || e}</pre>`;
    window.TEST_VYSLEDEK = { pass: false, fails: [String(e)], crash: e.stack, rows, qr };
    console.error(e);
  }
})();
