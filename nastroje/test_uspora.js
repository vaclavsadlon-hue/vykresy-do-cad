/* Test úspor čtení (bez API): vynechání prázdných výřezů, obrázky v limitech API, oprava JSON bez placeného
   opakování, první požadavek sám (zápis system promptu do cache jen jednou), pořadí průchodů pro cache obrázku,
   dávkové čtení (Message Batches) včetně přerušení a navázání, úsporný zápis bez ztráty dat, odhad ceny.
   Výsledek: tabulka v nastroje/test_uspora.html a window.TEST_VYSLEDEK. */
'use strict';
(async () => {
  const out = document.getElementById('out');
  const rows = [], fails = [], est = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, detail]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };
  const sheet = { w: 420 / 25.4 * 300, h: 297 / 25.4 * 300, dpi: 300 };
  const CFG = { model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'check', maxImage: 2400 };
  const tileImage = async (tile, maxSide) => {
    const s = Math.min(1, maxSide / Math.max(tile.w, tile.h));
    return { b64: '', x: tile.x, y: tile.y, w: tile.w, h: tile.h, scale: s, out_w: Math.round(tile.w * s), out_h: Math.round(tile.h * s) };
  };
  const partData = (job, t) => {
    const key = AI.jobKey(job), c = job.tile.core, cx = ((c.x0 + c.x1) / 2 - t.x) * t.scale, cy = ((c.y0 + c.y1) / 2 - t.y) * t.scale;
    const d = { texts: [{ text: key, x: cx, y: cy, category: 'label', confidence: 'high' }] };
    if (job.pass === 'overview') d.drawing = { type: 'pudorys', title: 'Test', scale_text: 'M 1:100', scale_denominator: 100, dimension_unit: 'mm', unit_evidence: 'test' };
    return d;
  };
  try {
    /* 1. obrázky v limitech API (2576 px, 4784 tokenů) */
    const sOv = AI.fitSide(sheet.w, sheet.h, 2400), hOv = Math.ceil(sheet.h * sOv / sheet.w);
    ok('přehled A3: obrázek v limitu 4784 tokenů (dřív 2400 px = 5246 tokenů → API zmenšovalo, souřadnice nesouhlasily)',
      AI.imgTokens(sOv, hOv) <= 4784 && sOv <= 2576 && sOv > 2200, `${sOv}×${hOv} px = ${AI.imgTokens(sOv, hOv)} tokenů; dřív 2400×1697 = ${AI.imgTokens(2400, 1697)}`);
    const tl = AI.planTiles(sheet.w, sheet.h, 'auto', 300);
    const mid = tl[5], sMid = AI.fitSide(mid.w, mid.h, 2400);
    ok('výřez A3 300 DPI: posílá se v plném rozlišení (beze změny)', sMid >= Math.ceil(Math.max(mid.w, mid.h)),
      `${Math.round(mid.w)}×${Math.round(mid.h)} px → delší strana ${sMid}, ${AI.imgTokens(Math.round(mid.w), Math.round(mid.h))} tokenů`);
    const big = AI.fitSide(2600, 2450, 2400);
    ok('výřez při 600 DPI: zmenšen na limit tokenů (ne jen na 2400 px)', AI.imgTokens(big, Math.ceil(2450 * big / 2600)) <= 4784, `delší strana ${big}`);

    /* 2. plán s prázdnými výřezy */
    const p0 = AI.plan(sheet, CFG), skip = [0, 3, 8, 11];
    const p1 = AI.plan(sheet, { ...CFG, skip });
    ok('A3 důkladné bez vynechání: 25 částí; 4 prázdné výřezy → 17 částí', p0.jobs.length === 25 && p1.jobs.length === 17 && p1.skipped === 4,
      `${p0.jobs.length} → ${p1.jobs.length}`);
    ok('prázdné výřezy nemají žádnou část (ani kontrolu úplnosti)', !p1.jobs.some(j => skip.includes(j.ti)));
    ok('podpis plánu: bez vynechání stejný jako dřív (rozpracovaná čtení jdou dokončit), s vynecháním jiný',
      AI.planSig(sheet, CFG) === [4961, 3508, 300, 'auto', 'check', 2400].join('|') && AI.planSig(sheet, { ...CFG, skip }) !== AI.planSig(sheet, CFG), AI.planSig(sheet, { ...CFG, skip }));
    const pe = await AI.emptyTiles(sheet, CFG, async (cmd, a) => ({ tiles: a.tiles.map((t, i) => ({ blobs: i % 5 === 0 ? 0 : 3 })) }));
    ok('emptyTiles: výřezy s blobs = 0 z Python jádra', JSON.stringify(pe) === '[0,5,10]', JSON.stringify(pe));
    ok('emptyTiles: celý list (1 výřez) se nikdy nevynechá', (await AI.emptyTiles(sheet, { ...CFG, tiles: '1' }, async () => ({ tiles: [{ blobs: 0 }] }))).length === 0);
    const pAll = AI.plan(sheet, { ...CFG, skip: tl.map((t, i) => i) });
    ok('prázdný list: jen přehled', pAll.jobs.length === 1 && pAll.jobs[0].pass === 'overview');

    /* 3. nejdetailnější: pořadí po 3 výřezech a obrázek v cache */
    const pm = AI.plan(sheet, { ...CFG, depth: 'max' });
    const order = pm.jobs.filter(j => j.phase === 1 && j.pass !== 'overview').map(j => j.pass[0] + j.ti);
    const keysOld = new Set(); for (const p of ['geom', 'dims', 'text']) for (let ti = 0; ti < 12; ti++) keysOld.add(p + ':' + ti);
    ok('nejdetailnější: stejné části jako dřív, pořadí po skupinách 3 výřezů', pm.jobs.length === 49 && pm.jobs.filter(j => j.phase === 1 && j.pass !== 'overview').every(j => keysOld.has(AI.jobKey(j))) &&
      order.slice(0, 9).join(',') === 'g0,g1,g2,d0,d1,d2,t0,t1,t2', order.slice(0, 12).join(','));
    ok('nejdetailnější: obrázek výřezu s cache_control, důkladné bez', pm.jobs.filter(j => j.pass === 'geom').every(j => j.cacheImage) && !p0.jobs.some(j => j.cacheImage));
    const bp = AI.buildParams({ model: 'claude-opus-5-5', effort: 'high' }, 'AAA', 'x', { cacheImage: true });
    ok('buildParams: system v cache, obrázek v cache jen na požádání', bp.system[0].cache_control && bp.messages[0].content[0].cache_control && !AI.buildParams({ model: 'm', effort: 'high' }, 'A', 'x').messages[0].content[0].cache_control);

    /* 4. oprava JSON místo placeného opakování */
    const broken = '{"notes":[{"kind":"legend","text":"řádek 1\nřádek 2","x0":1,"y0":2,"x1":3,"y1":4,},],"warnings":["a",],}';
    let rj = null; try { rj = AI.toResult(AI.parseJson(broken)); } catch (e) { rj = e; }
    ok('parseJson: zalomení řádku v textu a čárky navíc se opraví', rj && rj.notes && rj.notes[0].text === 'řádek 1\nřádek 2' && rj.warnings.length === 1, rj && rj.message);
    const good = '{"texts":[{"text":"a, ]","x":1,"y":2}]}';
    ok('parseJson: platný JSON beze změny (čárka a závorka uvnitř textu)', AI.parseJson(good).texts[0].text === 'a, ]');
    let calls = 0;
    const r4 = await AI.analyze(sheet, { ...CFG, tiles: '1', depth: 'fast' }, null, null, {
      tileImage, ignoreVisibility: true, warmMs: 0,
      call: async () => { calls++; return { text: '{"texts":[{"text":"A","x":10,"y":10,"category":"label","confidence":"high",}],}', usage: { input_tokens: 10, output_tokens: 10 } }; },
    });
    ok('analyze: odpověď s čárkou navíc se přijme bez dalšího volání', calls === 1 && r4.result.texts.length === 1 && r4.usage.failed === 0, `volání ${calls}`);

    /* 5. první požadavek sám (zápis do cache jen jednou) */
    let active = 0, maxBefore = 0, firstDone = false, maxAll = 0;
    const r5 = await AI.analyze(sheet, CFG, null, null, {
      tileImage, ignoreVisibility: true, concurrency: 3,
      call: async (job, t) => {
        active++; maxAll = Math.max(maxAll, active); if (!firstDone) maxBefore = Math.max(maxBefore, active);
        await new Promise(r => setTimeout(r, 5));
        active--; firstDone = true;
        return { data: partData(job, t), usage: { input_tokens: 100, output_tokens: 100 } };
      },
    });
    ok('první požadavek běží sám, pak souběh 3', maxBefore === 1 && maxAll === 3 && r5.usage.failed === 0, `před koncem prvního ${maxBefore}, max. ${maxAll}`);

    /* 6. dávkové čtení */
    function fakeBatches(opt = {}) {
      const store = new Map(); let n = 0;
      const api = {
        created: [], polls: 0,
        create: async ({ requests }) => {
          const id = 'msgbatch_' + (++n);
          api.created.push({ id, n: requests.length, requests });
          store.set(id, { requests, polls: 0 });
          return { id, processing_status: 'in_progress' };
        },
        retrieve: async (id) => {
          const b = store.get(id); if (!b) { const e = new Error('404 not found'); e.status = 404; throw e; }
          api.polls++; b.polls++;
          const ended = b.polls > (opt.pollsUntilEnd ?? 2);
          return { id, processing_status: ended ? 'ended' : 'in_progress', request_counts: { processing: ended ? 0 : b.requests.length, succeeded: ended ? b.requests.length : 0 } };
        },
        results: async (id) => {
          const b = store.get(id);
          return (async function* () {
            for (const rq of b.requests) {
              if (opt.errored && opt.errored(rq.custom_id)) { yield { custom_id: rq.custom_id, result: { type: 'errored', error: { type: 'error', error: { type: 'api_error', message: 'Internal' } } } }; continue; }
              const txt = rq.params.messages[0].content[1].text;
              const key = rq.custom_id.replace('_', ':');
              yield { custom_id: rq.custom_id, result: { type: 'succeeded', message: {
                model: 'claude-opus-5-5', stop_reason: 'end_turn', usage: { input_tokens: 1000, output_tokens: 2000, cache_read_input_tokens: 5000 },
                content: [{ type: 'text', text: JSON.stringify({ texts: [{ text: key, x: 50, y: 50, category: 'label', confidence: 'high' }], ...(/přehled|CELÝ list/.test(txt) ? { drawing: { type: 'pudorys', title: 'T', scale_text: 'M 1:100', scale_denominator: 100, dimension_unit: 'mm', unit_evidence: 'x' } } : {}) }) }] } } };
            }
          })();
        },
      };
      return api;
    }
    const mk = (bc, extra = {}) => {
      const parts = {}, failed = {}, batch = {}, sleeps = [];
      const hooks = { tileImage, batchClient: bc, ignoreVisibility: true, pollMs: 1, batch,
        sleep: async (ms, signal) => { sleeps.push(ms); if (signal && signal.aborted) throw new DOMException('Zrušeno', 'AbortError'); },
        onPart: async (k, rec) => { parts[k] = rec; }, onFail: (k, e, info) => { failed[k] = info.message; },
        onBatch: async (ph, info) => { if (info) batch[ph] = info; else delete batch[ph]; hooks.batchLog.push([ph, info ? info.id : null]); }, batchLog: [], ...extra };
      return { hooks, parts, failed, batch, sleeps };
    };
    const B1 = fakeBatches(), m1 = mk(B1);
    const r6 = await AI.analyze(sheet, { ...CFG, batch: true, skip: [0, 11] }, null, null, m1.hooks);
    ok('dávka: 2 dávky (fáze 1: přehled + 10 výřezů, fáze 2: 10 kontrol), všechny části uložené', B1.created.length === 2 && B1.created[0].n === 11 && B1.created[1].n === 10 &&
      Object.keys(m1.parts).length === 21 && r6.usage.failed === 0, `dávky ${B1.created.map(b => b.n).join(' + ')}, uloženo ${Object.keys(m1.parts).length}`);
    ok('dávka: požadavky bez stream/fallbacks, custom_id bez dvojtečky, kontrola úplnosti dostala seznam nalezeného',
      B1.created.every(b => b.requests.every(r => /^[a-zA-Z0-9_-]{1,64}$/.test(r.custom_id) && !('stream' in r.params) && !('fallbacks' in r.params))) &&
      B1.created[1].requests.every(r => /KONTROLA ÚPLNOSTI/.test(r.params.messages[0].content[1].text)));
    ok('dávka: číslo dávky uloženo hned po odeslání a po vyzvednutí smazáno', JSON.stringify(m1.hooks.batchLog) === '[[1,"msgbatch_1"],[1,null],[2,"msgbatch_2"],[2,null]]', JSON.stringify(m1.hooks.batchLog));
    const usdLive = (21 * (1000 * 4 + 2000 * 20 + 5000 * 0.2)) / 1e6;
    ok('dávka: cena poloviční', Math.abs(r6.usage.usd - usdLive / 2) < 1e-9, `$${r6.usage.usd.toFixed(4)} (živě by bylo $${usdLive.toFixed(4)})`);

    // přerušení během čekání na dávku → navázání: žádná nová dávka, jen vyzvednutí
    const B2 = fakeBatches({ pollsUntilEnd: 3 }), m2 = mk(B2);
    const ac = new AbortController();
    m2.hooks.sleep = async (ms, signal) => { ac.abort(); throw new DOMException('Zrušeno', 'AbortError'); };
    const r7 = await AI.analyze(sheet, { ...CFG, batch: true }, null, ac.signal, m2.hooks).then(() => null, e => e);
    const savedBatch = JSON.parse(JSON.stringify(m2.batch));
    ok('dávka: zavření appky během čekání → dávka uložená, nic nevyzvednuto', r7 && r7.name === 'AbortError' && savedBatch[1] && savedBatch[1].id === 'msgbatch_1' && !Object.keys(m2.parts).length,
      JSON.stringify(savedBatch));
    const m3 = mk(B2, { batch: savedBatch });
    const r8 = await AI.analyze(sheet, { ...CFG, batch: true }, null, null, m3.hooks);
    ok('dávka: navázání vyzvedne uloženou dávku (bez nového odeslání fáze 1), pak kontrola úplnosti', B2.created.length === 2 && B2.created[0].n === 13 && B2.created[1].n === 12 && r8.usage.failed === 0 && Object.keys(m3.parts).length === 25,
      `odesláno dávek ${B2.created.length} (${B2.created.map(b => b.n).join(' + ')}), uloženo ${Object.keys(m3.parts).length}`);

    // chyba části v dávce → ostatní uložené, chybějící jde dočíst
    const B3 = fakeBatches({ errored: (id) => id === 'all_4' }), m4 = mk(B3);
    const r9 = await AI.analyze(sheet, { ...CFG, batch: true }, null, null, m4.hooks);
    ok('dávka: chyba jedné části → ostatní uložené, chybějící v failedKeys', r9.failedKeys.join() === 'all:4' && Object.keys(m4.parts).length === 24 && /chyba v dávce/.test(m4.failed['all:4']),
      `${r9.failedKeys.join()} | ${m4.failed['all:4']}`);
    const m5 = mk(B3, { saved: m4.parts });
    B3.created.length = 0;
    const r10 = await AI.analyze(sheet, { ...CFG, batch: true }, null, null, { ...m5.hooks, saved: m4.parts });
    ok('dávka: dočtení pošle jen chybějící část (+ její kontrolu)', B3.created.reduce((a, b) => a + b.n, 0) <= 2 && r10.usage.failed <= 1, `odesláno ${B3.created.map(b => b.n).join(' + ')}`);

    /* 7. úsporný zápis: bez ztráty dat při doplnění výchozích hodnot */
    const raw = await (await fetch('test_cteni_pravda.json', { cache: 'no-store' })).json(); delete raw._test;
    const strip = (o, k) => {
      if (Array.isArray(o)) return o.map(x => strip(x));
      if (o && typeof o === 'object') { const r = {}; for (const [a, v] of Object.entries(o)) { if (v === null || v === '' || v === false || (['thickness_px', 'height_px', 'angle_deg'].includes(a) && v === 0)) continue; r[a] = strip(v, a); } return r; }
      return o;
    };
    const full = AI.toResult(raw), comp = AI.toResult(strip(raw));
    ok('úsporný zápis: odpověď bez prázdných klíčů se doplní na totéž (bezztrátové)', JSON.stringify(full) === JSON.stringify(comp),
      `${JSON.stringify(raw).length} → ${JSON.stringify(strip(raw)).length} znaků (${Math.round((1 - JSON.stringify(strip(raw)).length / JSON.stringify(raw).length) * 100)} % méně)`);
    const pc = AI.plan(sheet, { ...CFG, output: 'compact' });
    let txtC = '';
    await AI.analyze(sheet, { ...CFG, output: 'compact', depth: 'fast' }, null, null, { tileImage, ignoreVisibility: true, warmMs: 0,
      call: async (job, t, text) => { if (job.ti === 5) txtC = text; return { data: partData(job, t), usage: {} }; } });
    ok('úsporný výstup: jen ve volitelném režimu, zadání s obdélníkem jádra', pc.jobs.filter(j => j.pass !== 'overview').every(j => j.compact) && !p0.jobs.some(j => j.compact) && /ÚSPORNÝ ZÁPIS/.test(txtC) && /x \d+–\d+, y \d+–\d+ px/.test(txtC),
      (txtC.match(/Uváděj jen prvky.*?px/) || [''])[0]);
    ok('výchozí zadání: kompaktní JSON se zaokrouhlením souřadnic (system prompt)', /bez odsazení/.test(AI.SYSTEM) && /zaokrouhli na celé pixely/.test(AI.SYSTEM));

    /* 8. odhad ceny */
    const e0 = AI.estimate(sheet, CFG), e1 = AI.estimate(sheet, { ...CFG, skip }), e2 = AI.estimate(sheet, { ...CFG, batch: true }),
      e3 = AI.estimate(sheet, { ...CFG, output: 'compact' }), e4 = AI.estimate(sheet, { ...CFG, depth: 'max' }), e5 = AI.estimate(sheet, { ...CFG, depth: 'fast' });
    for (const [n, e] of [['důkladné (výchozí)', e0], ['důkladné, 4 prázdné výřezy', e1], ['důkladné, dávka', e2], ['důkladné, úsporný výstup', e3], ['nejdetailnější', e4], ['rychlé', e5]])
      est.push([n, e.requests, Math.round(e.input / 1000), Math.round(e.output / 1000), '$' + e.usd.toFixed(2), Math.round(e.czk) + ' Kč']);
    ok('odhad: vynechání, dávka a úsporný výstup zlevňují; popis uvádí Kč', e1.usd < e0.usd && Math.abs(e2.usd - e0.usd / 2) < 1e-9 && e3.usd < e0.usd && /Kč/.test(AI.describeEstimate(e1)) && /prázdných výřezů/.test(AI.describeEstimate(e1)),
      AI.describeEstimate(e1));
  } catch (e) {
    ok('test doběhl bez výjimky', false, e.stack || e.message);
  }
  const esc = (s) => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  out.innerHTML = `<h2 class="${fails.length ? 'bad' : 'ok'}">${fails.length ? 'SELHALO ' + fails.length : 'VŠE PROŠLO'} (${rows.length} kontrol)</h2>` +
    `<table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>${rows.map(([n, c, d]) => `<tr><td>${esc(n)}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td>${esc(d)}</td></tr>`).join('')}</table>` +
    `<h2>Odhad A3 (300 DPI, Opus 5.5, effort high, výstup podle OUT_TOK)</h2><table><tr><th>režim</th><th>požadavků</th><th>vstup tis.</th><th>výstup tis.</th><th>cena</th><th>Kč</th></tr>${est.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</table>`;
  window.TEST_VYSLEDEK = { pass: !fails.length, fails, rows, est };
})();
