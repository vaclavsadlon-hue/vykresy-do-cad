/* Test Edge Function overeni-platby (zápis 44) na simulovaných výpisech České spořitelny.
   1) párování (parovani.js → vyhodnot): přesná platba, VS jen v endToEnd, nuly zleva, přeplatek, nedoplatek, bez VS,
      VS ve zprávě, dvakrát, stejná transakce dvakrát, odchozí, INFO, cizí příchozí platba, neznámý VS, měna, zrušená,
      ručně potvrzená
   2) podpis notifikace (overFingerprint): JWT RS512 s vlastním klíčem v obou tvarech payloadu, podvržený obsah,
      cizí klíč, starý timestamp, alg none
   3) zápis (zapis.js → zpracuj) proti simulovanému PostgREST s unikátními klíči: webhook + cron se stejnou transakcí,
      souběh dvou běhů, nic se nezapočte dvakrát; chybějící tabulka platby_kontrola → e-mail jen z webhooku
   Tvar transakcí podle schématu AccountTransaction z developers.erstegroup.com (Premium Accounts API v3). */
import { vyhodnot, zTransakceCs, vsZTransakce, normVs, overFingerprint, b64urlNaBajty } from '../supabase/functions/overeni-platby/parovani.js';
import { zpracuj } from '../supabase/functions/overeni-platby/zapis.js';

const out = document.getElementById('out');
const rows = [], fails = [];
const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };

/* ---------- simulovaná transakce ČS ---------- */
let poradi = 0;
function tx({ castka = 500, mena = 'CZK', smer = 'CRDT', stav = 'BOOK', vs = null, vsJakoE2E = false, vsVnorene = false, zprava = 'Registrace Vykresy do CAD', id = null, platce = 'Novák Jan' } = {}) {
  poradi++;
  const reference = vs == null ? [] : [`VS:${vs}`, 'KS:0308', 'SS:0'];
  return {
    entryReference: id ?? `FC-${4567500000 + poradi}`,
    amount: { value: smer === 'DBIT' ? -castka : castka, currency: mena },
    creditDebitIndicator: smer, status: stav,
    bookingDate: { date: '2026-12-17' }, valueDate: { date: '2026-12-17' },
    bankTransactionCode: { proprietary: { code: 10000405000, issuer: 'Czech Banking Association' } },
    entryDetails: { transactionDetails: {
      references: { accountServicerReference: String(622510833568 + poradi), endToEndIdentification: vs != null && vsJakoE2E ? `VS${vs}/SS0000000000/KS0308` : '' },
      relatedParties: { debtor: { name: platce }, debtorAccount: { identification: { iban: 'CZ6508000000192000145399', other: { identification: '000019-2000145399/0800' } } } },
      remittanceInformation: { unstructured: zprava, structured: vs != null && !vsJakoE2E ? { creditorReferenceInformation: { reference: vsVnorene ? [reference] : reference } } : undefined },
      additionalTransactionInformation: 'Tuzemská příchozí úhrada',
    } },
  };
}

const PLATBY = () => [
  { id: 'p1', vs: '2026000001', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p2', vs: '2026000002', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p3', vs: '0000000501', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p4', vs: '2026000004', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p5', vs: '2026000005', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p6', vs: '2026000006', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p7', vs: '2026000007', castka: 500, mena: 'CZK', stav: 'zruseno', zdroj_overeni: null, bankovni_id: null },
  { id: 'p8', vs: '2026000008', castka: 500, mena: 'CZK', stav: 'zaplaceno', zdroj_overeni: 'rucne', bankovni_id: null },
  { id: 'p9', vs: '2026000009', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
  { id: 'p10', vs: '2026000010', castka: 500, mena: 'CZK', stav: 'ceka', zdroj_overeni: null, bankovni_id: null },
];

try {
  /* ================================================================ 1. párování */
  ok('normVs: nuly zleva, mezery, neplatné', normVs('0000000501') === '501' && normVs(' 2026 000001 ') === '2026000001' && normVs('12A') === '' && normVs('') === '');
  ok('VS ze structured reference', vsZTransakce(tx({ vs: '2026000001' })) === '2026000001');
  ok('VS z vnořeného pole [["VS:…"]] (tvar z ukázky ČS)', vsZTransakce(tx({ vs: '2026000001', vsVnorene: true })) === '2026000001');
  ok('VS jen z endToEndIdentification "VS…/SS…/KS…"', vsZTransakce(tx({ vs: '0250117002', vsJakoE2E: true })) === '250117002');
  const t0 = zTransakceCs(tx({ smer: 'DBIT', castka: 4520.15 }));
  ok('odchozí platba: prichozi=false, částka kladná', t0.prichozi === false && t0.castka === 4520.15);

  const id = (n) => `cs:${n}`;
  const davka = [
    ['přesně 500 Kč, VS v poli VS', tx({ vs: '2026000001', id: 'A1' }), 'zaplaceno', '', 'p1'],
    ['VS jen v endToEnd', tx({ vs: '2026000002', vsJakoE2E: true, id: 'A2' }), 'zaplaceno', '', 'p2'],
    ['VS bez nul zleva (uložen 0000000501)', tx({ vs: '501', id: 'A3' }), 'zaplaceno', '', 'p3'],
    ['přeplatek 600 Kč → zaplaceno + kontrola', tx({ vs: '2026000004', castka: 600, id: 'A4' }), 'zaplaceno', 'preplatek', 'p4'],
    ['nedoplatek 300 Kč → kontrola, nezaplaceno', tx({ vs: '2026000005', castka: 300, id: 'A5' }), 'kontrola', 'nedoplatek', 'p5'],
    ['bez VS, 500 Kč → kontrola', tx({ zprava: 'za appku', id: 'A6' }), 'kontrola', 'chybi_vs', null],
    ['bez VS, VS napsaný ve zprávě → zaplaceno + kontrola', tx({ zprava: 'VS 2026000006 registrace', id: 'A7' }), 'zaplaceno', 'vs_ve_zprave', 'p6'],
    ['tentýž VS podruhé (jiná transakce) → kontrola dvakrát', tx({ vs: '2026000001', id: 'A8' }), 'kontrola', 'zaplaceno_dvakrat', 'p1'],
    ['stejná transakce v dávce podruhé → duplicitní', tx({ vs: '2026000001', id: 'A1' }), 'duplicitni', 'uz_zpracovano', null],
    ['už zpracovaná dřív (bankovni_id v DB) → duplicitní', tx({ vs: '2026000009', id: 'STARA' }), 'duplicitni', 'uz_zpracovano', null],
    ['odchozí platba → ignorovat', tx({ vs: '2026000009', smer: 'DBIT', id: 'A10' }), 'ignorovat', 'neni_prichozi', null],
    ['INFO (neúspěšná) → ignorovat', tx({ vs: '2026000009', stav: 'INFO', id: 'A11' }), 'ignorovat', 'neni_prichozi', null],
    ['cizí příchozí (výplata 35 000, bez VS) → ignorovat', tx({ castka: 35000, zprava: 'mzda 11/2026', id: 'A12' }), 'ignorovat', 'bez_vs', null],
    ['cizí příchozí s cizím VS → ignorovat', tx({ castka: 1290, vs: '7788', zprava: 'vraceni preplatku', id: 'A13' }), 'ignorovat', 'cizi_vs', null],
    ['neznámý VS, 500 Kč → kontrola', tx({ vs: '2026999999', id: 'A14' }), 'kontrola', 'neznamy_vs', null],
    ['jiná měna (EUR) → kontrola', tx({ vs: '2026000009', mena: 'EUR', castka: 20, id: 'A15' }), 'kontrola', 'jina_mena', 'p9'],
    ['zrušená platba zaplacena → kontrola', tx({ vs: '2026000007', id: 'A16' }), 'kontrola', 'platba_zrusena', 'p7'],
    ['ručně potvrzená, pak přijde z banky → kontrola', tx({ vs: '2026000008', id: 'A17' }), 'kontrola', 'uz_potvrzeno_rucne', 'p8'],
    ['haléře: 500.004 se bere jako 500.00', tx({ vs: '2026000010', castka: 500.004, id: 'A18' }), 'zaplaceno', '', 'p10'],
  ];
  const vysl = vyhodnot(davka.map(d => zTransakceCs(d[1])), PLATBY(), [id('STARA')], { cena: 500 });
  davka.forEach(([nazev, , akce, duvod, platba], i) => {
    const r = vysl[i];
    ok(`párování: ${nazev}`, r.akce === akce && r.duvod === duvod && r.platba_id === platba, `${r.akce}/${r.duvod}/${r.platba_id}`);
  });
  ok('párování: každé bankovni_id zaplaceno nejvýš jednou', new Set(vysl.filter(r => r.akce === 'zaplaceno').map(r => r.t.bankovni_id)).size === vysl.filter(r => r.akce === 'zaplaceno').length);
  ok('párování: každá platba zaplacena nejvýš jednou', new Set(vysl.filter(r => r.akce === 'zaplaceno').map(r => r.platba_id)).size === vysl.filter(r => r.akce === 'zaplaceno').length);

  /* ================================================================ 2. podpis notifikace */
  const b64url = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const txt = (o) => b64url(new TextEncoder().encode(JSON.stringify(o)));
  const par = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-512' }, true, ['sign', 'verify']);
  const cizi = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-512' }, true, ['sign', 'verify']);
  const jwk = await crypto.subtle.exportKey('jwk', par.publicKey);
  const JWKS = { keys: [{ kty: 'RSA', kid: 'cs-1', use: 'sig', n: jwk.n, e: jwk.e }] };
  const podepis = async (payload, klic = par.privateKey, hlav = { alg: 'RS512' }) => {
    const hp = txt(hlav) + '.' + txt(payload);
    const sig = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', klic, new TextEncoder().encode(hp));
    return hp + '.' + b64url(sig);
  };
  const ted = Math.floor(Date.now() / 1000);
  const txN = tx({ vs: '2026000001', id: 'N1' });
  const telo1 = { notificationBody: { accountId: 'D2C8C1DC', notificationId: 'n-1', transaction: txN }, nonce: 'x1', timestamp: String(ted) };
  const r1 = await overFingerprint(await podepis(telo1), JWKS);
  ok('podpis: platný JWT (tvar {accountId, transaction})', r1.transakce.entryReference === 'N1' && r1.accountId === 'D2C8C1DC');
  const r2 = await overFingerprint(await podepis({ notificationBody: txN, nonce: 'x2', timestamp: String(ted - 3600) }), JWKS);
  ok('podpis: platný JWT (transakce přímo v notificationBody), 1 h starý', r2.transakce.entryReference === 'N1');
  const zamitne = async (jwt, o) => { try { await overFingerprint(jwt, JWKS, o); return false; } catch (_) { return true; } };
  const platny = await podepis(telo1);
  const [h, , s] = platny.split('.');
  const podvrh = h + '.' + txt({ ...telo1, notificationBody: { ...telo1.notificationBody, transaction: { ...txN, amount: { value: 50000, currency: 'CZK' } } } }) + '.' + s;
  ok('podpis: podvržený obsah se starým podpisem → odmítnuto', await zamitne(podvrh));
  ok('podpis: podepsáno cizím klíčem → odmítnuto', await zamitne(await podepis(telo1, cizi.privateKey)));
  ok('podpis: 6 h starý timestamp → odmítnuto', await zamitne(await podepis({ ...telo1, timestamp: String(ted - 6 * 3600) })));
  ok('podpis: timestamp v budoucnosti → odmítnuto', await zamitne(await podepis({ ...telo1, timestamp: String(ted + 3600) })));
  ok('podpis: alg none → odmítnuto', await zamitne(txt({ alg: 'none' }) + '.' + txt(telo1) + '.'));
  ok('podpis: nesmysl → odmítnuto', await zamitne('abc'));
  ok('b64url dekódování', new TextDecoder().decode(b64urlNaBajty(txt({ a: 'ž' }))) === '{"a":"ž"}');

  /* ================================================================ 3. zápis proti simulovanému PostgREST */
  function falesnaDb({ bezKontroly = false } = {}) {
    const tab = { platby: PLATBY(), platby_kontrola: [] };
    const volani = [];
    const filtr = (rows, q) => rows.filter(r => [...q].every(([k, v]) => {
      if (['select', 'on_conflict'].includes(k)) return true;
      if (v.startsWith('eq.')) return String(r[k]) === decodeURIComponent(v.slice(3));
      if (v === 'is.null') return r[k] == null;
      if (v.startsWith('in.(')) return v.slice(4, -1).split(',').map(x => x.replace(/^"|"$/g, '')).includes(String(r[k]));
      throw new Error('filtr ' + k + '=' + v);
    }));
    const odp = (status, data) => ({ ok: status < 300, status, data, text: JSON.stringify(data) });
    const db = async (cesta, init = {}) => {
      const [jmeno, qs] = cesta.split('?');
      const q = new URLSearchParams(qs);
      const m = init.method || 'GET';
      volani.push(m + ' ' + jmeno);
      if (jmeno === 'platby_kontrola' && bezKontroly) return odp(404, { code: 'PGRST205', message: 'relation does not exist' });
      const rows = tab[jmeno];
      if (m === 'GET') return odp(200, filtr(rows, q).map(r => ({ ...r })));
      if (m === 'PATCH') {
        const zmena = JSON.parse(init.body);
        const cil = filtr(rows, q);
        // jako Postgres: UPDATE 0 řádků nic neporuší; unikátní bankovni_id se hlídá jen u měněných řádků
        if (cil.length && zmena.bankovni_id && rows.some(r => r.bankovni_id === zmena.bankovni_id && !cil.includes(r))) return odp(409, { code: '23505' });
        cil.forEach(r => Object.assign(r, zmena));
        return odp(200, cil.map(r => ({ ...r })));
      }
      if (m === 'POST') {
        const radek = JSON.parse(init.body);
        if (rows.some(r => r.bankovni_id === radek.bankovni_id && r.duvod === radek.duvod)) return odp(201, []);
        rows.push({ id: 'k' + rows.length, ...radek });
        return odp(201, [radek]);
      }
      throw new Error('metoda ' + m);
    };
    return { db, tab, volani };
  }

  {
    const F = falesnaDb();
    const maily = [];
    const o = { db: F.db, mail: async (r) => { maily.push(r); }, cena: 500, ted: () => '2026-12-17T10:00:00Z' };
    // webhook: jedna notifikace
    const w = await zpracuj([tx({ vs: '2026000001', id: 'W1' })], o);
    const p1 = F.tab.platby.find(p => p.id === 'p1');
    ok('zápis: webhook nastaví stav, zaplaceno_at, zdroj_overeni=banka, bankovni_id', w.vysledky[0].akce === 'zaplaceno' &&
      p1.stav === 'zaplaceno' && p1.zaplaceno_at === '2026-12-17T10:00:00Z' && p1.zdroj_overeni === 'banka' && p1.bankovni_id === 'cs:W1', JSON.stringify(p1));
    // stejná notifikace znovu (ČS ji zopakuje) a cron se stejnou transakcí
    const w2 = await zpracuj([tx({ vs: '2026000001', id: 'W1' })], o);
    const c = await zpracuj([tx({ vs: '2026000001', id: 'W1' }), tx({ vs: '2026000002', id: 'C2' }), tx({ vs: '2026000005', castka: 300, id: 'C5' }), tx({ castka: 35000, zprava: 'mzda', id: 'C9' })], { ...o, zCronu: true });
    ok('zápis: opakovaná notifikace → duplicitní, nic nezměněno', w2.vysledky.length === 1 && w2.vysledky[0].akce === 'duplicitni' && p1.bankovni_id === 'cs:W1');
    ok('zápis: cron dopáruje chybějící a starou přeskočí', c.vysledky.map(v => v.akce + ':' + v.bankovni_id).join(',') === 'duplicitni:cs:W1,zaplaceno:cs:C2,kontrola:cs:C5', JSON.stringify(c.vysledky));
    ok('zápis: nedoplatek v platby_kontrola + e-mail správci', F.tab.platby_kontrola.some(k => k.bankovni_id === 'cs:C5' && k.duvod === 'nedoplatek' && k.platba_id === 'p5') && maily.some(m => m.bankovni_id === 'cs:C5'));
    ok('zápis: cizí příchozí platba se nikam nezapíše', !F.tab.platby_kontrola.some(k => k.bankovni_id === 'cs:C9') && !maily.some(m => m.bankovni_id === 'cs:C9'));
    const c2 = await zpracuj([tx({ vs: '2026000005', castka: 300, id: 'C5' })], { ...o, zCronu: true });
    ok('zápis: stejný nedoplatek v dalším běhu cronu → bez nového řádku i e-mailu', c2.vysledky[0].akce === 'duplicitni' && F.tab.platby_kontrola.filter(k => k.bankovni_id === 'cs:C5').length === 1 && maily.filter(m => m.bankovni_id === 'cs:C5').length === 1);
    // přeplatek: zaplaceno + kontrola
    await zpracuj([tx({ vs: '2026000004', castka: 650, id: 'P4' })], o);
    ok('zápis: přeplatek → zaplaceno a řádek ke kontrole', F.tab.platby.find(p => p.id === 'p4').stav === 'zaplaceno' && F.tab.platby_kontrola.some(k => k.bankovni_id === 'cs:P4' && k.duvod === 'preplatek'));
    // platba dvakrát (jiná transakce, stejný VS)
    const d = await zpracuj([tx({ vs: '2026000001', id: 'W1b' })], o);
    ok('zápis: druhá platba se stejným VS → kontrola, první zůstane', d.vysledky[0].duvod === 'zaplaceno_dvakrat' && p1.bankovni_id === 'cs:W1');
  }
  {
    // souběh: webhook a cron načtou stav současně (oba vidí 'ceka'); podmíněný PATCH pustí jen jednoho
    const F = falesnaDb();
    const o = { db: F.db, cena: 500 };
    const [a, b] = await Promise.all([zpracuj([tx({ vs: '2026000002', id: 'S1' })], o), zpracuj([tx({ vs: '2026000002', id: 'S1' })], { ...o, zCronu: true })]);
    const zapl = [a, b].flatMap(x => x.vysledky).filter(v => v.akce === 'zaplaceno').length;
    ok('zápis: souběh webhook + cron se stejnou transakcí → zaplaceno jednou', zapl === 1, JSON.stringify([a.vysledky, b.vysledky]));
    const [e, f] = await Promise.all([zpracuj([tx({ vs: '2026000006', id: 'S2' })], o), zpracuj([tx({ vs: '2026000006', id: 'S3' })], o)]);
    const r = [e, f].flatMap(x => x.vysledky);
    ok('zápis: souběh dvou různých plateb na stejný VS → jedna zaplacena, druhá ke kontrole', r.filter(v => v.akce === 'zaplaceno').length === 1 &&
      r.some(v => v.akce === 'kontrola' && v.duvod === 'platba_mezitim_zmenena'), JSON.stringify(r));
  }
  {
    // tabulka platby_kontrola zatím neexistuje
    const F = falesnaDb({ bezKontroly: true });
    const maily = [];
    const o = { db: F.db, mail: async (r) => { maily.push(r); }, cena: 500 };
    const w = await zpracuj([tx({ vs: '2026999999', id: 'X1' }), tx({ vs: '2026000001', id: 'X2' })], o);
    await zpracuj([tx({ vs: '2026999999', id: 'X1' })], { ...o, zCronu: true });
    ok('bez platby_kontrola: zaplacení funguje, neznámý VS → e-mail z webhooku, cron e-mail neopakuje',
      w.vysledky.some(v => v.akce === 'zaplaceno' && v.bankovni_id === 'cs:X2') && maily.length === 1, `maily ${maily.length}`);
  }

  const esc = (s) => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  out.innerHTML = `<h2 class="${fails.length ? 'bad' : 'ok'}">${fails.length ? 'SELHALO ' + fails.length : 'VŠE PROŠLO'} (${rows.length} kontrol)</h2>` +
    '<table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>' +
    rows.map(([n, c, d]) => `<tr><td>${esc(n)}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td><code>${esc(d)}</code></td></tr>`).join('') + '</table>';
  window.TEST_VYSLEDEK = { pass: !fails.length, fails, rows };
  console.log(fails.length ? 'TEST OVĚŘENÍ PLATEB: SELHALO ' + fails.join('; ') : 'TEST OVĚŘENÍ PLATEB: VŠE PROŠLO');
} catch (e) {
  out.innerHTML = `<pre class="bad">${e.stack || e}</pre>`;
  window.TEST_VYSLEDEK = { pass: false, fails: [String(e)], crash: e.stack, rows };
  console.error(e);
}
