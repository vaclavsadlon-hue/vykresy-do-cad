/* Test few-shot ukázek čtení (bez API, nic se neposílá):
   - vypnuto (bez balíku nebo cfg.fewshot ≠ true) → požadavek beze změny,
   - neschválené ukázky se nepoužijí,
   - zapnuto → ukázky jako dvojice uživatel/asistent před výřezem, odpověď jen s klíči průchodu,
     zarážka cache jen na poslední ukázce, celkem nejvýš 4 zarážky, přehled a kontrola bez ukázek,
   - vzorové odpovědi projdou schématem čtení beze změny (toResult),
   - odhad ceny započte ukázky (zápis do cache jednou na průchod, pak čtení).
   Balík: window.FEWSHOT_BALIK z projekty-uceni/_knihovna/fewshot_balik.js (mimo git), jinak malý vestavěný.
   Výsledek: tabulka na stránce a window.TEST_VYSLEDEK. */
'use strict';
(() => {
  const out = document.getElementById('out');
  const rows = [], fails = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, detail]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };
  const CFG = { model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'max', maxImage: 2400 };
  const sheet = { w: 420 / 25.4 * 300, h: 297 / 25.4 * 300, dpi: 300 };
  const tiny = '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AJ//Z';
  const builtIn = { format: 'vykresy-fewshot', version: 1, ukazky: [
    { id: 'vestaveny_1', media_type: 'image/jpeg', b64: tiny, w: 800, h: 600, overeno: true, answer: {
      walls: [{ x1: 10, y1: 100, x2: 700, y2: 100, thickness_px: 40, thickness_mm: 450, material: 'brick', exterior: true, confidence: 'high' }],
      dimensions: [{ value_text: '31⁵', value_mm: 315, value_alt_mm: null, x1: 10, y1: 30, x2: 300, y2: 30, text_x: 150, text_y: 25, chain_role: 'other', note: '', confidence: 'high' }],
      texts: [{ text: 'Kuchyň', x: 400, y: 300, height_px: 20, angle_deg: 0, category: 'room_name', confidence: 'high' }],
      unreadable: [], warnings: [] } },
    { id: 'neovereny', media_type: 'image/jpeg', b64: tiny, w: 800, h: 600, overeno: false, answer: { walls: [] } },
  ] };
  const B = window.FEWSHOT_BALIK || builtIn;
  const src = window.FEWSHOT_BALIK ? 'projekty-uceni/_knihovna/fewshot_balik.js' : 'vestavěný';
  try {
    const before = JSON.stringify(AI.buildParams(CFG, 'AAAA', 'zadání', { cacheImage: true, pass: 'dims' }));
    ok('bez balíku: požadavek beze změny (1 zpráva uživatele)', JSON.parse(before).messages.length === 1);
    const n = AI.setFewshot(B);
    const nAll = B.ukazky.length, nOk = B.ukazky.filter(u => u.overeno).length;
    ok('balík načten, jen schválené ukázky (nejvýš 4)', n === Math.min(4, nOk), `zdroj ${src}: ${nAll} v balíku, ${nOk} schválených → použito ${n}`);
    const off = JSON.stringify(AI.buildParams(CFG, 'AAAA', 'zadání', { cacheImage: true, pass: 'dims' }));
    ok('balík načten, ale cfg.fewshot není true → požadavek bajt po bajtu stejný', off === before, `${off.length} B`);
    const on = { ...CFG, fewshot: true };
    for (const pass of ['geom', 'dims', 'text', 'all']) {
      const p = AI.buildParams(on, 'AAAA', 'zadání', { cacheImage: true, pass });
      const m = p.messages, keys = AI.PASSES[pass].keys;
      const shape = m.length === 2 * n + 1 && m.every((x, i) => x.role === (i % 2 === 0 || i === m.length - 1 ? 'user' : 'assistant')) && m[m.length - 1].role === 'user';
      const answers = m.filter(x => x.role === 'assistant').map(x => JSON.parse(x.content[0].text));
      const onlyKeys = answers.every(a => Object.keys(a).every(k => keys.includes(k)));
      let bp = (p.system || []).filter(b => b.cache_control).length;
      m.forEach(x => (x.content || []).forEach(b => { if (b.cache_control) bp++; }));
      const lastShot = m[m.length - 2].content[0].cache_control;
      ok(`zapnuto, průchod ${pass}: ${n} ukázek před výřezem, odpovědi jen s klíči průchodu`, shape && onlyKeys,
        `${m.length} zpráv; klíče ${[...new Set(answers.flatMap(a => Object.keys(a)))].join(', ')}`);
      ok(`zapnuto, průchod ${pass}: zarážky cache ≤ 4, jedna na poslední ukázce`, bp <= 4 && lastShot && lastShot.type === 'ephemeral', `${bp} zarážky`);
      const p2 = AI.buildParams(on, 'BBBB', 'jiné zadání', { pass });
      ok(`zapnuto, průchod ${pass}: ukázky stejné pro každý výřez (prefix pro cache)`,
        JSON.stringify(p2.messages.slice(0, -1)) === JSON.stringify(m.slice(0, -1)));
    }
    for (const pass of ['overview', 'check', undefined]) {
      const p = AI.buildParams(on, 'AAAA', 'zadání', { pass });
      ok(`zapnuto, ${pass || 'bez průchodu'}: bez ukázek`, p.messages.length === 1);
    }
    // vzorové odpovědi projdou schématem beze změny hodnot
    let items = 0, changed = 0, dropped = 0;
    const detail = [];
    for (const u of B.ukazky) {
      const r = AI.toResult(u.answer);
      for (const [k, arr] of Object.entries(u.answer)) {
        if (!Array.isArray(arr)) continue;
        items += arr.length;
        dropped += arr.length - (r[k] || []).length;
        arr.forEach((it, i) => {
          if (typeof it !== 'object') return;
          const nr = (r[k] || [])[i] || {};
          for (const [f, v] of Object.entries(it)) {
            const same = v === null ? nr[f] === null : (typeof v === 'number' ? Math.abs(nr[f] - v) < 1e-9 : JSON.stringify(nr[f]) === JSON.stringify(v));
            if (!same) { changed++; if (detail.length < 5) detail.push(`${k}.${f}: ${JSON.stringify(v)} → ${JSON.stringify(nr[f])}`); }
          }
        });
      }
    }
    ok('vzorové odpovědi odpovídají schématu čtení (žádný prvek ani hodnota se nezmění)', items > 0 && !changed && !dropped,
      `${items} prvků, změněno ${changed}, zahozeno ${dropped}${detail.length ? '; ' + detail.join('; ') : ''}`);
    // odhad ceny
    const e0 = AI.estimate(sheet, CFG), e1 = AI.estimate(sheet, on);
    ok('odhad ceny započte ukázky (víc vstupních tokenů, většina z cache)', e1.input > e0.input && e1.usd > e0.usd,
      `bez ukázek ${e0.input} tok. / ${e0.usd.toFixed(3)} $, s ukázkami ${e1.input} tok. / ${e1.usd.toFixed(3)} $ (+${((e1.usd / e0.usd - 1) * 100).toFixed(1)} %)`);
    window.TEST_ODHAD = { bez: e0, s: e1 };
    AI.setFewshot(null);
    ok('AI.setFewshot(null) ukázky vypne', JSON.stringify(AI.buildParams(on, 'AAAA', 'zadání', { cacheImage: true, pass: 'dims' })) === before);
  } catch (e) {
    ok('výjimka', false, e && e.stack || String(e));
  }
  const pass = !fails.length;
  out.innerHTML = `<p class="${pass ? 'ok' : 'bad'}">${pass ? 'VŠE PROŠLO' : 'CHYBY: ' + fails.length}</p><table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>` +
    rows.map(([n, c, d]) => `<tr><td>${n}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td>${String(d).replace(/</g, '&lt;')}</td></tr>`).join('') + '</table>';
  window.TEST_VYSLEDEK = { pass, rows, fails };
})();
