/* Test odolnosti čtení (AI.analyze) bez API: limity 429/529, síťové chyby, neplatný JSON, selhání částí,
   přerušení a navázání (počítají se volání – hotové části se nesmí poslat znovu), pád všech částí.
   Výsledek: tabulka v nastroje/test_odolnost.html a window.TEST_VYSLEDEK. */
'use strict';
(async () => {
  const out = document.getElementById('out');
  const rows = [], fails = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, detail]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };
  const sheet = { w: 420 / 25.4 * 300, h: 297 / 25.4 * 300, dpi: 300 };
  const CFG = { model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'check', maxImage: 2400 };
  const N = AI.plan(sheet, CFG).jobs.length;                 // A3, důkladné: 1 + 12 + 12 = 25

  /** chyba ve tvaru SDK Anthropic (status, hlavičky, typ, request id) */
  function apiErr(status, type, retryAfter) {
    const e = new Error(`${status} {"type":"error","error":{"type":"${type}"}}`);
    e.status = status; e.error = { type: 'error', error: { type } }; e.requestID = 'req_test_' + status;
    const h = { 'request-id': e.requestID }; if (retryAfter != null) h['retry-after'] = String(retryAfter);
    e.headers = { get: (k) => h[k] ?? null };
    return e;
  }
  const tileImage = async (tile, maxSide) => {
    const s = Math.min(1, maxSide / Math.max(tile.w, tile.h));
    return { b64: '', x: tile.x, y: tile.y, w: tile.w, h: tile.h, scale: s, out_w: Math.round(tile.w * s), out_h: Math.round(tile.h * s) };
  };
  /** simulace: každá část vrátí jeden text s klíčem části uprostřed jádra výřezu; faults(job, n) → chyba / odpověď */
  function makeSim(faults, opt = {}) {
    const calls = [], sleeps = [], events = [], parts = {}, failed = {};
    let active = 0, maxActive = 0;
    const call = async (job, t) => {
      const key = AI.jobKey(job), n = calls.filter(c => c === key).length;
      calls.push(key);
      active++; maxActive = Math.max(maxActive, active);
      try {
        await new Promise(r => setTimeout(r, opt.delay || 0));
        const f = faults && faults(job, n, calls.length);
        if (f instanceof Error) throw f;
        if (f === 'nojson') return { text: 'Omlouvám se, výřez nejde přečíst.', usage: { input_tokens: 3000, output_tokens: 10 } };
        const c = job.tile.core, cx = ((c.x0 + c.x1) / 2 - t.x) * t.scale, cy = ((c.y0 + c.y1) / 2 - t.y) * t.scale;
        const data = { texts: [{ text: key, x: cx, y: cy, category: 'label', confidence: 'high' }] };
        if (job.pass === 'overview') data.drawing = { type: 'pudorys', title: 'Test', scale_text: 'M 1:100', scale_denominator: 100, dimension_unit: 'mm', unit_evidence: 'test' };
        return { data, usage: { input_tokens: 3000, output_tokens: 1000 }, model: 'simulace' };
      } finally { active--; }
    };
    const hooks = {
      call, tileImage, ignoreVisibility: true, saved: opt.saved,
      sleep: async (ms, signal) => { sleeps.push(Math.round(ms)); if (signal && signal.aborted) throw new DOMException('Zrušeno', 'AbortError'); },
      onPart: async (k, rec) => { parts[k] = rec; if (opt.onPart) opt.onPart(k); },
      onFail: (k, e, info) => { failed[k] = info; },
      onEvent: (type, info) => events.push({ type, ...info }),
    };
    return { hooks, calls, sleeps, events, parts, failed, get maxActive() { return maxActive; } };
  }
  async function run(sim, signal) {
    try { return { res: await AI.analyze(sheet, CFG, null, signal || null, sim.hooks) }; }
    catch (err) { return { err }; }
  }
  const textsOf = (res) => new Set(res.result.texts.map(t => t.text));
  const scen = [];
  const note = (name, r, sim, extra = '') => scen.push([name, r.err ? 'chyba: ' + r.err.message.slice(0, 80) : `${r.res.usage.requests - r.res.usage.failed}/${r.res.usage.requests} částí`, sim.calls.length, extra]);

  try {
    /* jednotky: rozpoznání dočasných chyb a čekání */
    ok('429 → limit (rate)', AI.transientKind(apiErr(429, 'rate_limit_error')) === 'rate');
    ok('529 overloaded → rate', AI.transientKind(apiErr(529, 'overloaded_error')) === 'rate');
    ok('500/503 → net', AI.transientKind(apiErr(500, 'api_error')) === 'net' && AI.transientKind(apiErr(503, 'x')) === 'net');
    ok('Safari „Load failed“ → net', AI.transientKind(new TypeError('Load failed')) === 'net');
    ok('400, 401, neplatný JSON → neopakovat', !AI.transientKind(apiErr(400, 'invalid_request_error')) && !AI.transientKind(Object.assign(apiErr(401, 'authentication_error'), { fatal: true })) && !AI.transientKind(new Error('odpověď neodpovídá šabloně')));
    ok('retry-after: 7 → 7 s', AI.retryDelay(apiErr(429, 'rate_limit_error', 7), 0, 'rate') === 7000);
    const d0 = AI.retryDelay(apiErr(529, 'overloaded_error'), 0, 'rate'), d3 = AI.retryDelay(apiErr(529, 'overloaded_error'), 3, 'rate');
    ok('bez retry-after: exponenciálně, strop 120 s', d0 >= 12000 && d0 <= 18000 && d3 <= 120000 && d3 > d0, `${Math.round(d0 / 1000)} s → ${Math.round(d3 / 1000)} s`);

    /* 1. úspěch */
    let s = makeSim(null), r = await run(s);
    ok('1 úspěch: všech 25 částí, každá právě jednou', !r.err && r.res.usage.failed === 0 && s.calls.length === N && new Set(s.calls).size === N && Object.keys(s.parts).length === N,
      r.err ? r.err.message : `volání ${s.calls.length}, uloženo ${Object.keys(s.parts).length}, souběh max. ${s.maxActive}`);
    ok('1 úspěch: výsledek obsahuje data všech částí (kromě kontrol)', !r.err && textsOf(r.res).size >= 13);
    note('1 úspěch', r, s);

    /* 2. několik 429 (s retry-after) a pak úspěch → čekání, souběh se sníží až na 1 */
    let n429 = 0;
    s = makeSim((j, n) => (j.pass === 'all' && n === 0 && n429++ < 4) ? apiErr(429, 'rate_limit_error', 20) : null, { delay: 2 });
    r = await run(s);
    const rl = s.events.filter(e => e.type === 'rate_limit');
    ok('2 429 ×4 → vše přečteno, 4 opakování', !r.err && r.res.usage.failed === 0 && s.calls.length === N + 4, r.err ? r.err.message : `volání ${s.calls.length} = ${N} + 4`);
    ok('2 čekání podle retry-after (20 s)', rl.length === 4 && rl.every(e => e.wait_s === 20) && s.sleeps.some(x => x >= 900), `čekání ${rl.map(e => e.wait_s).join(', ')} s`);
    ok('2 souběh snížen 3 → 2 → 1', rl.map(e => e.limit).join(',') === '2,1,1,1' && rl[rl.length - 1].limit === 1, rl.map(e => `${e.was}→${e.limit}`).join(' '));
    ok('2 request id z API v události', rl.every(e => e.error && e.error.requestID === 'req_test_429'));
    note('2 4× 429 (retry-after 20 s), pak úspěch', r, s, `souběh → ${rl.length ? rl[rl.length - 1].limit : '-'}`);

    /* 2b. 529 overloaded bez retry-after → exponenciální čekání */
    s = makeSim((j, n) => (j.pass === 'overview' && n < 2) ? apiErr(529, 'overloaded_error') : null);
    r = await run(s);
    ok('2b 529 ×2 → přečteno, čekání bez retry-after rostoucí', !r.err && r.res.usage.failed === 0 && s.calls.length === N + 2 &&
      s.events.filter(e => e.type === 'rate_limit').map(e => e.wait_s).every((w, i, a) => w >= 12 && (!i || w > a[i - 1])), s.events.filter(e => e.type === 'rate_limit').map(e => e.wait_s + ' s').join(', '));
    note('2b 2× 529 overloaded', r, s);

    /* 3. část požadavků selže (400 – neopakuje se), pak „Dočíst“ jen chybějící */
    const bad = new Set(['all:3', 'all:7', 'check:5']);
    s = makeSim((j) => bad.has(AI.jobKey(j)) ? apiErr(400, 'invalid_request_error') : null);
    r = await run(s);
    ok('3 3 části selžou: čtení doběhne, hlášeny v upozorněních a unreadable', !r.err && r.res.usage.failed === 3 && r.res.failedKeys.sort().join() === [...bad].sort().join() &&
      /3 z 25 částí/.test(r.res.result.warnings[0]) && r.res.result.unreadable.filter(u => /nepřečteno/.test(u.what)).length === 3, r.err ? r.err.message : r.res.result.warnings[0].slice(0, 90));
    ok('3 neopakovatelná chyba se neopakuje', s.calls.length === N);
    const s3 = makeSim(null, { saved: { ...s.parts } });
    const r3 = await run(s3);
    ok('3 Dočíst: posílají se jen 3 chybějící části', !r3.err && r3.res.usage.failed === 0 && s3.calls.sort().join() === [...bad].sort().join() && r3.res.resumed === N - 3,
      r3.err ? r3.err.message : `volání: ${s3.calls.join(', ')}`);
    note('3 3 části selžou (400)', r, s, '3 chybí');
    note('3b → Dočíst', r3, s3, `navázáno na ${r3.res && r3.res.resumed}`);

    /* 4. síťová chyba uprostřed (Load failed / 503) → opakuje se */
    s = makeSim((j, n, k) => (k === 6 || k === 7) ? new TypeError('Load failed') : (k === 9 ? apiErr(503, 'api_error') : null));
    r = await run(s);
    ok('4 síťové chyby uprostřed → vše přečteno', !r.err && r.res.usage.failed === 0 && s.calls.length === N + 3 && s.events.filter(e => e.type === 'retry').length === 3,
      r.err ? r.err.message : `volání ${s.calls.length}, opakování ${s.events.filter(e => e.type === 'retry').length}`);
    note('4 2× Load failed + 503 uprostřed', r, s);

    /* 4b. trvalý výpadek sítě → po 6 pokusech část selže, ostatní se přečtou */
    s = makeSim((j) => AI.jobKey(j) === 'all:2' ? new TypeError('Load failed') : null);
    r = await run(s);
    ok('4b trvalý výpadek jedné části → 6 pokusů, pak chyba části', !r.err && r.res.usage.failed === 1 && s.calls.filter(c => c === 'all:2').length === 6, r.err ? r.err.message : `pokusů ${s.calls.filter(c => c === 'all:2').length}`);
    note('4b trvalý výpadek 1 části', r, s, '1 chybí');

    /* 5. neplatný JSON → část selže (neplatí se znovu automaticky), dočíst jde */
    s = makeSim((j) => AI.jobKey(j) === 'all:4' ? 'nojson' : null);
    r = await run(s);
    ok('5 neplatný JSON → 1 část chybí, ostatní přečteny', !r.err && r.res.usage.failed === 1 && r.res.failedKeys[0] === 'all:4' && s.failed['all:4'] && /JSON/.test(s.failed['all:4'].message), r.err ? r.err.message : JSON.stringify(s.failed['all:4']));
    note('5 neplatný JSON', r, s, '1 chybí');

    /* 6. přerušení uprostřed (zrušení / zavření appky) a pokračování */
    const ac = new AbortController();
    s = makeSim(null, { delay: 5, onPart: () => { if (Object.keys(s.parts).length >= 9) ac.abort(); } });
    r = await run(s, ac.signal);
    const atAbort = Object.keys(s.parts).length;
    await new Promise(res => setTimeout(res, 100));      // části rozběhnuté před zrušením doběhnou a uloží se (jsou zaplacené)
    const savedN = Object.keys(s.parts).length;
    ok('6 přerušení: AbortError, hotové části uložené', r.err && r.err.name === 'AbortError' && savedN >= 9 && savedN < N && savedN === s.calls.length, `uloženo ${atAbort} při zrušení + ${savedN - atAbort} doběhlé = ${savedN}, voláno ${s.calls.length}`);
    const s6 = makeSim(null, { saved: JSON.parse(JSON.stringify(s.parts)) });
    const r6 = await run(s6);
    const again = s6.calls.filter(k => s.parts[k]);
    ok('6 pokračování: hotové části se znovu NEvolají', !r6.err && again.length === 0 && s6.calls.length === N - savedN && r6.res.usage.failed === 0,
      r6.err ? r6.err.message : `voláno ${s6.calls.length} = ${N} − ${savedN}, znovu ${again.length}`);
    ok('6 výsledek po navázání = výsledek bez přerušení', !r6.err && textsOf(r6.res).size === textsOf((await run(makeSim(null))).res).size);
    note('6 přerušení po 9 částech', r, s, `uloženo ${savedN}`);
    note('6b → dokončení', r6, s6, `znovu voláno hotových: ${again.length}`);

    /* 6c. přerušení ve fázi kontroly: přehled + průchody hotové, kontrola z poloviny */
    const ac2 = new AbortController();
    s = makeSim(null, { delay: 3, onPart: (k) => { if (k.startsWith('check') && Object.keys(s.parts).filter(x => x.startsWith('check')).length >= 5) ac2.abort(); } });
    r = await run(s, ac2.signal);
    await new Promise(res => setTimeout(res, 100));
    const s6c = makeSim(null, { saved: { ...s.parts } });
    const r6c = await run(s6c);
    ok('6c přerušení v kontrole úplnosti → dokončí jen zbylé kontroly', r.err && !r6c.err && s6c.calls.every(k => k.startsWith('check')) && s6c.calls.length === N - Object.keys(s.parts).length,
      `voláno ${s6c.calls.join(', ')}`);
    note('6c přerušení v kontrole úplnosti', r6c, s6c);

    /* 7. neplatný klíč → stop, nic dalšího se neposílá */
    s = makeSim(() => Object.assign(apiErr(401, 'authentication_error'), { fatal: true }));
    r = await run(s);
    ok('7 neplatný klíč → chyba, nejvýš 3 volání', r.err && s.calls.length <= 3, `voláno ${s.calls.length}`);
    note('7 401 neplatný klíč', r, s);

    /* 8. všechny části 1. fáze selžou → chyba s příznakem partial, nic nepadne potichu */
    s = makeSim((j) => j.phase === 1 && AI.jobKey(j) !== 'overview:-1' ? apiErr(400, 'invalid_request_error') : (AI.jobKey(j) === 'overview:-1' ? apiErr(400, 'x') : null));
    r = await run(s);
    ok('8 vše v 1. fázi selže → chyba (partial)', r.err && r.err.partial && s.calls.length === 13);
    note('8 vše selže', r, s);

    /* 10. appka na pozadí (zhasnutá obrazovka): nic se neposílá, po návratu se naváže */
    let vis = 'hidden';
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => vis });
    s = makeSim(null);
    s.hooks.ignoreVisibility = false;
    const p10 = run(s);
    await new Promise(res => setTimeout(res, 300));
    const whileHidden = s.calls.length;
    vis = 'visible'; document.dispatchEvent(new Event('visibilitychange'));
    r = await p10;
    delete document.visibilityState;
    ok('10 na pozadí se nic neposílá, po návratu na obrazovku se čtení dokončí', whileHidden === 0 && !r.err && r.res.usage.failed === 0 && s.calls.length === N, `na pozadí ${whileHidden} volání, po návratu ${s.calls.length}`);
    note('10 appka na pozadí → návrat', r, s);

    /* 9. odhad a režimy */
    const eMax = AI.estimate(sheet, { ...CFG, depth: 'max' }), eChk = AI.estimate(sheet, CFG);
    ok('9 výchozí „důkladné“ je kratší než nejdetailnější', eChk.requests === 25 && eChk.minutes < eMax.minutes, `${eChk.requests} částí ≈ ${eChk.minutes.toFixed(0)} min vs ${eMax.requests} částí ≈ ${eMax.minutes.toFixed(0)} min`);
    ok('9 podpis plánu se mění se způsobem čtení', AI.planSig(sheet, CFG) !== AI.planSig(sheet, { ...CFG, depth: 'max' }));

    const esc = (x) => String(x).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    out.innerHTML = `<h2 class="${fails.length ? 'bad' : 'ok'}">${fails.length ? 'SELHALO ' + fails.length : 'VŠE PROŠLO'} (${rows.length} kontrol)</h2>` +
      '<table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>' + rows.map(([n, c, d]) => `<tr><td>${esc(n)}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td>${esc(d)}</td></tr>`).join('') + '</table>' +
      '<h3>Scénáře</h3><table><tr><th>scénář</th><th>výsledek</th><th>volání API</th><th>pozn.</th></tr>' + scen.map(x => `<tr>${x.map(v => `<td>${esc(v)}</td>`).join('')}</tr>`).join('') + '</table>';
    window.TEST_VYSLEDEK = { pass: !fails.length, fails, rows, scen };
  } catch (e) {
    out.innerHTML = `<pre class="bad">${e.stack || e}</pre>`;
    window.TEST_VYSLEDEK = { pass: false, fails: [String(e)], crash: e.stack };
  }
})();
