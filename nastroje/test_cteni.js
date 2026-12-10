/* Test čtení po výřezech bez API: AI.analyze s podvrženým voláním Claude.
   Odpovědi se vyrábějí z „pravdy“ (nastroje/test_cteni_pravda.json) oříznutím na výřezy –
   tak, jak by je vrátil Claude: kusy zdí/čar/šraf u okraje, kóty s číslem mimo výřez jako "?",
   useknuté texty, šum souřadnic, vynechané prvky, chybné a neplatné odpovědi.
   Výsledek: tabulka v nastroje/test_cteni.html a window.TEST_VYSLEDEK (pro automatickou kontrolu). */
'use strict';
(async () => {
  const out = document.getElementById('out');
  const rows = [], fails = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, detail]); if (!cond) fails.push(name + (detail ? ` (${detail})` : '')); };
  try {
    const raw = await (await fetch('test_cteni_pravda.json', { cache: 'no-store' })).json();
    delete raw._test;
    const truth = AI.toResult(raw);
    // čáry: osa přes celou šířku listu (víc výřezů) + krátká odkazová čára
    truth.lines = [{ kind: 'axis', x1: 600, y1: 1500, x2: 4400, y2: 1500 }, { kind: 'leader', x1: 3000, y1: 3200, x2: 3150, y2: 3080 }];
    const sheet = { w: 420 / 25.4 * 300, h: 297 / 25.4 * 300, dpi: 300 };
    const W = sheet.w, H = sheet.h;
    const G = AI._geo;
    const norm = (s) => String(s || '').toLowerCase().replace(/[\s.,:;–—-]+/g, '');

    /* ---------- jednotkové testy ---------- */
    const n1 = AI.normalize({ x: '12,5', y: 3, text: 'A', category: 'xyz', confidence: 'high' }, AI.SCHEMA.properties.texts.items);
    ok('normalize: číslo jako text „12,5“, chybějící úhel a výška → výchozí', n1 && n1.x === 12.5 && n1.angle_deg === 0 && n1.height_px === 0);
    ok('normalize: neznámá kategorie → other', n1 && n1.category === 'other');
    ok('normalize: šrafa se 2 body se zahodí', AI.normalize({ polygon: [[0, 0], [1, 1]], pattern: 'brick' }, AI.SCHEMA.properties.hatch_regions.items) === null);
    const h2 = AI.normalize({ polygon: [{ x: 0, y: 0 }, [10, '0'], [10, 10], ['x', 5]], pattern: 'beton' }, AI.SCHEMA.properties.hatch_regions.items);
    ok('normalize: body {x,y} i ["10","0"], neplatný bod vypuštěn, neznámý vzor → other', h2 && h2.polygon.length === 3 && h2.pattern === 'other' && h2.angle_deg === null);
    ok('normalize: izolace bez polyline se zahodí', AI.normalize({ kind: 'thermal', label: 'x' }, AI.SCHEMA.properties.insulation.items) === null);
    const r0 = AI.toResult(AI.parseJson('Zde je výsledek:\n```json\n{"levels":[{"text":"±0,000","value_m":"0","x":1,"y":2}],"walls":"nic"}\n```'));
    ok('parseJson + toResult: text kolem JSON, chybějící klíče doplněny, špatný typ → []', r0.levels.length === 1 && r0.levels[0].value_m === 0 && Array.isArray(r0.walls) && r0.walls.length === 0 && Array.isArray(r0.hatch_regions));
    let threw = false; try { AI.toResult(AI.parseJson('[1,2]')); } catch (e) { threw = true; }
    ok('toResult: pole místo objektu → chyba', threw);
    ok('šablona obsahuje nová pole', /hatch_regions/.test(AI.TEMPLATE) && /insulation_thermal/.test(AI.TEMPLATE) && /value_m/.test(AI.TEMPLATE));
    const tl = AI.planTiles(W, H, 'auto', 300);
    const coreArea = tl.reduce((a, t) => a + (t.core.x1 - t.core.x0) * (t.core.y1 - t.core.y0), 0);
    ok('A3 automaticky → 12 výřezů 4×3, jádra pokrývají list', tl.length === 12 && Math.abs(coreArea - W * H) < 1, `${tl.length} výřezů, výřez ${Math.round(tl[5].w)}×${Math.round(tl[5].h)} px, překryv ${tl[0].overlap_mm} mm`);
    ok('A4 automaticky → 6 výřezů', AI.planTiles(297 / 25.4 * 300, 210 / 25.4 * 300, 'auto', 300).length === 6);
    const cp = G.clipPoly([[0, 0], [100, 0], [100, 100], [0, 100]], { x0: 50, y0: -10, x1: 200, y1: 60 });
    ok('clipPoly', cp.length === 4 && cp.every(p => p[0] >= 50 && p[1] <= 60));
    const tp = AI.transform({ polygon: [[10, 20]], polyline: [[1, 1]], spacing_px: 4 }, 2, 100, 50);
    ok('transform: polygon, polyline, spacing_px', tp.polygon[0][0] === 120 && tp.polygon[0][1] === 90 && tp.polyline[0][0] === 102 && tp.spacing_px === 8);
    const estRows = [];
    for (const depth of ['max', 'check', 'fast']) for (const model of ['claude-opus-5-5', 'claude-sonnet-5-5']) {
      const e = AI.estimate(sheet, { depth, tiles: 'auto', effort: 'high', model, maxImage: 2400 });
      estRows.push([depth, model, e.requests, Math.round(e.input / 1000), Math.round(e.output / 1000), e.minutes.toFixed(0), e.usd.toFixed(2)]);
    }
    const eMax = AI.estimate(sheet, { depth: 'max', tiles: 'auto', effort: 'high', model: 'claude-opus-5-5' });
    ok('odhad A3 nejdetailnější = 49 požadavků (1 + 12×3 + 12)', eMax.requests === 49, AI.describeEstimate(eMax));

    /* ---------- simulace Claude ---------- */
    function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }

    function makeSim(opt) {
      const R = rng(opt.seed || 7);
      const omitted = new Map();                 // ti → [{key, item}] vynechané v hlavních průchodech (v px výřezu)
      const calls = [];
      const tileImage = async (tile, maxSide) => {
        const x0 = Math.max(0, Math.trunc(tile.x)), y0 = Math.max(0, Math.trunc(tile.y));
        const x1 = Math.min(Math.round(W), Math.round(tile.x + tile.w)), y1 = Math.min(Math.round(H), Math.round(tile.y + tile.h));
        const w = x1 - x0, h = y1 - y0, s = Math.min(1, maxSide / Math.max(w, h));
        return { b64: '', x: x0, y: y0, w, h, scale: s, out_w: Math.round(w * s), out_h: Math.round(h * s) };
      };
      const call = async (job, t, text) => {
        calls.push({ pass: job.pass, ti: job.ti, len: text.length, text });
        const f = opt.faults && opt.faults(job);
        if (f === 'throw') throw new Error('Chyba API (529): Overloaded');
        if (f === 'nojson') return { text: 'Omlouvám se, tento výřez nedokážu zpracovat.', usage: { input_tokens: 3000, output_tokens: 20 } };
        if (f === 'empty') return { text: '{}', usage: { input_tokens: 3000, output_tokens: 5 } };
        const r = { x0: t.x, y0: t.y, x1: t.x + t.w, y1: t.y + t.h };
        const core = job.tile.core;
        const S = t.scale, X = (x) => (x - t.x) * S, Y = (y) => (y - t.y) * S;
        const nz = () => (R() - 0.5) * 4;
        const inside = (x, y, m = 0) => x >= r.x0 + m && x < r.x1 - m && y >= r.y0 + m && y < r.y1 - m;
        const keys = AI.PASSES[job.pass].keys;
        const res = {};
        const main = job.pass !== 'check';
        const put = (key, item) => {
          if (!keys.includes(key)) return;
          if (main && opt.omit && job.pass !== 'overview' && R() < opt.omit) {
            if (!omitted.has(job.ti)) omitted.set(job.ti, []);
            omitted.get(job.ti).push({ key, item });
            return;
          }
          if (main) (res[key] = res[key] || []).push(item);
        };
        const P = (p) => [X(p[0]) + nz(), Y(p[1]) + nz()];
        if (job.pass !== 'overview') {
          for (const w of truth.walls) {
            const c = G.clipSeg(w.x1, w.y1, w.x2, w.y2, r);
            if (c) put('walls', { ...w, x1: X(c[0]) + nz(), y1: Y(c[1]) + nz(), x2: X(c[2]) + nz(), y2: Y(c[3]) + nz(), thickness_px: w.thickness_px * S });
          }
          for (const o of truth.openings) {
            const mx = (o.x1 + o.x2) / 2, my = (o.y1 + o.y2) / 2;
            if (inside(mx, my)) put('openings', { ...o, x1: X(o.x1), y1: Y(o.y1), x2: X(o.x2), y2: Y(o.y2), hinge_x: o.hinge_x == null ? null : X(o.hinge_x), hinge_y: o.hinge_y == null ? null : Y(o.hinge_y), swing_x: o.swing_x == null ? null : X(o.swing_x), swing_y: o.swing_y == null ? null : Y(o.swing_y) });
          }
          for (const d of truth.dimensions) {
            const c = G.clipSeg(d.x1, d.y1, d.x2, d.y2, r);
            if (!c) continue;
            const e = { ...d, x1: X(c[0]) + nz(), y1: Y(c[1]) + nz(), x2: X(c[2]) + nz(), y2: Y(c[3]) + nz(), text_x: X(d.text_x), text_y: Y(d.text_y) };
            if (inside(d.text_x, d.text_y, 40)) {
              if (opt.conflict && !(d.text_x >= core.x0 && d.text_x < core.x1 && d.text_y >= core.y0 && d.text_y < core.y1) && job.ti % 2) {
                e.value_text = String(d.value_text).replace(/^\d/, (x) => String((+x + 1) % 10)); e.value_mm = null; e.confidence = 'low';
              }
              put('dimensions', e);
            } else put('dimensions', { ...e, value_text: '?', value_mm: null, text_x: (e.x1 + e.x2) / 2, text_y: (e.y1 + e.y2) / 2, confidence: 'low' });
          }
          for (const l of truth.levels) if (inside(l.x, l.y, 30)) put('levels', { ...l, x: X(l.x) + nz(), y: Y(l.y) + nz() });
          for (const tx of truth.texts) {
            if (inside(tx.x, tx.y, 80)) put('texts', { ...tx, x: X(tx.x) + nz(), y: Y(tx.y) + nz(), height_px: tx.height_px * S });
            else if (inside(tx.x, tx.y)) {             // u okraje: useknutý text
              const half = tx.text.slice(0, Math.ceil(tx.text.length / 2));
              put('texts', { ...tx, text: half, x: X(tx.x) - 20, y: Y(tx.y), confidence: 'low', height_px: tx.height_px * S });
            }
          }
          for (const rm of truth.rooms) if (inside(rm.label_x, rm.label_y, 60)) put('rooms', { ...rm, label_x: X(rm.label_x), label_y: Y(rm.label_y) });
          for (const hh of truth.hatch_regions) {
            const c = G.clipPoly(hh.polygon, r);
            if (c.length >= 3) put('hatch_regions', { ...hh, polygon: c.map(P), spacing_px: hh.spacing_px == null ? null : hh.spacing_px * S });
          }
          for (const z of truth.insulation) for (const pc of G.clipPolyline(z.polyline, r)) put('insulation', { ...z, polyline: pc.map(P), thickness_px: z.thickness_px == null ? null : z.thickness_px * S });
          for (const l of truth.lines) {
            const c = G.clipSeg(l.x1, l.y1, l.x2, l.y2, r);
            if (c) put('lines', { ...l, x1: X(c[0]) + nz(), y1: Y(c[1]) + nz() * 0.3, x2: X(c[2]) + nz(), y2: Y(c[3]) + nz() * 0.3 });
          }
          for (const u of truth.unreadable) if (inside((u.x0 + u.x1) / 2, (u.y0 + u.y1) / 2)) put('unreadable', { ...u, x0: X(u.x0), y0: Y(u.y0), x1: X(u.x1), y1: Y(u.y1) });
          for (const a of truth.axes) {                 // osa: kus ve výřezu; označení jen tam, kde je vidět kroužek
            const c = G.clipSeg(a.x1, a.y1, a.x2, a.y2, r);
            if (!c) continue;
            const bIn = a.bubble_x != null && inside(a.bubble_x, a.bubble_y);
            put('axes', { label: bIn ? a.label : '', x1: X(c[0]) + nz() * 0.3, y1: Y(c[1]) + nz() * 0.3, x2: X(c[2]) + nz() * 0.3, y2: Y(c[3]) + nz() * 0.3,
              bubble_x: bIn ? X(a.bubble_x) : null, bubble_y: bIn ? Y(a.bubble_y) : null });
          }
          for (const e of truth.element_marks) if (inside(e.x, e.y, 40)) put('element_marks', { ...e, x: X(e.x) + nz(), y: Y(e.y) + nz(), leader_x: e.leader_x == null ? null : X(e.leader_x), leader_y: e.leader_y == null ? null : Y(e.leader_y) });
          for (const n of truth.notes) {                // blok celý ve výřezu → celý, jinak useknutý
            const full = inside(n.x0, n.y0) && inside(n.x1 - 1, n.y1 - 1);
            const cx0 = Math.max(n.x0, r.x0), cy0 = Math.max(n.y0, r.y0), cx1 = Math.min(n.x1, r.x1), cy1 = Math.min(n.y1, r.y1);
            if (cx1 <= cx0 || cy1 <= cy0) continue;
            put('notes', { ...n, text: full ? n.text : n.text.split('\n').slice(0, 2).join('\n'), x0: X(cx0), y0: Y(cy0), x1: X(cx1), y1: Y(cy1) });
          }
        }
        if (keys.includes('drawing')) res.drawing = job.pass === 'overview' || job.ti === 0 ? truth.drawing : { ...truth.drawing, title: '', scale_text: '', scale_denominator: null };
        const tb = truth.title_block_bbox;
        const tbIn = job.pass === 'overview' || (tb && inside(tb.x0, tb.y0) && inside(tb.x1 - 1, tb.y1 - 1));
        if (keys.includes('title_block') && tbIn) res.title_block = truth.title_block;
        if (keys.includes('title_block_bbox') && tbIn && tb) res.title_block_bbox = { x0: X(tb.x0), y0: Y(tb.y0), x1: X(tb.x1), y1: Y(tb.y1) };
        if (job.pass === 'overview') res.rooms = truth.rooms.map(rm => ({ ...rm, label_x: X(rm.label_x) + 3, label_y: Y(rm.label_y) + 3 }));
        if (keys.includes('warnings') && (job.pass === 'overview' || job.pass === 'dims')) res.warnings = truth.warnings;
        if (job.pass === 'check') {
          for (const { key, item } of (omitted.get(job.ti) || [])) (res[key] = res[key] || []).push(item);
          // Claude občas zopakuje už nalezené – musí se odstranit jako duplicita
          const found = job.found && job.found.dimensions;
          if (found && found.length) {
            const f0 = found[0];
            (res.dimensions = res.dimensions || []).push({ value_text: f0[0], value_mm: null, x1: f0[1] + 2, y1: f0[2] + 1, x2: f0[3] + 1, y2: f0[4] - 2, text_x: (f0[1] + f0[3]) / 2, text_y: (f0[2] + f0[4]) / 2 - 10, confidence: 'medium' });
          }
        }
        if (f === 'fence') return { text: 'Výsledek čtení:\n```json\n' + JSON.stringify(res) + '\n```\nHotovo.', usage: { input_tokens: 3000, output_tokens: 4000 } };
        if (f === 'strings') {           // čísla jako texty, chybějící souřadnice, neplatné prvky
          const s = JSON.parse(JSON.stringify(res));
          for (const w of (s.walls || [])) { w.x1 = String(w.x1).replace('.', ','); w.thickness_px = undefined; }
          (s.walls = s.walls || []).push({ x1: 10, y1: 10, y2: 50, material: 'xyz' });          // chybí x2 → zahodit
          (s.hatch_regions = s.hatch_regions || []).push({ polygon: [[1, 1], [2, 2]], pattern: 'brick' });   // 2 body → zahodit
          (s.lines = s.lines || []).push('nesmysl');
          return { text: JSON.stringify(s), usage: { input_tokens: 3000, output_tokens: 4000 } };
        }
        return { data: res, usage: { input_tokens: 3000 + Math.round(text.length / 3), output_tokens: 5000, cache_read: 4500 }, model: 'simulace' };
      };
      return { call, tileImage, calls, sleep: async () => {}, ignoreVisibility: true };          // opakování po 529 bez skutečného čekání
    }

    /* ---------- porovnání s pravdou ---------- */
    function score(m) {
      const s = {};
      const used = new Set();
      let dimHit = 0, dimErr = 0;
      for (const d of truth.dimensions) {
        let best = -1, be = 1e9;
        m.dimensions.forEach((e, i) => {
          if (used.has(i) || norm(e.value_text) !== norm(d.value_text)) return;
          const err = Math.max(Math.min(Math.hypot(e.x1 - d.x1, e.y1 - d.y1) + Math.hypot(e.x2 - d.x2, e.y2 - d.y2), Math.hypot(e.x1 - d.x2, e.y1 - d.y2) + Math.hypot(e.x2 - d.x1, e.y2 - d.y1)) / 2, 0);
          if (err < 25 && err < be) { be = err; best = i; }
        });
        if (best >= 0) { used.add(best); dimHit++; dimErr = Math.max(dimErr, be); }
      }
      s.dims = [dimHit, truth.dimensions.length, m.dimensions.length - dimHit, dimErr];
      const match = (key, eq) => {
        const u = new Set(); let hit = 0;
        for (const t of truth[key]) { const i = m[key].findIndex((e, k) => !u.has(k) && eq(t, e)); if (i >= 0) { u.add(i); hit++; } }
        return [hit, truth[key].length, m[key].length - hit];
      };
      s.texts = match('texts', (t, e) => t.text === e.text && Math.hypot(t.x - e.x, t.y - e.y) < 30);
      s.rooms = match('rooms', (t, e) => t.number === e.number);
      s.levels = match('levels', (t, e) => t.text === e.text && Math.hypot(t.x - e.x, t.y - e.y) < 30);
      s.openings = match('openings', (t, e) => t.kind === e.kind && Math.hypot((t.x1 + t.x2 - e.x1 - e.x2) / 2, (t.y1 + t.y2 - e.y1 - e.y2) / 2) < 30);
      s.walls = match('walls', (t, e) => Math.min(Math.hypot(t.x1 - e.x1, t.y1 - e.y1) + Math.hypot(t.x2 - e.x2, t.y2 - e.y2), Math.hypot(t.x1 - e.x2, t.y1 - e.y2) + Math.hypot(t.x2 - e.x1, t.y2 - e.y1)) < 60);
      const area = (P) => Math.abs(P.reduce((a, p, i) => { const q = P[(i + 1) % P.length]; return a + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2;
      s.hatch = {};
      for (const h of truth.hatch_regions) s.hatch[h.pattern] = [area(h.polygon), 0, 0];
      for (const h of m.hatch_regions) { const a = s.hatch[h.pattern] || (s.hatch[h.pattern] = [0, 0, 0]); a[1] += area(h.polygon); a[2]++; }
      const len = (P) => P.slice(1).reduce((a, p, i) => a + Math.hypot(p[0] - P[i][0], p[1] - P[i][1]), 0);
      s.insul = {};
      for (const z of truth.insulation) s.insul[z.kind] = [len(z.polyline), 0, 0];
      for (const z of m.insulation) { const a = s.insul[z.kind] || (s.insul[z.kind] = [0, 0, 0]); a[1] += len(z.polyline); a[2]++; }
      s.axisCopies = m.lines.filter(l => l._from_axes).length;
      s.lines = m.lines.filter(l => !l._from_axes).map(l => `${l.kind}:${Math.round(Math.hypot(l.x2 - l.x1, l.y2 - l.y1))}`);
      s.axes = m.axes.map(a => `${a.label || '?'}:${Math.round(Math.hypot(a.x2 - a.x1, a.y2 - a.y1))}${a.bubble_x != null ? '◯' : ''}`);
      s.axesOk = m.axes.length === truth.axes.length && truth.axes.every(t => m.axes.some(a => a.label === t.label && a.bubble_x != null &&
        Math.abs(Math.hypot(a.x2 - a.x1, a.y2 - a.y1) - Math.hypot(t.x2 - t.x1, t.y2 - t.y1)) < 15));
      s.marks = match('element_marks', (t, e) => t.text === e.text && t.frame === e.frame && Math.hypot(t.x - e.x, t.y - e.y) < 30);
      s.notesOk = m.notes.length === truth.notes.length && m.notes.every((n, i) => n.text === truth.notes[i].text);
      const dual = m.dimensions.find(d => d.value_text === '1500(870)');
      s.dualOk = !!dual && dual.value_mm === 1500 && dual.value_alt_mm === 870;
      return s;
    }

    const scen = [];
    async function run(name, cfg, opt) {
      const sim = makeSim(opt);
      const prog = [];
      let res, err = null;
      try {
        res = await AI.analyze(sheet, { model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', ...cfg }, (d, t, txt) => prog.push([d, t, txt]), null, sim);
      } catch (e) { err = e; }
      const s = res ? score(res.result) : null;
      scen.push({ name, res, err, s, sim, prog });
      return { res, err, s, sim, prog };
    }

    // A: čisté odpovědi, zmenšené výřezy (scale < 1 → test přepočtu souřadnic)
    const A = await run('A čisté, 3 průchody + kontrola, zmenšené obrázky', { depth: 'max', maxImage: 1400 }, { seed: 1 });
    ok('A: bez chyby', !A.err, A.err && A.err.message);
    if (A.s) {
      ok('A: všechny kóty, žádná navíc', A.s.dims[0] === A.s.dims[1] && A.s.dims[2] === 0, `${A.s.dims[0]}/${A.s.dims[1]}, navíc ${A.s.dims[2]}, max. odchylka ${A.s.dims[3].toFixed(1)} px`);
      ok('A: všechny texty, žádné navíc ani useknuté', A.s.texts[0] === A.s.texts[1] && A.s.texts[2] === 0, `${A.s.texts[0]}/${A.s.texts[1]}, navíc ${A.s.texts[2]}`);
      ok('A: místnosti, výškové kóty, otvory bez duplicit', A.s.rooms[2] === 0 && A.s.rooms[0] === A.s.rooms[1] && A.s.levels[0] === A.s.levels[1] && A.s.levels[2] === 0 && A.s.openings[0] === A.s.openings[1] && A.s.openings[2] === 0,
        `místnosti ${A.s.rooms.join('/')}, výšky ${A.s.levels.join('/')}, otvory ${A.s.openings.join('/')}`);
      ok('A: zdi spojené přes výřezy', A.s.walls[0] === A.s.walls[1] && A.s.walls[2] === 0, `${A.s.walls[0]}/${A.s.walls[1]}, navíc ${A.s.walls[2]}`);
      const hatchOk = Object.entries(A.s.hatch).every(([, a]) => Math.abs(a[1] - a[0]) / a[0] < (a[0] > 50000 ? 0.03 : 0.12));   // úzký pás: šum ±2 px ≈ ±10 % plochy
      ok('A: plocha šraf = pravda ±3 % (úzký pás ±12 %), kusy bez překryvu', hatchOk, Object.entries(A.s.hatch).map(([k, a]) => `${k} ${(a[1] / a[0] * 100).toFixed(1)} % (${a[2]} kusů)`).join(', '));
      const insOk = Object.entries(A.s.insul).every(([, a]) => Math.abs(a[1] - a[0]) / a[0] < 0.03);
      ok('A: délka izolací = pravda ±3 %, kusy spojené', insOk && A.s.insul.thermal[2] === 1, Object.entries(A.s.insul).map(([k, a]) => `${k} ${(a[1] / a[0] * 100).toFixed(1)} % (${a[2]} kusů)`).join(', '));
      ok('A: osa přes 4 výřezy = 1 úsečka', A.s.lines.filter(x => x.startsWith('axis')).length === 1, A.s.lines.join(', '));
      ok('A: osy z axes zkopírovány i do lines (kompatibilita s Pythonem)', A.s.axisCopies === truth.axes.length, String(A.s.axisCopies));
      const r = A.res.result;
      ok('A: osy přes výřezy spojené, označení a kroužek zachovány', A.s.axesOk, A.s.axes.join(', '));
      ok('A: označení prvků (text, rámeček) bez duplicit', A.s.marks[0] === A.s.marks[1] && A.s.marks[2] === 0, A.s.marks.join('/'));
      ok('A: blok poznámek celý (useknutá část nahrazena)', A.s.notesOk, A.res.result.notes.map(n => n.text.replace(/\n/g, ' ⏎ ')).join(' | '));
      ok('A: dvojí kóta 1500(870): value_mm i value_alt_mm', A.s.dualOk);
      ok('A: razítko, měřítko, název', r.title_block.project === truth.title_block.project && r.drawing.scale_denominator === 100 && !!r.title_block_bbox, r.drawing.title);
      const prep = A.prog.filter(x => /Připravuji obrázky výřezů/.test(x[2])).length;   // [spolehlivost] příprava obrázků před placením
      A.prog = A.prog.filter(x => !/Připravuji obrázky výřezů/.test(x[2]));
      ok('A: obrázky všech výřezů připravené před prvním požadavkem', prep === 13, `${prep} obrázků`);
      ok('A: průběh hlášen po každé části', A.prog.length === 50 && A.prog[A.prog.length - 1][0] === 49, `${A.prog.length} hlášení, poslední: ${A.prog[A.prog.length - 1][2].replace('\n', ' | ')}`);
      ok('A: kontrola úplnosti dostala seznam nalezeného', A.sim.calls.filter(c => c.pass === 'check').every(c => /KONTROLA ÚPLNOSTI/.test(c.text) && c.text.length > 600),
        `seznam ${Math.round(Math.max(...A.sim.calls.filter(c => c.pass === 'check').map(c => c.len)) / 1000)} tis. znaků max.`);
    }

    // B: 20 % prvků vynecháno v hlavních průchodech, kontrola úplnosti je doplní
    const B = await run('B vynechávky 20 % + kontrola úplnosti', { depth: 'max' }, { seed: 2, omit: 0.2 });
    ok('B: bez chyby', !B.err, B.err && B.err.message);
    if (B.s) {
      ok('B: kontrola doplnila všechny kóty, duplicity odstraněny', B.s.dims[0] === B.s.dims[1] && B.s.dims[2] === 0, `${B.s.dims[0]}/${B.s.dims[1]}, navíc ${B.s.dims[2]}`);
      ok('B: texty, výšky, místnosti úplné bez duplicit', B.s.texts[0] === B.s.texts[1] && B.s.texts[2] === 0 && B.s.levels[0] === B.s.levels[1] && B.s.levels[2] === 0 && B.s.rooms[2] === 0,
        `texty ${B.s.texts.join('/')}, výšky ${B.s.levels.join('/')}, místnosti ${B.s.rooms.join('/')}`);
      // kusy z kontroly úplnosti mají vlastní šum ±2 px: přes 12 semínek (staré i nové pořadí částí) max. 4,9 % u velké plochy → mez 6 %
      const hatchOk = Object.entries(B.s.hatch).every(([, a]) => Math.abs(a[1] - a[0]) / a[0] < (a[0] > 50000 ? 0.06 : 0.12));   // úzký pás: šum ±2 px ≈ ±10 % plochy
      ok('B: šrafy úplné', hatchOk, Object.entries(B.s.hatch).map(([k, a]) => `${k} ${(a[1] / a[0] * 100).toFixed(1)} %`).join(', '));
    }
    // C: stejné vynechávky bez kontroly – ukazuje přínos kontroly úplnosti
    const C = await run('C vynechávky 20 % bez kontroly (rychlé čtení)', { depth: 'fast' }, { seed: 2, omit: 0.2 });
    ok('C: bez chyby (rychlé čtení: 13 požadavků)', !C.err && C.res.usage.requests === 13, C.s && `kóty ${C.s.dims[0]}/${C.s.dims[1]}, texty ${C.s.texts[0]}/${C.s.texts[1]}`);

    // D: chyby jednotlivých částí, neplatné odpovědi, rozporné čtení kót
    const D = await run('D chyby částí, neplatné odpovědi, rozpory', { depth: 'max' }, {
      seed: 3, conflict: true,
      faults: (j) => j.pass === 'dims' && j.ti === 0 ? 'fence' : j.pass === 'geom' && j.ti === 1 ? 'strings' : j.pass === 'text' && j.ti === 5 ? 'throw'
        : j.pass === 'dims' && j.ti === 10 ? 'nojson' : j.pass === 'check' && j.ti === 3 ? 'empty' : null,
    });
    ok('D: čtení doběhlo i přes chyby', !D.err, D.err && D.err.message);
    if (D.res) {
      const r = D.res.result;
      ok('D: 2 chybné části hlášeny v upozorněních', D.res.usage.failed === 2 && /2 z 49 částí čtení se nepodařilo/.test(r.warnings[0]), r.warnings[0]);
      ok('D: oblasti chybných částí v unreadable', r.unreadable.filter(u => /nepřečteno/.test(u.what)).length === 2);
      ok('D: rozporná čtení kót nahlášena, použito jistější', r.warnings.some(w => /přečtena různě/.test(w)) && D.s.dims[0] >= D.s.dims[1] - 4,
        `${r.warnings.filter(w => /přečtena různě/.test(w)).length}× rozpor, kóty ${D.s.dims[0]}/${D.s.dims[1]}, navíc ${D.s.dims[2]}`);
      ok('D: odpověď s textem a ```json přijata, chybné prvky zahozeny', r.walls.every(w => Number.isFinite(w.x2)) && r.hatch_regions.every(h => h.polygon.length >= 3));
    }
    // E: celý list bez dělení
    const E = await run('E celý list (1 výřez), nejdetailnější', { depth: 'max', tiles: '1', maxImage: 2400 }, { seed: 4 });
    ok('E: 1 výřez → 3 průchody + kontrola = 4 požadavky, vše přečteno', !E.err && E.res.usage.requests === 4 && E.s.dims[0] === E.s.dims[1] && E.s.texts[0] === E.s.texts[1],
      E.s && `kóty ${E.s.dims.slice(0, 3).join('/')}, texty ${E.s.texts.join('/')}`);
    // F: neplatný klíč → zastavit po první chybě
    const simF = makeSim({ seed: 5 });
    let nF = 0;
    const errF = await AI.analyze(sheet, { model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'max' }, null, null,
      { tileImage: simF.tileImage, ignoreVisibility: true, call: async () => { nF++; const e = new Error('Neplatný API klíč (401).'); e.fatal = true; throw e; } }).then(() => null, e => e);
    ok('F: neplatný klíč → chyba, další části se neposílají', errF && /401/.test(errF.message) && nF <= 3, `odesláno ${nF} požadavků`);
    // G: robustnost – 30 náhodných semínek, vynechávky 20 %, 9 i 16 výřezů
    const g = [];
    for (let seed = 10; seed < 40; seed++) {
      const tiles = seed % 2 ? '9' : '16';
      const sim = makeSim({ seed, omit: 0.2 });
      const r = await AI.analyze(sheet, { model: 'claude-opus-5-5', effort: 'high', tiles, depth: 'max' }, null, null, sim).then(x => score(x.result), e => ({ err: e.message }));
      g.push({ seed, tiles, ...r });
    }
    const gBad = g.filter(x => x.err || x.dims[0] !== x.dims[1] || x.dims[2] || x.texts[0] !== x.texts[1] || x.texts[2] || x.levels[2] || x.walls[2] || x.openings[2] || !x.axesOk || x.marks[0] !== x.marks[1] || x.marks[2] || !x.notesOk || !x.dualOk);
    ok('G: 30 semínek × (9|16 výřezů), vynechávky 20 % → vše úplné, bez duplicit', !gBad.length,
      gBad.length ? gBad.map(x => `semínko ${x.seed}/${x.tiles}: ${x.err || `kóty ${x.dims.slice(0, 3).join('/')}, texty ${x.texts.join('/')}, zdi ${x.walls.join('/')}, otvory ${x.openings.join('/')}`}`).join('; ') : `${g.length} běhů`);

    /* ---------- výpis ---------- */
    const esc = (s) => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    let html = `<h2 class="${fails.length ? 'bad' : 'ok'}">${fails.length ? 'SELHALO ' + fails.length : 'VŠE PROŠLO'} (${rows.length} kontrol)</h2>`;
    html += '<table><tr><th>kontrola</th><th>výsledek</th><th>podrobnosti</th></tr>' +
      rows.map(([n, c, d]) => `<tr><td>${esc(n)}</td><td class="${c ? 'ok' : 'bad'}">${c ? 'OK' : 'CHYBA'}</td><td style="text-align:left">${esc(d)}</td></tr>`).join('') + '</table>';
    html += '<h3>Odhad pro A3 (300 DPI, 12 výřezů, effort high)</h3><table><tr><th>čtení</th><th>model</th><th>požadavků</th><th>vstup tis.</th><th>výstup tis.</th><th>min</th><th>$</th></tr>' +
      estRows.map(r => `<tr>${r.map(v => `<td>${esc(v)}</td>`).join('')}</tr>`).join('') + '</table>';
    html += '<h3>Scénáře</h3><table><tr><th>scénář</th><th>kóty nalezeno/pravda/navíc</th><th>texty</th><th>výšky</th><th>zdi</th><th>šraf kusů</th><th>izolací kusů</th><th>upozornění</th></tr>' +
      scen.map(x => x.s ? `<tr><td>${esc(x.name)}</td><td>${x.s.dims.slice(0, 3).join('/')}</td><td>${x.s.texts.join('/')}</td><td>${x.s.levels.join('/')}</td><td>${x.s.walls.join('/')}</td>` +
        `<td>${x.res.result.hatch_regions.length}</td><td>${x.res.result.insulation.length}</td><td>${x.res.result.warnings.length}</td></tr>` : `<tr><td>${esc(x.name)}</td><td colspan="7" class="bad">${esc(x.err && x.err.message)}</td></tr>`).join('') + '</table>';
    html += `<h3>Ukázka zadání (kontrola úplnosti, scénář A)</h3><pre>${esc((A.sim.calls.find(c => c.pass === 'check') || {}).text || '').slice(0, 2500)}</pre>`;
    out.innerHTML = html;
    window.TEST_SCEN = scen; window.TEST_PRAVDA = truth; window.TEST_SIM = makeSim; window.TEST_SHEET = sheet;
    window.TEST_VYSLEDEK = { pass: !fails.length, fails, rows, estRows, scen: scen.map(x => ({ name: x.name, s: x.s, err: x.err && x.err.message })) };
    console.log(fails.length ? 'TEST ČTENÍ: SELHALO ' + fails.join('; ') : 'TEST ČTENÍ: VŠE PROŠLO');
  } catch (e) {
    out.innerHTML = `<pre class="bad">${e.stack || e}</pre>`;
    window.TEST_VYSLEDEK = { pass: false, fails: [String(e)], crash: e.stack };
    console.error(e);
  }
})();
