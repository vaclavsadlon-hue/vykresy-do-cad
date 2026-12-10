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
    let s = makeSim(null), r = await run(s), c = null;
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

    /* ================= [spolehlivost] rozšíření 2026-12-09 ================= */
    const J = (o) => JSON.stringify(o);
    const DRAW = { type: 'pudorys', title: 'T', scale_text: 'M 1:100', scale_denominator: 100, dimension_unit: 'mm', unit_evidence: 'x' };
    const txt = (n) => Array.from({ length: n }, (_, i) => ({ text: 'T' + i, x: 40 + i, y: 40, category: 'label', confidence: 'high' }));
    const FULL5 = J({ drawing: DRAW, texts: txt(5) });

    /* jednotky: záchrana useknutého / poškozeného JSON */
    const cut = FULL5.slice(0, FULL5.indexOf('{"text":"T3"') + 10);            // useknuto uprostřed 4. textu
    const sv = AI.salvageJson(cut);
    ok('11 záchrana useknutého JSON: 3 celé texty, rozepsaný zahozen', sv && sv.texts.length === 3 && sv.drawing.scale_denominator === 100, sv ? `${sv.texts.length} textů` : 'null');
    ok('11 záchrana: platný JSON beze změny, nesmysl → null', J(AI.salvageJson(FULL5)) === FULL5 && AI.salvageJson('Omlouvám se') === null && AI.salvageJson('{"a": [1, 2') === null);
    const td = AI.textToData(cut, 'max_tokens');
    ok('11 textToData: useknutí → data + příznak truncated', td.truncated === 'max_tokens' && td.items === 3);

    /* falešný klient SDK (proud) pro skutečnou cestu callClaude: hlídání nečinnosti, uložení odpovědi před zpracováním */
    function fakeClient(script) {
      const C = { calls: 0 };
      const stream = (params, opts) => {
        const n = C.calls++, sc = script(n, params) || { text: FULL5 };
        const hs = []; let snap = { content: [], usage: { input_tokens: 100, output_tokens: 0 }, model: 'sim' };
        const st = {
          on(ev, fn) { if (ev === 'streamEvent') hs.push(fn); return st; },
          get currentMessage() { return snap; },
          finalMessage: () => new Promise((res, rej) => {
            const sig = opts && opts.signal;
            if (sig) sig.addEventListener('abort', () => rej(Object.assign(new Error('Request was aborted.'), { name: 'APIUserAbortError' })));
            setTimeout(() => hs.forEach(h => h({})), 1);
            if (sc.kind === 'stall') { snap = { ...snap, content: [{ type: 'text', text: sc.partial || '' }] }; return; }      // proud se zasekne – nic nepřijde
            if (sc.kind === 'net') { snap = { ...snap, content: [{ type: 'text', text: sc.partial || '' }], usage: { input_tokens: 100, output_tokens: 400 } }; setTimeout(() => rej(new TypeError('Load failed')), 3); return; }
            if (sc.kind === 'err') { setTimeout(() => rej(sc.error), 2); return; }
            setTimeout(() => res({ model: 'sim', stop_reason: sc.stop || 'end_turn', content: [{ type: 'text', text: sc.text }], usage: { input_tokens: 100, output_tokens: 1000 } }), 3);
          }),
        };
        return st;
      };
      C.beta = { messages: { stream } }; C.messages = { stream }; C.models = { retrieve: async () => ({ id: 'sim' }) };
      return C;
    }
    const ONE = { ...CFG, tiles: '1', depth: 'fast' };                  // 1 výřez, 1 průchod = 1 část
    const runClient = async (client, extra = {}, signal = null) => {
      const log = [], parts = {}, raw = {}, failed = {}, events = [];
      const hooks = { client, tileImage, ignoreVisibility: true, idleMs: 120, sleep: async () => {},
        onRaw: async (k, rec) => { log.push('raw:' + k); raw[k] = rec; }, onPart: async (k, rec) => { log.push('part:' + k); parts[k] = rec; },
        onFail: (k, e, info) => { failed[k] = { ...info, e }; }, onEvent: (t, i) => events.push({ type: t, ...i }), ...extra };
      let res = null, err = null;
      try { res = await AI.analyze(sheet, ONE, null, signal, hooks); } catch (e) { err = e; }
      return { res, err, log, parts, raw, failed, events, calls: client.calls };
    };

    /* 12 vypršení času: proud se zasekne → po idleMs pokus ukončen a zopakován */
    c = await runClient(fakeClient((n) => n === 0 ? { kind: 'stall' } : null));
    ok('12 zaseknutý proud (timeout) → ukončen hlídáním, zopakován, část přečtena', !c.err && c.res.usage.failed === 0 && c.calls === 2 && c.events.some(e => e.type === 'retry' && /zasekl/.test(e.error.message)),
      c.err ? c.err.message : `volání ${c.calls}, ${c.events.map(e => e.type).join(',')}`);
    scen.push(['12 zaseknutý proud (timeout)', c.err ? 'chyba' : '1/1', c.calls, 'hlídání nečinnosti']);

    /* 13 useknutí na max_tokens: odpověď uložena PŘED zpracováním, zachráněné prvky použity, NEplatí se znovu */
    c = await runClient(fakeClient(() => ({ text: cut, stop: 'max_tokens' })));
    ok('13 max_tokens: surová odpověď uložena dřív než zpracovaná část', c.log.join() === 'raw:all:0,part:all:0' && c.raw['all:0'].stop === 'max_tokens', c.log.join());
    ok('13 max_tokens: použity 3 hotové prvky, 1 volání, upozornění', !c.err && c.calls === 1 && c.parts['all:0'].truncated === 'max_tokens' && c.res.truncatedKeys.length === 1 &&
      c.res.result.texts.length === 3 && /useknut/.test(c.res.result.warnings[0]), c.err ? c.err.message : `${c.res.result.texts.length} textů, ${c.res.result.warnings[0].slice(0, 60)}`);
    scen.push(['13 useknutí max_tokens (zachranitelné)', '1/1 (useknutá)', c.calls, '3 prvky zachráněny']);
    c = await runClient(fakeClient(() => ({ text: '{"texts": [{"text": "x', stop: 'max_tokens' })));
    ok('13b max_tokens bez použitelných dat → část chybí (jediná → chyba partial), NEopakuje se, odpověď uložena', c.err && c.err.partial && c.calls === 1 && c.raw['all:0'] && c.raw['all:0'].stop === 'max_tokens' && /useknut/.test(c.failed['all:0'].message),
      `volání ${c.calls}, ${c.failed['all:0'] && c.failed['all:0'].message}`);
    scen.push(['13b useknutí bez dat', '0/1', c.calls, 'neopakuje se']);

    /* 14 odmítnutí */
    c = await runClient(fakeClient(() => ({ text: '', stop: 'refusal' })));
    ok('14 refusal → část chybí, neopakuje se, tokeny započtené, záznam uložen', c.err && c.calls === 1 && c.failed['all:0'] && c.failed['all:0'].e.refusal && c.failed['all:0'].e.usage.output_tokens === 1000 && c.raw['all:0'].stop === 'refusal',
      `volání ${c.calls}, ${c.failed['all:0'] && c.failed['all:0'].message}`);
    scen.push(['14 odmítnutí (refusal)', '0/1', c.calls, 'neopakuje se']);

    /* 15 vadný JSON: zachranitelný → použit bez opakování; nezachranitelný → 1 oprava v zadání */
    c = await runClient(fakeClient(() => ({ text: FULL5.replace('"T2"', '"T2" "') })));
    ok('15 poškozený JSON (zachranitelný) → použito, 1 volání', !c.err && c.calls === 1 && c.res.usage.failed === 0 && c.res.result.texts.length >= 2, c.err ? c.err.message : `${c.res.result.texts.length} textů, volání ${c.calls}`);
    c = await runClient(fakeClient((n) => n === 0 ? { text: 'Bohužel nejde.' } : null));
    ok('15b bez JSON → 1 opakování s upozorněním na formát, pak přečteno', !c.err && c.calls === 2 && c.res.usage.failed === 0, c.err ? c.err.message : `volání ${c.calls}`);
    scen.push(['15 vadný JSON', '1/1', 1, 'zachráněno bez placení']);

    /* 16 síť spadne uprostřed proudu: rozepsaný text uložen; opakování uspěje → použita celá odpověď */
    c = await runClient(fakeClient((n) => n === 0 ? { kind: 'net', partial: cut } : null));
    ok('16 výpadek uprostřed odpovědi → rozepsaný text uložen, opakováním přečteno celé', !c.err && c.calls === 2 && c.res.result.texts.length === 5 && c.log[0] === 'raw:all:0',
      c.err ? c.err.message : `${c.log.join()}, ${c.res.result.texts.length} textů`);
    c = await runClient(fakeClient((n) => n === 0 ? { kind: 'net', partial: cut } : { kind: 'err', error: new TypeError('Load failed') }), { maxAttempts: 3 });
    ok('16b výpadek trvá → použije se rozepsaná zaplacená odpověď (3 prvky) místo ztráty', !c.err && c.res.usage.failed === 0 && c.parts['all:0'].truncated === 'interrupted' && c.res.result.texts.length === 3 && c.events.some(e => e.type === 'salvaged'),
      c.err ? c.err.message : `${c.res.result.texts.length} textů, ${c.events.map(e => e.type).join(',')}`);
    scen.push(['16 výpadek sítě uprostřed proudu', '1/1', 3, 'rozepsaná odpověď zachráněna']);

    /* 17 HTTP 500 a 529 přes skutečnou cestu SDK, offline uprostřed čtení */
    c = await runClient(fakeClient((n) => n === 0 ? { kind: 'err', error: apiErr(500, 'api_error') } : n === 1 ? { kind: 'err', error: apiErr(529, 'overloaded_error', 1) } : null));
    ok('17 500 + 529 → opakováno, přečteno', !c.err && c.calls === 3 && c.res.usage.failed === 0, c.err ? c.err.message : `volání ${c.calls}`);
    let online = true;
    Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => online });
    s = makeSim(null, { onPart: () => { if (Object.keys(s.parts).length === 6) online = false; } });
    const p17 = run(s);
    await new Promise(res => setTimeout(res, 400));
    const offCalls = s.calls.length;
    await new Promise(res => setTimeout(res, 300));
    const offCalls2 = s.calls.length;
    online = true; window.dispatchEvent(new Event('online'));
    r = await p17;
    delete navigator.onLine;
    ok('17b offline uprostřed čtení → nic se neposílá, po připojení dokončeno, každá část jednou', offCalls === offCalls2 && offCalls < N && !r.err && r.res.usage.failed === 0 && s.calls.length === N && new Set(s.calls).size === N,
      `offline: ${offCalls} → ${offCalls2} volání, celkem ${s.calls.length}`);
    note('17b offline uprostřed → připojení', r, s, `během offline ${offCalls2 - offCalls} volání`);

    /* 18 pád mezi uložením odpovědi a zpracováním → navázání ji zpracuje ZDARMA */
    s = makeSim(null);
    const rawSaved = {};
    s.hooks.onRaw = async (k, rec) => { rawSaved[k] = rec; };
    s.hooks.onPart = async (k, rec) => { if (k !== 'all:5') s.parts[k] = rec; };      // all:5 „spadlo“ před uložením části
    await run(s);
    const s18 = makeSim(null, { saved: { ...s.parts } });
    s18.hooks.savedRaw = { 'all:5': rawSaved['all:5'] };
    const r18 = await run(s18);
    ok('18 uložená surová odpověď bez části → při navázání zpracována bez volání API', !r18.err && s18.calls.length === 0 && r18.res.usage.failed === 0 && s18.parts['all:5'] && r18.res.salvaged === 1,
      r18.err ? r18.err.message : `volání ${s18.calls.length}, ze surové ${r18.res.salvaged}`);
    note('18 navázání ze surové odpovědi', r18, s18);

    /* 19 plné úložiště: uložení selže → čtení se zastaví (neplatí dál), navázání dokončí jen zbytek */
    s = makeSim(null, { delay: 3 });
    let puts = 0;
    // jako aplikace: část jde nejdřív do paměti (project.read.parts, záchrana v localStorage), pak zápis do IndexedDB selže
    s.hooks.onPart = async (k, rec) => { s.parts[k] = rec; if (++puts > 7) throw Object.assign(new Error('QuotaExceededError: úložiště plné'), { name: 'QuotaExceededError' }); };
    r = await run(s);
    await new Promise(res => setTimeout(res, 50));
    const callsQ = s.calls.length, inMem = Object.keys(s.parts).length;
    ok('19 plné úložiště → chyba storage, další části se už neposílají (doběhnou jen rozběhnuté)', r.err && r.err.storage && r.err.partial && callsQ <= 7 + 3 && inMem === callsQ,
      r.err ? `${r.err.message.slice(0, 50)}… volání ${callsQ}, v paměti ${inMem}` : 'bez chyby');
    const s19 = makeSim(null, { saved: { ...s.parts } });
    const r19 = await run(s19);
    ok('19 po uvolnění místa: dokončení nevolá žádnou zaplacenou část znovu', !r19.err && s19.calls.every(k => !s.parts[k]) && s19.calls.length === N - callsQ, r19.err ? r19.err.message : `voláno ${s19.calls.length} = ${N} − ${callsQ}`);
    note('19 plné úložiště po 7 uloženích', r, s, `zastaveno po ${callsQ} voláních, vše zaplacené v paměti`);
    note('19b → dokončení', r19, s19);
    s = makeSim(null);
    s.hooks.onRaw = async () => { throw new Error('QuotaExceededError'); };
    r = await run(s);
    ok('19c selže už uložení surové odpovědi → stop po první vlně (≤ 3 volání)', r.err && r.err.storage && s.calls.length <= 3, `volání ${s.calls.length}`);

    /* 20 pád jádra / nedostatek paměti: obrázky se připravují před placením */
    s = makeSim(null);
    let tiles20 = 0;
    s.hooks.tileImage = async (tile, side) => { if (++tiles20 === 4) throw Object.assign(new Error('Výpočetní jádro spadlo (pravděpodobně nedostatek paměti)'), { crashed: true, memory: true }); return tileImage(tile, side); };
    r = await run(s);
    ok('20 pád jádra při přípravě obrázků → chyba preflight, 0 placených volání', r.err && r.err.preflight && r.err.crashed && s.calls.length === 0, r.err ? `${r.err.message.slice(0, 60)} | volání ${s.calls.length}` : 'bez chyby');
    s = makeSim(null);
    let prepared = 0, crashedAfter = false;
    s.hooks.tileImage = async (tile, side) => { if (prepared >= 13) { crashedAfter = true; throw Object.assign(new Error('Výpočetní jádro neběží'), { crashed: true }); } prepared++; return tileImage(tile, side); };
    r = await run(s);
    ok('20b jádro spadne uprostřed čtení → nevadí (obrázky připravené předem), vše přečteno', !r.err && r.res.usage.failed === 0 && !crashedAfter && prepared === 13, r.err ? r.err.message : `připraveno ${prepared}`);
    note('20 pád jádra při přípravě', { err: { message: 'preflight – 0 zaplaceno' } }, { calls: [] });

    /* 21 dávka: vypršení, chyba části, výpadek sítě po odeslání (dávka nesmí vzniknout dvakrát), uložení čísla selže */
    function fakeBatches2(opt = {}) {
      const store = new Map(); let n = 0;
      const api = { created: [],
        create: async ({ requests }) => {
          const id = 'msgbatch_' + (++n); api.created.push({ id, n: requests.length });
          store.set(id, { requests, polls: 0, created_at: new Date().toISOString() });
          if (opt.netAfterCreate && api.created.length === 1) throw new TypeError('Load failed');      // server dávku přijal, odpověď se ztratila
          return { id, processing_status: 'in_progress' };
        },
        list: async () => ({ data: [...store.entries()].map(([id, b]) => ({ id, created_at: b.created_at, processing_status: 'in_progress', request_counts: { processing: b.requests.length } })) }),
        retrieve: async (id) => { const b = store.get(id); b.polls++; const end = b.polls > 1; return { id, processing_status: end ? 'ended' : 'in_progress', request_counts: { processing: end ? 0 : b.requests.length, succeeded: end ? b.requests.length : 0 } }; },
        results: async (id) => { const b = store.get(id); return (async function* () {
          for (const rq of b.requests) {
            const k = rq.custom_id.replace('_', ':');
            if (opt.expired && opt.expired(k)) { yield { custom_id: rq.custom_id, result: { type: 'expired' } }; continue; }
            if (opt.errored && opt.errored(k)) { yield { custom_id: rq.custom_id, result: { type: 'errored', error: { type: 'error', error: { type: 'overloaded_error', message: 'Overloaded' } } } }; continue; }
            yield { custom_id: rq.custom_id, result: { type: 'succeeded', message: { model: 'sim', stop_reason: opt.maxTok && opt.maxTok(k) ? 'max_tokens' : 'end_turn', usage: { input_tokens: 100, output_tokens: 100 },
              content: [{ type: 'text', text: opt.maxTok && opt.maxTok(k) ? cut : J({ texts: [{ text: k, x: 50, y: 50, category: 'label', confidence: 'high' }], drawing: DRAW }) }] } } };
          } })(); },
      };
      return api;
    }
    const runB = async (bc, extra = {}) => {
      const parts = {}, raw = {}, failed = {}, batch = {}, events = [];
      const hooks = { tileImage, batchClient: bc, ignoreVisibility: true, pollMs: 1, batch, sleep: async () => {},
        onRaw: async (k, rec) => { raw[k] = rec; }, onPart: async (k, rec) => { parts[k] = rec; }, onFail: (k, e, info) => { failed[k] = info.message; },
        onBatch: async (ph, info) => { if (info) batch[ph] = info; else delete batch[ph]; }, onEvent: (t, i) => events.push({ type: t, ...i }), ...extra };
      let res = null, err = null;
      try { res = await AI.analyze(sheet, { ...CFG, batch: true }, null, null, hooks); } catch (e) { err = e; }
      return { res, err, parts, raw, failed, batch, events };
    };
    let B = fakeBatches2({ expired: (k) => k === 'all:2', errored: (k) => k === 'all:6' });
    let rb = await runB(B);
    ok('21 dávka: vypršení a chyba části → ostatní uložené, 2 části chybí a jdou dočíst', !rb.err && rb.res.failedKeys.sort().join() === 'all:2,all:6' && Object.keys(rb.parts).length === N - 2 && /vypršela/.test(rb.failed['all:2']),
      rb.err ? rb.err.message : `${rb.res.failedKeys.join()} | ${rb.failed['all:2']}`);
    const B21 = fakeBatches2();
    const rb2 = await runB(B21, { saved: rb.parts });
    ok('21 dávka: dočtení pošle jen 2 chybějící části', !rb2.err && B21.created.reduce((a, b) => a + b.n, 0) === 2 && rb2.res.usage.failed === 0, `odesláno ${B21.created.map(b => b.n).join(' + ')}`);
    scen.push(['21 dávka: vypršení + chyba části → dočtení', `${N - 2}/${N} → ${N}/${N}`, B.created.reduce((a, b) => a + b.n, 0) + ' + 2', '']);
    B = fakeBatches2({ netAfterCreate: true });
    rb = await runB(B);
    ok('21b výpadek sítě po odeslání dávky → dávka převzata ze seznamu, NEodeslána dvakrát', !rb.err && B.created.length === 2 && B.created[0].n === 13 && rb.events.some(e => e.type === 'batch_adopted') && rb.res.usage.failed === 0,
      rb.err ? rb.err.message : `odesláno dávek ${B.created.length} (${B.created.map(b => b.n).join(' + ')}), ${rb.events.map(e => e.type).join(',')}`);
    scen.push(['21b dávka: síť spadla po odeslání', `${N}/${N}`, B.created.map(b => b.n).join(' + '), 'převzata, ne dvakrát']);
    B = fakeBatches2({ maxTok: (k) => k === 'all:3' });
    rb = await runB(B);
    ok('21c dávka: useknutá část → surová uložena, zachráněné prvky použity', !rb.err && rb.raw['all:3'] && rb.parts['all:3'] && rb.parts['all:3'].truncated && rb.res.usage.failed === 0, rb.err ? rb.err.message : '');
    B = fakeBatches2();
    rb = await runB(B, { onBatch: async () => { throw new Error('QuotaExceededError'); } });
    ok('21d dávka: číslo dávky nejde uložit → čeká se dál, výsledky vyzvednuty (nic se neztratí)', !rb.err && rb.res.usage.failed === 0 && B.created.length === 2 && rb.events.some(e => e.type === 'save_failed'), rb.err ? rb.err.message : '');
    B = fakeBatches2();
    let bp = 0;
    rb = await runB(B, { onPart: async (k, rec) => { if (++bp > 5) throw new Error('QuotaExceededError'); } });
    ok('21e dávka: uložení části selže → stop, číslo dávky zůstane (vyzvednutí znovu zdarma)', rb.err && rb.err.storage && rb.batch[1] && B.created.length === 1, rb.err ? `${rb.err.message.slice(0, 40)} | dávka ${J(rb.batch)}` : 'bez chyby');

    /* 22 předběžná kontrola klíče (zdarma) */
    const pk = async (cfgX, client, hooksX = {}) => AI.preflightKey({ ...CFG, ...cfgX }, { client, ...hooksX });
    const okC = { models: { retrieve: async () => ({ id: 'x' }) } };
    const errC = (e) => ({ models: { retrieve: async () => { throw e; } } });
    ok('22 klíč chybí / špatný tvar → stop bez sítě', (await pk({ apiKey: '' }, okC)).kind === 'key' && (await pk({ apiKey: 'abc' }, okC)).kind === 'key');
    ok('22 platný klíč → ok', (await pk({ apiKey: 'sk-ant-api03-xxxxxxxxxxxx' }, okC)).ok);
    ok('22 401 → klíč nefunguje', (await pk({ apiKey: 'sk-ant-api03-xxxxxxxxxxxx' }, errC(apiErr(401, 'authentication_error')))).kind === 'key');
    ok('22 Load failed → bez spojení', (await pk({ apiKey: 'sk-ant-api03-xxxxxxxxxxxx' }, errC(new TypeError('Load failed')))).kind === 'net');
    ok('22 429 při kontrole → pokračovat (čtení si počká)', (await pk({ apiKey: 'sk-ant-api03-xxxxxxxxxxxx' }, errC(apiErr(429, 'rate_limit_error')))).ok);
    online = false; Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => online });
    ok('22 offline → bez spojení, nic se neposílá', (await pk({ apiKey: 'sk-ant-api03-xxxxxxxxxxxx' }, errC(new Error('nemělo se volat')))).kind === 'net');
    delete navigator.onLine;
    const tk = await AI.testKey({ ...CFG, apiKey: 'abc' });
    ok('22 „Ověřit klíč“ se špatným tvarem → odpověď bez dotazu na server', !tk.ok && /tvar/.test(tk.text), tk.text);

    /* 23. naučené výstupní tokeny (odhad ceny) nekazí simulace ani testy */
    {
      const KEY = 'vykresy.outtok', bak = localStorage.getItem(KEY);
      localStorage.removeItem(KEY);
      AI.recordUsage({ 'all:0': { usage: { output_tokens: 1500 }, model: 'sim' }, 'all:1': { usage: { output_tokens: 1500 }, model: 'simulace' },
        'all:2': { usage: { output_tokens: 9000 }, model: 'claude-opus-5-5' } }, CFG);
      const st = JSON.parse(localStorage.getItem(KEY) || '{}'), v = Object.values(st)[0] || {};
      ok('23 do odhadu ceny se počítají jen odpovědi skutečného modelu', v.n === 1 && v.sum === 9000, JSON.stringify(st));
      if (bak === null) localStorage.removeItem(KEY); else localStorage.setItem(KEY, bak);
    }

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
