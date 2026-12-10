/* shoda.js – sloučení dvou a více čtení téhož listu (konsenzus) a porovnání dvou verzí
 *
 * Proč: jedno čtení Claudem občas špatně přečte číslici kóty nebo písmeno textu, něco vynechá nebo přidá.
 * Dvě nezávislá čtení se v takových chybách většinou neshodnou → shoda zvyšuje jistotu, rozdíl je
 * nejisté místo k ruční kontrole. Třetí čtení (celé nebo jen nejistých výřezů) rozhodne většinou.
 *
 * reads = [{data: výsledek čtení (px listu), cover: null | [{x0,y0,x1,y1}], id?}]
 *   cover = oblasti, které čtení pokrylo (dočtení jen některých výřezů); null = celý list.
 * Prvky s hodnotou (kóty, texty, místnosti, výšky, označení, otvory) se párují mezi čteními podle polohy
 * a porovnávají hodnotou. Kresba (zdi, šrafy, izolace, čáry, osy, poznámky…) se sjednotí přes AI.merge.
 * Nepotřebuje DOM ani síť – testuje se v nastroje/test_historie.html.
 */
'use strict';

const Shoda = (() => {
  const norm = (s) => String(s == null ? '' : s).toLowerCase().replace(/[\s.,:;–—-]+/g, '');
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const rank = { high: 3, medium: 2, low: 1 };
  const inRect = (p, r) => p[0] >= r.x0 && p[0] < r.x1 && p[1] >= r.y0 && p[1] < r.y1;
  const XK = ['x', 'x1', 'x2', 'text_x', 'label_x', 'hinge_x', 'swing_x', 'bubble_x', 'leader_x'];
  const YK = ['y', 'y1', 'y2', 'text_y', 'label_y', 'hinge_y', 'swing_y', 'bubble_y', 'leader_y'];

  const endsDist = (a, b) => Math.min(
    Math.max(dist([a.x1, a.y1], [b.x1, b.y1]), dist([a.x2, a.y2], [b.x2, b.y2])),
    Math.max(dist([a.x1, a.y1], [b.x2, b.y2]), dist([a.x2, a.y2], [b.x1, b.y1])));
  const mid = (o) => [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2];

  /** druhy prvků s hodnotou: poloha, míra vzdálenosti (vůči tol), hodnota k porovnání, popis pro člověka */
  const KINDS = {
    dimensions: { name: 'kóta', pos: mid, d: endsDist, k: 1,
      val: (d) => (d.value_text && d.value_text.trim() && d.value_text.trim() !== '?') ? norm(d.value_text) : (d.value_mm != null ? 'mm' + d.value_mm : ''),
      label: (d) => d.value_text || (d.value_mm != null ? d.value_mm + ' mm' : '?') },
    texts: { name: 'text', pos: (t) => [t.x, t.y], d: (a, b) => dist([a.x, a.y], [b.x, b.y]), k: 0.8, val: (t) => norm(t.text), label: (t) => t.text },
    rooms: { name: 'místnost', pos: (r) => [r.label_x, r.label_y], d: (a, b) => dist([a.label_x, a.label_y], [b.label_x, b.label_y]), k: 2,
      val: (r) => `${norm(r.number)}|${norm(r.name)}|${r.area_m2 == null ? '' : Math.round(r.area_m2 * 100)}`, label: (r) => `${r.number || ''} ${r.name || ''}${r.area_m2 != null ? ' ' + r.area_m2 + ' m²' : ''}`.trim() },
    levels: { name: 'výšková kóta', pos: (l) => [l.x, l.y], d: (a, b) => dist([a.x, a.y], [b.x, b.y]), k: 1.2, val: (l) => norm(l.text), label: (l) => l.text },
    element_marks: { name: 'označení', pos: (e) => [e.x, e.y], d: (a, b) => dist([a.x, a.y], [b.x, b.y]), k: 1, val: (e) => norm(e.text), label: (e) => e.text },
    openings: { name: 'otvor', pos: mid, d: (a, b) => dist(mid(a), mid(b)), k: 1.5, val: (o) => `${o.kind}|${norm(o.label)}`, label: (o) => `${{ door: 'dveře', double_door: 'dvoukřídlé dveře', window: 'okno', opening: 'otvor', gate: 'vrata' }[o.kind] || o.kind} ${o.label || ''}`.trim() },
  };
  const VALUE_KEYS = Object.keys(KINDS);

  const tolOf = (W, H) => Math.hypot(W, H) * 0.012;
  const covers = (r, p) => !r.cover || r.cover.some(c => inRect(p, c));

  /**
   * Shluky téhož prvku přes čtení: [{members: [{ri, it}], pos}]. Nejdřív se páruje se shodnou hodnotou
   * (do tol), zbytek podle polohy s přísnější mezí (to jsou rozdíly ve čtení téhož prvku).
   */
  function cluster(reads, key, tol) {
    const K = KINDS[key], T = tol * K.k;
    const cl = [];
    reads.forEach((r, ri) => {
      const items = ((r.data && r.data[key]) || []).filter(Boolean);
      const left = [];
      const taken = new Set();
      const pick = (it, same) => {
        let best = -1, bd = Infinity;
        cl.forEach((c, ci) => {
          if (taken.has(ci) || c.members.some(m => m.ri === ri)) return;
          const rep = c.members[0].it;
          if (same !== null && (K.val(rep) === K.val(it)) !== same) return;
          const d = K.d(rep, it);
          if (d < (same ? T : T * 0.6) && d < bd) { bd = d; best = ci; }
        });
        return best;
      };
      for (const it of items) {                         // 1) shodná hodnota
        const ci = pick(it, true);
        if (ci >= 0) { cl[ci].members.push({ ri, it }); taken.add(ci); } else left.push(it);
      }
      for (const it of left) {                          // 2) jiná hodnota, tatáž poloha
        const ci = pick(it, null);
        if (ci >= 0) { cl[ci].members.push({ ri, it }); taken.add(ci); } else { cl.push({ members: [{ ri, it }] }); taken.add(cl.length - 1); }
      }
    });
    for (const c of cl) c.pos = KINDS[key].pos(c.members[0].it);
    return cl;
  }

  /** průměr souřadnic členů (kóta: konce srovnat na stejnou orientaci) */
  function average(key, group) {
    const base = group.slice().sort((a, b) => (rank[b.it.confidence] || 2) - (rank[a.it.confidence] || 2))[0].it;
    const out = { ...base };
    if (group.length < 2) return out;
    const ref = group[0].it;
    const items = group.map(g => {
      if (key !== 'dimensions' && key !== 'openings') return g.it;
      const it = g.it;
      const flip = dist([it.x1, it.y1], [ref.x2, ref.y2]) + dist([it.x2, it.y2], [ref.x1, ref.y1]) < dist([it.x1, it.y1], [ref.x1, ref.y1]) + dist([it.x2, it.y2], [ref.x2, ref.y2]);
      return flip ? { ...it, x1: it.x2, y1: it.y2, x2: it.x1, y2: it.y1 } : it;
    });
    for (const k of XK.concat(YK)) {
      const v = items.map(i => i[k]).filter(x => typeof x === 'number' && Number.isFinite(x));
      if (v.length === items.length) out[k] = v.reduce((a, b) => a + b, 0) / v.length;
    }
    return out;
  }

  const addNote = (it, txt) => { if ('note' in it || it.value_text !== undefined) it.note = it.note ? `${it.note}; ${txt}` : txt; };
  const pct = (a, n) => `${a} z ${n}`;

  /**
   * Sloučení čtení. Vrací {result, stats}. stats.uncertain = [{key, x, y, why, label}] – místa k ruční
   * kontrole a k „dočtení“ (podle nich se vyberou výřezy).
   */
  function merge(reads, W, H, opts = {}) {
    reads = reads.filter(r => r && r.data);
    if (!reads.length) throw new Error('Není co sloučit.');
    const N = reads.length, tol = tolOf(W, H);
    const stats = { N, kinds: {}, uncertain: [], agree: 0, majority: 0, conflict: 0, single: 0, partial: 0 };
    const unread = [], warn = [];
    const out = {};
    for (const key of VALUE_KEYS) {
      const K = KINDS[key], st = stats.kinds[key] = { shoda: 0, vetsina: 0, spor: 0, jen_cast: 0, jedno: 0 };
      const res = [];
      for (const c of cluster(reads, key, tol)) {
        const cov = reads.map((r, ri) => ri).filter(ri => covers(reads[ri], c.pos) || c.members.some(m => m.ri === ri));
        const Nc = cov.length, sup = c.members.length;
        const groups = new Map();
        for (const m of c.members) { const v = K.val(m.it); if (!groups.has(v)) groups.set(v, []); groups.get(v).push(m); }
        const gs = [...groups.values()].sort((a, b) => b.length - a.length ||
          b.reduce((s, m) => s + (rank[m.it.confidence] || 2), 0) - a.reduce((s, m) => s + (rank[m.it.confidence] || 2), 0));
        const top = gs[0];
        const it = average(key, top);
        const where = { key, x: c.pos[0], y: c.pos[1], label: K.label(it) };
        if (Nc < 2) { st.jedno++; res.push(it); continue; }                 // jen jedno čtení pokrylo – beze změny
        if (gs.length === 1 && sup === Nc) {                                 // všechna čtení se shodla
          st.shoda++; stats.agree++;
          it.confidence = top.every(m => m.it.confidence === 'low') ? 'medium' : 'high';
        } else if (gs.length === 1) {                                        // hodnota stejná, ale některé čtení prvek nemá
          if (sup * 2 > Nc) { st.vetsina++; stats.majority++; if (it.confidence === 'low') it.confidence = 'medium'; }
          else {
            st.jen_cast++; stats.single++;
            it.confidence = 'low'; addNote(it, `jen v ${pct(sup, Nc)} čteních`);
            stats.uncertain.push({ ...where, why: `jen v ${pct(sup, Nc)} čteních` });
          }
        } else if (top.length * 2 > Nc) {                                    // většina rozhodla
          st.vetsina++; stats.majority++;
          const alt = gs.slice(1).map(g => K.label(g[0].it)).join(' / ');
          it.confidence = 'medium'; addNote(it, `většina ${top.length}:${Nc - top.length}, jinak „${alt}“`);
        } else {                                                             // spor – nerozhodnuto
          st.spor++; stats.conflict++;
          const vals = gs.map(g => `„${K.label(g[0].it)}“${g.length > 1 ? ` (${g.length}×)` : ''}`).join(' / ');
          it.confidence = 'low'; addNote(it, `čtení se liší: ${vals}`);
          const R = tol;
          unread.push({ x0: c.pos[0] - R, y0: c.pos[1] - R, x1: c.pos[0] + R, y1: c.pos[1] + R, what: K.name, note: `čtení se liší: ${vals}` });
          warn.push(`${K.name[0].toUpperCase() + K.name.slice(1)} přečtena různě: ${vals} – použito „${K.label(it)}“, zkontrolujte.`);
          stats.uncertain.push({ ...where, why: `čtení se liší: ${vals}` });
        }
        if (sup < N) stats.partial++;
        res.push(it);
      }
      out[key] = res;
    }
    // kresba a celkové údaje: sjednocení přes AI.merge (zdi spojí, šrafy/čáry/osy bez duplicit)
    const geo = AI.merge(reads.map(r => ({ kind: 'tile', tile: null, data: {
      ...r.data, dimensions: [], texts: [], rooms: [], levels: [], element_marks: [], openings: [],
      lines: (r.data.lines || []).filter(l => !l._from_axes), warnings: [],
    } })), W, H);
    const result = { ...geo, ...out };
    // nečitelná místa ze čtení; „nepřečteno“ (selhaná část) zahodit, když to místo přečetlo i jiné čtení
    const keep = geo.unreadable.filter(u => {
      if (!/^nepřečteno/.test(u.what || '')) return true;
      const p = [(u.x0 + u.x1) / 2, (u.y0 + u.y1) / 2];
      return reads.filter(r => covers(r, p)).length < 2;
    });
    for (const u of keep) stats.uncertain.push({ key: 'unreadable', x: (u.x0 + u.x1) / 2, y: (u.y0 + u.y1) / 2, label: u.what || '', why: u.note || 'nečitelné' });
    result.unreadable = keep.concat(unread);
    const readWarn = [...new Set(reads.flatMap(r => r.data.warnings || []))].filter(w => !/přečtena různě/.test(w) && !/částí čtení se nepodařilo/.test(w));
    const summary = `Sloučeno z ${N} čtení${reads.some(r => r.cover) ? ' (některá jen část listu)' : ''}: shoda ${stats.agree}, rozhodla většina ${stats.majority}, ` +
      `liší se ${stats.conflict} a jen v části čtení ${stats.single} (tato místa jsou označená ke kontrole).`;
    result.warnings = [summary, ...warn, ...readWarn];
    if (opts.keepIds !== false) result._shoda = { N, ids: reads.map(r => r.id || null), agree: stats.agree, majority: stats.majority, conflict: stats.conflict, single: stats.single };
    return { result, stats };
  }

  /** místa ke kontrole v jednom čtení (bez porovnání): nízká jistota a nečitelné oblasti */
  function uncertainOf(data) {
    const u = [];
    for (const key of VALUE_KEYS) for (const it of (data[key] || [])) {
      if (it.confidence !== 'low') continue;
      const p = KINDS[key].pos(it);
      u.push({ key, x: p[0], y: p[1], label: KINDS[key].label(it), why: 'nízká jistota' });
    }
    for (const b of (data.unreadable || [])) u.push({ key: 'unreadable', x: (b.x0 + b.x1) / 2, y: (b.y0 + b.y1) / 2, label: b.what || '', why: b.note || 'nečitelné' });
    return u;
  }

  /** výřezy (indexy podle AI.planTiles), v jejichž jádru leží nejistá místa */
  function tilesFor(points, sheet, tilesMode) {
    const tiles = AI.planTiles(sheet.w, sheet.h, tilesMode || 'auto', sheet.dpi || 300);
    const set = new Set();
    for (const p of points) {
      const i = tiles.findIndex(t => inRect([p.x, p.y], t.core));
      if (i >= 0) set.add(i);
    }
    return { tiles, focus: [...set].sort((a, b) => a - b) };
  }

  /**
   * Porovnání dvou verzí (a = starší, b = novější). Prvky s hodnotou: změněné / jen v a / jen v b;
   * ostatní druhy: počty.
   */
  function diff(a, b, W, H) {
    const tol = tolOf(W, H);
    const out = { kinds: {}, counts: {}, total: { same: 0, changed: 0, onlyA: 0, onlyB: 0 } };
    for (const key of VALUE_KEYS) {
      const K = KINDS[key];
      const d = out.kinds[key] = { name: K.name, same: 0, changed: [], onlyA: [], onlyB: [] };
      for (const c of cluster([{ data: a }, { data: b }], key, tol)) {
        const A = c.members.find(m => m.ri === 0), B = c.members.find(m => m.ri === 1);
        const pos = { x: c.pos[0], y: c.pos[1] };
        if (A && B) {
          if (K.val(A.it) === K.val(B.it)) d.same++;
          else d.changed.push({ ...pos, a: K.label(A.it), b: K.label(B.it) });
        } else if (A) d.onlyA.push({ ...pos, a: K.label(A.it) });
        else d.onlyB.push({ ...pos, b: K.label(B.it) });
      }
      out.total.same += d.same; out.total.changed += d.changed.length; out.total.onlyA += d.onlyA.length; out.total.onlyB += d.onlyB.length;
    }
    for (const key of ['walls', 'hatch_regions', 'insulation', 'axes', 'stairs', 'symbols', 'notes', 'unreadable', 'warnings']) {
      out.counts[key] = [(a[key] || []).length, (b[key] || []).length];
    }
    const tb = (x) => (x && x.title_block) || {};
    out.header = ['title', 'scale_denominator', 'dimension_unit'].map(k => [k, (a.drawing || {})[k], (b.drawing || {})[k]]).filter(r => r[1] !== r[2])
      .concat(Object.keys({ ...tb(a), ...tb(b) }).filter(k => k !== 'other' && tb(a)[k] !== tb(b)[k]).map(k => ['razítko.' + k, tb(a)[k], tb(b)[k]]));
    return out;
  }

  /** počet ručních změn proti původnímu čtení (pro přehled verzí) */
  function changes(orig, cur, W, H) {
    if (!orig || !cur) return 0;
    const d = diff(orig, cur, W, H);
    return d.total.changed + d.total.onlyA + d.total.onlyB;
  }

  return { merge, diff, changes, cluster, uncertainOf, tilesFor, KINDS, VALUE_KEYS, norm, tolOf };
})();
