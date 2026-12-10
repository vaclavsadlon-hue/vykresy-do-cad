/* Test historie čtení a sloučení více čtení – bez API.
   1) Sloučení (Shoda): jednotkové kontroly párování, většiny, sporu, pokrytí jen části listu, porovnání verzí.
   2) Měření: simulovaná nezávislá čtení „pravdy“ (nastroje/test_cteni_pravda.json) s chybami, jaké dělá AI
      (špatná číslice / písmeno, vynechání, výmysl, šum souřadnic, falešná nejistota, korelované chyby na
      „těžkých“ místech jako skvrna). Porovnává 1 čtení, 1 + dočtení nejistých, 2 sloučená, 2 + dočtení sporných,
      3 sloučená – chyby, místa ke kontrole a cenu (AI.estimate, A3 300 DPI).
   3) Historie: verze v IndexedDB, porovnání, obnova, sloučení verzí, záznam oprav a exportů (bez cloudu).
   Výsledek: tabulka v nastroje/test_historie.html a window.TEST_VYSLEDEK. */
'use strict';
(async () => {
  const out = document.getElementById('out');
  const rows = [], fails = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, detail]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };
  const meas = [];
  try {
    const raw = await (await fetch('test_cteni_pravda.json', { cache: 'no-store' })).json();
    delete raw._test;
    const truth = AI.toResult(raw);
    const sheet = { w: 420 / 25.4 * 300, h: 297 / 25.4 * 300, dpi: 300 };
    const W = sheet.w, H = sheet.h;
    const clone = (o) => JSON.parse(JSON.stringify(o));

    /* ================================================================ 1. jednotkové kontroly sloučení */
    {
      const dim = (v, x1, y, x2, conf = 'high') => ({ value_text: v, value_mm: null, value_alt_mm: null, x1, y1: y, x2, y2: y, text_x: (x1 + x2) / 2, text_y: y - 20, chain_role: 'detail', note: '', confidence: conf });
      const base = () => AI.toResult({ dimensions: [dim('315', 100, 500, 400), dim('120', 400, 500, 520)], texts: [{ text: 'KUCHYNĚ', x: 1000, y: 1000, category: 'room', confidence: 'high' }] });
      const a = base(), b = base();
      b.dimensions[0].value_text = '345'; b.dimensions[0].x1 += 6;               // spor v kótě
      b.dimensions[1].x1 += 4; b.dimensions[1].x2 -= 4;
      const m2 = Shoda.merge([{ data: a }, { data: b }], W, H);
      const d315 = m2.result.dimensions.find(d => d.value_text === '315' || d.value_text === '345');
      ok('2 čtení: kóta přečtená různě → nízká jistota, poznámka s oběma hodnotami, nečitelné místo, upozornění',
        m2.result.dimensions.length === 2 && d315 && d315.confidence === 'low' && /315/.test(d315.note) && /345/.test(d315.note) &&
        m2.result.unreadable.length === 1 && m2.result.warnings.some(w => /přečtena různě/.test(w)), JSON.stringify(m2.stats.kinds.dimensions));
      const d120 = m2.result.dimensions.find(d => d.value_text === '120');
      ok('2 čtení: shodná kóta → vysoká jistota, souřadnice zprůměrované', d120 && d120.confidence === 'high' && Math.abs(d120.x1 - 402) < 0.01 && Math.abs(d120.x2 - 518) < 0.01, d120 && `${d120.x1}–${d120.x2}`);
      const c = base(); c.dimensions[0].x1 -= 3;
      const m3 = Shoda.merge([{ data: a }, { data: b }, { data: c }], W, H);
      const v3 = m3.result.dimensions.find(d => /3[14]5/.test(d.value_text));
      ok('3 čtení: většina 2:1 rozhodne („315“), střední jistota, bez nečitelného místa', v3 && v3.value_text === '315' && v3.confidence === 'medium' && !m3.result.unreadable.length, v3 && v3.note);
      const d = base(); d.texts = [];
      const m4 = Shoda.merge([{ data: a }, { data: d }], W, H);
      ok('2 čtení: text jen v jednom → zachován, nízká jistota, mezi nejistými místy', m4.result.texts.length === 1 && m4.result.texts[0].confidence === 'low' && m4.stats.uncertain.some(u => u.key === 'texts'));
      // dočtení jen části listu: třetí čtení pokrývá jen oblast kolem sporné kóty
      const p = { data: AI.toResult({ dimensions: [dim('315', 101, 501, 399)] }), cover: [{ x0: 0, y0: 0, x1: 700, y1: 700 }] };
      const m5 = Shoda.merge([{ data: a }, { data: b }, p], W, H);
      const v5 = m5.result.dimensions.find(x => /3[14]5/.test(x.value_text));
      const t5 = m5.result.texts[0];
      ok('dočtení části listu: spor rozhodnut většinou 2:1, mimo dočtenou oblast se nic nemění (text: shoda 2 ze 2)',
        v5 && v5.value_text === '315' && v5.confidence === 'medium' && t5 && t5.confidence === 'high' && m5.stats.conflict === 0, `kóta ${v5 && v5.value_text} ${v5 && v5.confidence}, text ${t5 && t5.confidence}`);
      const t = Shoda.tilesFor(m2.stats.uncertain, sheet, 'auto');
      ok('výřezy k dočtení: sporná kóta (x≈250 px) → 1 výřez z 12', t.tiles.length === 12 && t.focus.length === 1 && t.focus[0] === 0, JSON.stringify(t.focus));
      const pl = AI.plan(sheet, { depth: 'fast', tiles: 'auto', overview: false, skip: t.tiles.map((_, i) => i).filter(i => !t.focus.includes(i)) });
      ok('plán dočtení: 1 požadavek (bez přehledu, bez kontroly), podpis plánu jiný než celé čtení', pl.jobs.length === 1 && pl.jobs[0].ti === 0 &&
        AI.planSig(sheet, { depth: 'fast', tiles: 'auto', overview: false }) !== AI.planSig(sheet, { depth: 'fast', tiles: 'auto' }), `${pl.jobs.length} požadavků`);
      const df = Shoda.diff(a, b, W, H);
      ok('porovnání verzí: 1 změněná kóta (315 → 345), 1 stejná, text beze změny', df.kinds.dimensions.changed.length === 1 && df.kinds.dimensions.changed[0].a === '315' &&
        df.kinds.dimensions.changed[0].b === '345' && df.kinds.dimensions.same === 1 && df.kinds.texts.same === 1, JSON.stringify(df.total));
      const e = base(); e.texts.push({ text: 'OBÝVACÍ POKOJ', x: 2000, y: 1000, category: 'room', confidence: 'high' }); e.dimensions.pop();
      const df2 = Shoda.diff(a, e, W, H);
      ok('porovnání verzí: přidaný text a smazaná kóta', df2.kinds.texts.onlyB.length === 1 && df2.kinds.dimensions.onlyA.length === 1, JSON.stringify(df2.total));
      const self = Shoda.merge([{ data: clone(truth) }, { data: clone(truth) }], W, H);
      const sd = Shoda.diff(truth, self.result, W, H);
      ok('sloučení dvou stejných čtení = původní (žádná změna hodnot, nic navíc ani chybějící)', sd.total.changed === 0 && sd.total.onlyA === 0 && sd.total.onlyB === 0 &&
        self.result.walls.length === truth.walls.length && self.result.hatch_regions.length === truth.hatch_regions.length, JSON.stringify(sd.total) + `, zdi ${self.result.walls.length}/${truth.walls.length}`);
    }

    /* ================================================================ 2. měření na simulovaných čteních */
    function rng(seed) { let s = (seed * 2654435761) >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
    const gauss = (R) => { let u = 0, v = 0; while (!u) u = R(); while (!v) v = R(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); };
    const hash = (s) => { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
    const VK = Shoda.VALUE_KEYS;
    /** P: parametry chyb jednoho čtení */
    const P0 = { omit: 0.06, mis: 0.06, know: 0.4, falseLow: 0.05, halluc: 0.5, sigma: 5, hard: 0.1, hardMis: 0.35, hardSame: 0.6 };
    function misread(key, it, R, det) {
      const r = { ...it };
      const pick = (n) => det ? (hash(JSON.stringify([key, it.x1 || it.x, it.y1 || it.y])) % n) : Math.floor(R() * n);
      if (key === 'dimensions') {
        const s = String(r.value_text), idx = [...s].map((c, i) => /\d/.test(c) ? i : -1).filter(i => i >= 0);
        if (!idx.length) { r.value_text = s + '0'; return r; }
        const i = idx[pick(idx.length)], dgt = +s[i], nd = det ? (dgt + 3) % 10 : (dgt + 1 + Math.floor(R() * 9)) % 10;
        r.value_text = s.slice(0, i) + nd + s.slice(i + 1); r.value_mm = null; return r;
      }
      if (key === 'rooms') { r.area_m2 = r.area_m2 == null ? 1 : Math.round((r.area_m2 + (det ? 1 : 0.5 + R() * 3)) * 100) / 100; return r; }
      if (key === 'openings') { r.kind = r.kind === 'window' ? 'door' : 'window'; return r; }
      const f = key === 'texts' ? 'text' : 'text';
      const s = String(r[f] || 'x'), i = pick(s.length);
      r[f] = s.slice(0, i) + (det ? 'Q' : 'ŠĚŘ'[Math.floor(R() * 3)]) + s.slice(i + 1);
      return r;
    }
    const posOf = (key, it) => Shoda.KINDS[key].pos(it);
    /** jedno nezávislé čtení; cover = jádra výřezů (dočtení) nebo null (celý list) */
    function simRead(seed, P, cover) {
      const R = rng(seed);
      const d = clone(truth);
      const inCover = (p) => !cover || cover.some(c => p[0] >= c.x0 && p[0] < c.x1 && p[1] >= c.y0 && p[1] < c.y1);
      for (const key of VK) {
        const list = [];
        for (const it0 of truth[key]) {
          if (!inCover(posOf(key, it0))) continue;
          const hard = (hash(key + JSON.stringify(posOf(key, it0).map(Math.round))) % 1000) / 1000 < P.hard;
          if (R() < P.omit) continue;
          let it = { ...it0 };
          let wrong = false;
          if (R() < (hard ? P.hardMis : P.mis)) { it = misread(key, it, R, hard && R() < P.hardSame); wrong = true; }
          for (const k of ['x', 'x1', 'x2', 'text_x', 'label_x', 'y', 'y1', 'y2', 'text_y', 'label_y']) if (typeof it[k] === 'number') it[k] += gauss(R) * P.sigma;
          if ('confidence' in it0 || key === 'dimensions' || key === 'texts') it.confidence = wrong ? (R() < P.know ? 'low' : 'high') : (R() < P.falseLow ? 'low' : 'high');
          list.push(it);
        }
        d[key] = list;
      }
      if (R() < P.halluc) {                          // výmysl: kóta navíc u náhodné zdi
        const w = truth.walls[Math.floor(R() * truth.walls.length)], t = 0.2 + R() * 0.6;
        const x = w.x1 + (w.x2 - w.x1) * t, y = w.y1 + (w.y2 - w.y1) * t + 120;
        if (inCover([x, y])) d.dimensions.push({ value_text: String(100 + Math.floor(R() * 800)), value_mm: null, value_alt_mm: null, x1: x - 60, y1: y, x2: x + 60, y2: y, text_x: x, text_y: y - 20, chain_role: 'detail', note: '', confidence: R() < 0.5 ? 'low' : 'high' });
      }
      if (R() < P.halluc * 0.6) {
        const x = 600 + R() * 3600, y = 600 + R() * 2200;
        if (inCover([x, y])) d.texts.push({ text: 'výmysl' + Math.floor(R() * 99), x, y, height_px: 30, angle_deg: 0, category: 'other', confidence: R() < 0.5 ? 'low' : 'high' });
      }
      if (cover) { for (const k of Object.keys(d)) if (Array.isArray(d[k]) && !VK.includes(k) && k !== 'warnings') d[k] = []; }
      return d;
    }
    /** porovnání výsledku s pravdou (jen prvky s hodnotou) */
    function evaluate(res) {
      const s = { items: 0, correct: 0, wrong: 0, silentWrong: 0, missing: 0, extra: 0, silentExtra: 0, flags: 0, falseFlags: 0, coordSq: 0, coordN: 0 };
      for (const key of VK) {
        const K = Shoda.KINDS[key];
        for (const c of Shoda.cluster([{ data: truth }, { data: res }], key, Shoda.tolOf(W, H))) {
          const T = c.members.find(m => m.ri === 0), G = c.members.find(m => m.ri === 1);
          const low = G && G.it.confidence === 'low';
          if (G && low) s.flags++;
          if (T) s.items++;
          if (T && G) {
            if (K.val(T.it) === K.val(G.it)) { s.correct++; if (low) s.falseFlags++; }
            else { s.wrong++; if (!low) s.silentWrong++; }
            if (key === 'dimensions') { const e = Math.min(Math.hypot(T.it.x1 - G.it.x1, T.it.y1 - G.it.y1), Math.hypot(T.it.x1 - G.it.x2, T.it.y1 - G.it.y2)); s.coordSq += e * e; s.coordN++; }
          } else if (T) s.missing++;
          else { s.extra++; if (!low) s.silentExtra++; }
        }
      }
      s.flags += (res.unreadable || []).filter(u => !/^čtení se liší/.test(u.note || '')).length;   // spor už je započten u prvku
      return s;
    }
    // cena: jedno celé čtení A3 (výchozí „důkladné“) a dočtení výřezů (rychlé, bez přehledu)
    const CFG = { model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'check', maxImage: 2400 };
    const tilesAll = AI.planTiles(W, H, 'auto', 300);
    const fullEst = AI.estimate(sheet, CFG);
    const partEst = (focus) => focus.length ? AI.estimate(sheet, { ...CFG, depth: 'fast', overview: false, skip: tilesAll.map((_, i) => i).filter(i => !focus.includes(i)) }) : { usd: 0, requests: 0 };
    const coverOf = (focus) => focus.map(i => tilesAll[i].core);

    function strategies(seed, P) {
      const A = simRead(seed * 10 + 1, P), B = simRead(seed * 10 + 2, P), C = simRead(seed * 10 + 3, P);
      const res = {};
      res['1 čtení'] = { r: A, usd: fullEst.usd, tiles: 0 };
      {
        const f = Shoda.tilesFor(Shoda.uncertainOf(A), sheet, 'auto').focus;
        const Pp = simRead(seed * 10 + 4, P, coverOf(f));
        res['1 + dočtení nejistých'] = { r: f.length ? Shoda.merge([{ data: A }, { data: Pp, cover: coverOf(f) }], W, H).result : A, usd: fullEst.usd + partEst(f).usd, tiles: f.length };
      }
      const m2 = Shoda.merge([{ data: A }, { data: B }], W, H);
      res['2 sloučená'] = { r: m2.result, usd: 2 * fullEst.usd, tiles: 0 };
      {
        const f = Shoda.tilesFor(m2.stats.uncertain, sheet, 'auto').focus;
        const Pp = simRead(seed * 10 + 5, P, coverOf(f));
        res['2 + dočtení sporných'] = { r: f.length ? Shoda.merge([{ data: A }, { data: B }, { data: Pp, cover: coverOf(f) }], W, H).result : m2.result, usd: 2 * fullEst.usd + partEst(f).usd, tiles: f.length };
      }
      res['3 sloučená'] = { r: Shoda.merge([{ data: A }, { data: B }, { data: C }], W, H).result, usd: 3 * fullEst.usd, tiles: 0 };
      return res;
    }
    function measure(label, P, seeds) {
      const agg = {};
      for (let seed = 1; seed <= seeds; seed++) {
        const st = strategies(seed, P);
        for (const [k, v] of Object.entries(st)) {
          const e = evaluate(v.r), a = agg[k] = agg[k] || { n: 0, usd: 0, tiles: 0 };
          a.n++; a.usd += v.usd; a.tiles += v.tiles;
          for (const [m, x] of Object.entries(e)) a[m] = (a[m] || 0) + x;
        }
      }
      const tab = Object.entries(agg).map(([k, a]) => ({
        strategie: k, items: a.items / a.n, chyb: (a.wrong + a.missing + a.silentExtra) / a.n, spatne: a.wrong / a.n, ticheChyby: (a.silentWrong + a.silentExtra) / a.n,
        chybi: a.missing / a.n, navic: a.extra / a.n, kontrol: a.flags / a.n, planych: a.falseFlags / a.n, souradnice_mm: Math.sqrt(a.coordSq / Math.max(1, a.coordN)) / 300 * 25.4,
        usd: a.usd / a.n, vyrezu: a.tiles / a.n,
      }));
      meas.push({ label, P, seeds, tab });
      return tab;
    }
    const SEEDS = 300;
    const t0 = measure('výchozí model chyb (6 % špatně, 6 % vynecháno, 10 % těžkých míst s korelovanou chybou)', P0, SEEDS);
    const t1 = measure('nezávislé chyby (bez těžkých míst)', { ...P0, hard: 0 }, SEEDS);
    const t2 = measure('horší sken (12 % špatně, 10 % vynecháno, 20 % těžkých míst)', { ...P0, mis: 0.12, omit: 0.1, hard: 0.2 }, SEEDS);
    const by = (t, k) => t.find(r => r.strategie === k);
    for (const [t, nm] of [[t0, 'výchozí'], [t1, 'nezávislé'], [t2, 'horší sken']]) {
      const s1 = by(t, '1 čtení'), s2 = by(t, '2 sloučená'), s4 = by(t, '2 + dočtení sporných'), s1d = by(t, '1 + dočtení nejistých');
      ok(`měření (${nm}): 2 sloučená čtení mají méně tichých chyb než 1 čtení`, s2.ticheChyby < s1.ticheChyby, `${s1.ticheChyby.toFixed(2)} → ${s2.ticheChyby.toFixed(2)} na list`);
      ok(`měření (${nm}): 2 + dočtení sporných má méně chyb celkem než 2 sloučená a méně míst ke kontrole`, s4.chyb <= s2.chyb && s4.kontrol < s2.kontrol, `chyb ${s2.chyb.toFixed(2)} → ${s4.chyb.toFixed(2)}, kontrol ${s2.kontrol.toFixed(1)} → ${s4.kontrol.toFixed(1)}`);
      ok(`měření (${nm}): 1 + dočtení nejistých je levnější než 2 celá čtení`, s1d.usd < s2.usd, `$${s1d.usd.toFixed(2)} vs $${s2.usd.toFixed(2)}`);
      ok(`měření (${nm}): sloučení zpřesní souřadnice kót`, s2.souradnice_mm < s1.souradnice_mm, `${s1.souradnice_mm.toFixed(3)} → ${s2.souradnice_mm.toFixed(3)} mm papíru`);
    }

    /* ================================================================ 3. historie (lokálně, bez cloudu) */
    if (typeof Historie !== 'undefined' && Historie._test) await Historie._test(ok, { truth, sheet, simRead: (s) => simRead(s, P0), clone });
    else ok('historie.js načtena', false, 'Historie._test chybí');

    /* ---------- výpis ---------- */
    const esc = (s) => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    let html = `<h2 class="${fails.length ? 'bad' : 'ok'}">${fails.length ? 'SELHALO ' + fails.length : 'VŠE PROŠLO'} (${rows.length} kontrol)</h2>`;
    html += '<table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>' +
      rows.map(([n, c, d]) => `<tr><td>${esc(n)}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td style="text-align:left">${esc(d)}</td></tr>`).join('') + '</table>';
    html += `<p>Jedno celé čtení A3 (důkladné, Opus 5.5, high): ${esc(AI.describeEstimate(fullEst))}.</p>`;
    for (const m of meas) {
      html += `<h3>${esc(m.label)} – průměr na list, ${m.seeds} simulací (pravda: ${Math.round(m.tab[0].items)} prvků s hodnotou)</h3>` +
        '<table><tr><th>strategie</th><th>chyb celkem</th><th>špatná hodnota</th><th>tiché chyby</th><th>chybí</th><th>navíc</th><th>míst ke kontrole</th><th>z toho planých</th><th>souřadnice kót mm</th><th>dočteno výřezů</th><th>cena $</th></tr>' +
        m.tab.map(r => `<tr><td>${esc(r.strategie)}</td><td>${r.chyb.toFixed(2)}</td><td>${r.spatne.toFixed(2)}</td><td>${r.ticheChyby.toFixed(2)}</td><td>${r.chybi.toFixed(2)}</td><td>${r.navic.toFixed(2)}</td>` +
          `<td>${r.kontrol.toFixed(1)}</td><td>${r.planych.toFixed(1)}</td><td>${r.souradnice_mm.toFixed(3)}</td><td>${r.vyrezu.toFixed(1)}</td><td>${r.usd.toFixed(2)}</td></tr>`).join('') + '</table>';
    }
    out.innerHTML = html;
    window.TEST_VYSLEDEK = { pass: !fails.length, fails, rows, meas, fullEst };
    console.log(fails.length ? 'TEST HISTORIE: SELHALO ' + fails.join('; ') : 'TEST HISTORIE: VŠE PROŠLO');
  } catch (e) {
    out.innerHTML = `<pre class="bad">${e.stack || e}</pre>`;
    window.TEST_VYSLEDEK = { pass: false, fails: [String(e)], crash: e.stack };
    console.error(e);
  }
})();
