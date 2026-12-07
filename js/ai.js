/* =====================================================================
   ai.js – čtení výkresu Claudem (vision + strukturovaný výstup)
   Výstup přesně odpovídá vstupu Reconstructor (py/vykresy/reconstruct.py),
   souřadnice v px srovnaného listu.
   ===================================================================== */
'use strict';

const AI = (() => {
  const SDK_URL = 'https://cdn.jsdelivr.net/npm/@anthropic-ai/sdk@1.12.0/+esm';
  let AnthropicCls = null;
  async function loadSdk() {
    if (!AnthropicCls) {
      const mod = await import(SDK_URL);
      AnthropicCls = mod.default || mod.Anthropic;
    }
    return AnthropicCls;
  }

  /* ---------- schéma (JSON Schema pro structured outputs) ---------- */
  const num = { type: 'number' };
  const numN = { type: ['number', 'null'] };
  const str = { type: 'string' };
  const en = (...v) => ({ type: 'string', enum: v });
  const obj = (props) => ({ type: 'object', properties: props, required: Object.keys(props), additionalProperties: false });
  const arr = (items) => ({ type: 'array', items });
  const conf = en('high', 'medium', 'low');
  const box = obj({ x0: num, y0: num, x1: num, y1: num });

  const SCHEMA = obj({
    drawing: obj({
      type: en('pudorys', 'rez', 'pohled', 'situace', 'detail', 'zaklady', 'krov', 'vykres_tvaru', 'vyztuz', 'tzb', 'jiny'),
      title: str, scale_text: str, scale_denominator: numN,
      dimension_unit: en('mm', 'cm', 'm'),
      floor_or_level: str, summary: str,
    }),
    title_block: obj({
      project: str, investor: str, location: str, author: str, drawn_by: str,
      date: str, drawing_number: str, part: str, stage: str,
      other: arr(obj({ key: str, value: str })),
    }),
    title_block_bbox: { anyOf: [box, { type: 'null' }] },
    walls: arr(obj({
      x1: num, y1: num, x2: num, y2: num, thickness_px: num, thickness_mm: numN,
      material: en('brick', 'block', 'stone', 'concrete', 'reinforced_concrete', 'partition', 'wood', 'insulation', 'unknown'),
      exterior: { type: 'boolean' }, confidence: conf,
    })),
    openings: arr(obj({
      kind: en('door', 'double_door', 'window', 'opening', 'gate', 'other'),
      x1: num, y1: num, x2: num, y2: num, label: str, width_mm: numN, height_mm: numN,
      hinge_x: numN, hinge_y: numN, swing_x: numN, swing_y: numN, note: str,
    })),
    dimensions: arr(obj({
      value_text: str, value_mm: numN, x1: num, y1: num, x2: num, y2: num, text_x: num, text_y: num, confidence: conf,
    })),
    texts: arr(obj({
      text: str, x: num, y: num, height_px: num, angle_deg: num,
      category: en('room_name', 'room_number', 'area', 'level', 'note', 'label', 'title_block', 'axis', 'material', 'other'),
      confidence: conf,
    })),
    rooms: arr(obj({
      number: str, name: str, area_m2: numN, floor_finish: str, height_text: str, label_x: num, label_y: num,
    })),
    stairs: arr(obj({ lines: arr(obj({ x1: num, y1: num, x2: num, y2: num })), label: str, steps: numN })),
    symbols: arr(obj({ kind: en('chimney', 'vent', 'sanitary', 'kitchen', 'heating', 'north_arrow', 'section_mark', 'column', 'other'),
      label: str, x0: num, y0: num, x1: num, y1: num })),
    lines: arr(obj({ kind: en('hidden', 'axis', 'stairs', 'diagonal', 'arc', 'other'), x1: num, y1: num, x2: num, y2: num })),
    unreadable: arr(obj({ x0: num, y0: num, x1: num, y1: num, what: str, note: str })),
    warnings: arr(str),
  });

  /* ---------- šablona do zadání + kontrola odpovědi ----------
     Schéma se NEposílá jako structured output (API ho odmítlo: „compiled grammar is too large“).
     Claude dostane šablonu v textu a odpověď se tu zkontroluje a doplní podle SCHEMA. */
  function template(s) {
    if (s.anyOf) return template(s.anyOf.find(x => x.type !== 'null'));
    if (s.enum) return s.enum.join('|');
    if (Array.isArray(s.type)) return s.type.join('|');
    if (s.type === 'object') { const o = {}; for (const [k, v] of Object.entries(s.properties)) o[k] = template(v); return o; }
    if (s.type === 'array') return [template(s.items)];
    return s.type === 'boolean' ? 'true|false' : s.type;
  }
  const TEMPLATE = JSON.stringify(template(SCHEMA));

  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
  const toNum = (v) => isNum(v) ? v : (typeof v === 'string' && v.trim() !== '' && Number.isFinite(+v.replace(',', '.')) ? +v.replace(',', '.') : NaN);
  /** doplní chybějící pole, opraví typy; prvky polí s chybějící povinnou souřadnicí zahodí (vrací null) */
  function normalize(v, s) {
    if (s.anyOf) {
      if (v == null) return null;
      const r = normalize(v, s.anyOf.find(x => x.type !== 'null'));
      return r === null ? null : r;
    }
    if (s.enum) return s.enum.includes(v) ? v : (s.enum.includes('cm') ? 'cm' : s.enum[s.enum.length - 1]);
    if (Array.isArray(s.type)) { const n = toNum(v); return Number.isFinite(n) ? n : null; }
    switch (s.type) {
      case 'number': { const n = toNum(v); return Number.isFinite(n) ? n : NaN; }
      case 'string': return v == null ? '' : String(v);
      case 'boolean': return v === true || v === 'true';
      case 'array': return (Array.isArray(v) ? v : []).map(x => normalize(x, s.items)).filter(x => x !== null);
      case 'object': {
        const src = v && typeof v === 'object' ? v : {};
        const o = {};
        for (const [k, ps] of Object.entries(s.properties)) {
          o[k] = normalize(src[k], ps);
          if (ps.type === 'number' && Number.isNaN(o[k])) return null;   // bez povinné souřadnice je prvek k ničemu
        }
        return o;
      }
    }
    return v;
  }
  function parseJson(text) {
    let t = String(text || '').trim().replace(/^```(?:json)?\s*/i, '').replace(/```\s*$/, '');
    const a = t.indexOf('{'), b = t.lastIndexOf('}');
    if (a < 0 || b <= a) throw new Error('v odpovědi není JSON');
    return JSON.parse(t.slice(a, b + 1));
  }
  function toResult(raw) {
    const r = normalize(raw, SCHEMA);
    if (!r) throw new Error('odpověď neodpovídá šabloně');
    return r;
  }

  const SYSTEM = `Jsi zkušený český stavební technik. Digitalizuješ staré ručně kreslené stavební výkresy (převážně z let 1950–1990, tuš nebo tužka na pauzáku či papíře) do AutoCADu.
Dostaneš srovnaný sken listu nebo jeho výřez. Přečti ho a vrať data přesně podle schématu. Geometrii pak program přichytí na čáry ve skenu a dopočítá z kót – tvoje souřadnice proto stačí přibližné (do 1–2 % rozměru obrázku), ale ČÍSLA, TEXTY a VZTAHY musí být správně.

SOUŘADNICE: v pixelech PŘILOŽENÉHO obrázku, počátek vlevo nahoře, x doprava, y dolů. Rozměr obrázku je v zadání.

ZDI (walls) – každá rovná část zdi jako úsečka po OSE zdi (x1,y1 → x2,y2) od konce ke konci (v rohu protáhni až na průsečík os).
- thickness_px = tloušťka zdi v px obrázku; thickness_mm = tloušťka v mm, jen když je okótovaná nebo jednoznačná (např. 450, 300, 150), jinak null.
- material podle šrafy: šikmé husté čáry = brick (cihla, nejčastější), dvojité šikmé = block, nepravidelné = stone, tečky/trojúhelníčky = concrete, beton s výztuží/černě vyplněné = reinforced_concrete, tenké příčky (do 150 mm) = partition, dřevo = wood, vlnovka = insulation; když nejde poznat, unknown.
- exterior = obvodová zeď. Zeď přerušenou otvorem zadej jako jednu průběžnou zeď (otvory jsou zvlášť).

OTVORY (openings): x1,y1 → x2,y2 = začátek a konec otvoru po ose zdi. label = popis jak je napsaný (např. "80/197", "150/150", "O1").
- U dveří: hinge_x,hinge_y = bod PANTU (konec křídla u zdi, střed oblouku otevírání); swing_x,swing_y = bod na oblouku otevírání (kam se křídlo otevírá, uvnitř místnosti). U oken a otvorů bez křídla null.
- width_mm/height_mm z popisu (popis bývá v cm: "80/197" = 800 × 1970 mm).

KÓTY (dimensions): x1,y1 a x2,y2 = konce měřené vzdálenosti NA KÓTOVACÍ ČÁŘE (průsečík s pomocnou čarou, šikmá čárka nebo tečka). text_x,text_y = střed čísla.
- value_text = číslo PŘESNĚ jak je napsané, včetně horního indexu (např. "315", "12⁵", "3,60", "90").
- value_mm: staré české výkresy kótují v cm a horní index je doplněk v mm ("12⁵" = 125 mm, "31⁵" = 315 mm, "360" = 3600 mm). Metry s čárkou ("3,60") = 3600 mm. Výšky ±0,000 jsou v m a NEJSOU kóty – patří do texts (category level).
- Řetězové kóty rozepiš na jednotlivé úseky. Když číslo nejde jistě přečíst, value_mm = null, confidence low a místo přidej do unreadable.

TEXTY (texts): všechny čitelné texty doslova s diakritikou (kromě čísel kót). x,y = střed, height_px = výška písmen, angle_deg = natočení (0 vodorovně, 90 svisle zdola nahoru). category: room_name, room_number, area (plochy m²), level (±0,000), note, label (nadpisy), title_block (razítko), axis (osy), material (popisy materiálů), other.

MÍSTNOSTI (rooms): číslo, název, plocha m² (je-li napsaná; "18,45" = 18.45), podlaha, světlá výška; label_x,label_y = poloha popisu místnosti.
SCHODIŠTĚ (stairs): čáry stupňů (lines), popis (např. "14 x 175/280"), počet stupňů.
SYMBOLY (symbols): komíny, průduchy, zařizovací předměty, kuchyňská linka, kamna, severka, značky řezů, sloupy – ohraničující obdélník.
ČÁRY (lines): JEN čárkované skryté hrany (hidden), osy (axis, čerchované), šikmé nebo zakřivené čáry (oblouk rozlož na úsečky). Vodorovné a svislé plné čáry NEuváděj – najdou se automaticky.
RAZÍTKO: title_block (stavba, investor, místo, projektant=author, kreslil=drawn_by, datum, číslo výkresu, část, stupeň, ostatní do other) a title_block_bbox = obdélník razítka (null, když na obrázku není).
MĚŘÍTKO: scale_text doslova ("M 1:100"), scale_denominator číslo (100), jinak null.

NEČITELNÁ MÍSTA (unreadable): každé místo, kde nejde jistě přečíst číslo, text nebo kresbu (skvrna, přehyb, vybledlá tužka, utržený roh) – obdélník + co tam je (what) + poznámka (note). Raději nahlas víc než méně.
warnings: česky stručně celková upozornění (např. „papír je zvlněný“, „chybí měřítko“).

Nic si nevymýšlej. Co není na výkrese, vynech; nejisté označ confidence low.

FORMÁT ODPOVĚDI: vrať POUZE jeden JSON objekt (bez dalšího textu a bez \`\`\`) přesně s touto strukturou. Hodnoty v šabloně říkají typ: "number" = číslo, "number|null" = číslo nebo null, "string" = text (neznámé = ""), "a|b|c" = jedna z uvedených hodnot, [ … ] = seznam takových prvků (může být prázdný). title_block_bbox může být i null.
${TEMPLATE}`;

  /* ---------- přepočet souřadnic ---------- */
  const XK = ['x', 'x1', 'x2', 'text_x', 'label_x', 'hinge_x', 'swing_x', 'x0'];
  const YK = ['y', 'y1', 'y2', 'text_y', 'label_y', 'hinge_y', 'swing_y', 'y0'];
  const LK = ['thickness_px', 'height_px'];
  /** px = v * s + off (rekurzivně pro všechny souřadnicové klíče) */
  function transform(o, s, ox = 0, oy = 0) {
    if (Array.isArray(o)) return o.map(v => transform(v, s, ox, oy));
    if (!o || typeof o !== 'object') return o;
    const r = {};
    for (const [k, v] of Object.entries(o)) {
      if (typeof v === 'number') r[k] = XK.includes(k) ? v * s + ox : YK.includes(k) ? v * s + oy : LK.includes(k) ? v * s : v;
      else r[k] = transform(v, s, ox, oy);
    }
    return r;
  }

  /* ---------- dělení na výřezy ---------- */
  function planTiles(W, H, mode) {
    let cols, rows;
    if (mode === '1') return [];
    if (mode === 'auto') {
      const target = 1800;                            // px listu na výřez (A3 při 300 DPI → 3×2)
      cols = Math.min(4, Math.max(1, Math.round(W / target)));
      rows = Math.min(4, Math.max(1, Math.round(H / target)));
    } else {
      const n = parseInt(mode, 10), land = W >= H;
      [cols, rows] = n === 4 ? [2, 2] : n === 6 ? (land ? [3, 2] : [2, 3]) : n === 9 ? [3, 3] : [1, 1];
    }
    if (cols * rows === 1) return [];
    const ov = 0.1, tw = W / cols, th = H / rows, tiles = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const x0 = Math.max(0, c * tw - tw * ov), y0 = Math.max(0, r * th - th * ov);
      const x1 = Math.min(W, (c + 1) * tw + tw * ov), y1 = Math.min(H, (r + 1) * th + th * ov);
      tiles.push({ x: x0, y: y0, w: x1 - x0, h: y1 - y0, label: `řádek ${r + 1} ze ${rows}, sloupec ${c + 1} ze ${cols}` });
    }
    return tiles;
  }

  function friendlyError(A, e) {
    if (A && e instanceof A.AuthenticationError) return 'Neplatný API klíč (401). Zkontrolujte klíč v Nastavení.';
    if (A && e instanceof A.PermissionDeniedError) return 'Klíč nemá oprávnění k tomuto modelu (403).';
    if (A && e instanceof A.RateLimitError) return 'Překročen limit požadavků (429). Zkuste to za chvíli znovu.';
    if (A && e instanceof A.BadRequestError) return 'Chybný požadavek (400): ' + (e.message || '');
    if (A && e instanceof A.APIConnectionError) return 'Nelze se spojit se serverem Anthropic – zkontrolujte internet.';
    if (A && e instanceof A.APIError) return `Chyba API (${e.status || '?'}): ${e.message}`;
    return e && e.message ? e.message : String(e);
  }

  async function callClaude(client, A, cfg, b64, w, h, ctxText, signal) {
    const ask = (extra) => ({
      model: cfg.model,
      max_tokens: 64000,
      thinking: { type: 'adaptive' },
      system: SYSTEM,
      output_config: { effort: cfg.effort },
      messages: [{
        role: 'user',
        content: [
          { type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data: b64 } },
          { type: 'text', text: `Rozměr obrázku: ${w} × ${h} px.\n${ctxText}\nPřečti výkres a vrať JSON podle šablony.${extra}` },
        ],
      }],
    });
    let lastErr = null, inTok = 0, outTok = 0;
    for (let attempt = 0; attempt < 2; attempt++) {
      const params = ask(attempt ? '\nPOZOR: předchozí odpověď nebyla platný JSON. Vrať jen samotný JSON objekt, nic jiného.' : '');
      let msg;
      try {
        // server-side fallback: když model požadavek odmítne, API ho zopakuje na záložním modelu
        const stream = client.beta.messages.stream({ ...params, betas: ['server-side-fallback-2026-07-01'], fallbacks: 'default' }, { signal });
        msg = await stream.finalMessage();
      } catch (e) {
        if (e instanceof A.BadRequestError && /fallback/i.test(e.message || '')) {
          msg = await client.messages.stream(params, { signal }).finalMessage();
        } else throw e;
      }
      inTok += (msg.usage && msg.usage.input_tokens) || 0;
      outTok += (msg.usage && msg.usage.output_tokens) || 0;
      if (msg.stop_reason === 'refusal') {
        const why = msg.stop_details && msg.stop_details.explanation ? ': ' + msg.stop_details.explanation : '';
        throw new Error('Model požadavek odmítl' + why);
      }
      if (msg.stop_reason === 'max_tokens') throw new Error('Odpověď byla useknuta – zvolte v Nastavení více výřezů.');
      const text = msg.content.filter(b => b.type === 'text').map(b => b.text).join('');
      try {
        return { data: toResult(parseJson(text)), usage: { input_tokens: inTok, output_tokens: outTok }, model: msg.model };
      } catch (e) { lastErr = e; }
    }
    throw new Error('Odpověď modelu není platný JSON (' + (lastErr && lastErr.message) + ').');
  }

  /* ---------- sloučení výsledků z výřezů ---------- */
  const norm = (s) => String(s || '').toLowerCase().replace(/\s+/g, '');
  function dedupe(items, key, pos, tol) {
    const out = [];
    for (const it of items) {
      const [x, y] = pos(it), k = key(it);
      if (!out.some(o => key(o) === k && Math.hypot(pos(o)[0] - x, pos(o)[1] - y) < tol)) out.push(it);
    }
    return out;
  }
  const orient = (w) => {
    const dx = Math.abs(w.x2 - w.x1), dy = Math.abs(w.y2 - w.y1);
    return dy < dx * 0.07 ? 'h' : dx < dy * 0.07 ? 'v' : 'd';
  };
  /** zdi rozdělené hranicí výřezů → spojit kolineární překrývající se kusy */
  function mergeWalls(walls, tol) {
    const out = [];
    const rank = { high: 3, medium: 2, low: 1 };
    for (const w0 of walls) {
      const w = { ...w0 }, o = orient(w);
      if (o === 'h') { const y = (w.y1 + w.y2) / 2; [w.x1, w.x2] = [Math.min(w.x1, w.x2), Math.max(w.x1, w.x2)]; w.y1 = w.y2 = y; }
      if (o === 'v') { const x = (w.x1 + w.x2) / 2; [w.y1, w.y2] = [Math.min(w.y1, w.y2), Math.max(w.y1, w.y2)]; w.x1 = w.x2 = x; }
      let merged = false;
      for (const u of out) {
        if (orient(u) !== o || o === 'd') continue;
        const t = Math.max(tol, (u.thickness_px + w.thickness_px) / 2);
        if (o === 'h' && Math.abs(u.y1 - w.y1) < t && w.x1 <= u.x2 + tol && w.x2 >= u.x1 - tol) {
          const L1 = u.x2 - u.x1, L2 = w.x2 - w.x1;
          u.y1 = u.y2 = (u.y1 * L1 + w.y1 * L2) / (L1 + L2 || 1);
          u.x1 = Math.min(u.x1, w.x1); u.x2 = Math.max(u.x2, w.x2); merged = true;
        } else if (o === 'v' && Math.abs(u.x1 - w.x1) < t && w.y1 <= u.y2 + tol && w.y2 >= u.y1 - tol) {
          const L1 = u.y2 - u.y1, L2 = w.y2 - w.y1;
          u.x1 = u.x2 = (u.x1 * L1 + w.x1 * L2) / (L1 + L2 || 1);
          u.y1 = Math.min(u.y1, w.y1); u.y2 = Math.max(u.y2, w.y2); merged = true;
        }
        if (merged) {
          u.thickness_px = Math.max(u.thickness_px, w.thickness_px);
          if (u.thickness_mm == null) u.thickness_mm = w.thickness_mm;
          if (u.material === 'unknown') u.material = w.material;
          u.exterior = u.exterior || w.exterior;
          if ((rank[w.confidence] || 0) > (rank[u.confidence] || 0)) u.confidence = w.confidence;
          break;
        }
      }
      if (!merged) {
        if (o === 'd' && out.some(u => Math.hypot((u.x1 + u.x2 - w.x1 - w.x2) / 2, (u.y1 + u.y2 - w.y1 - w.y2) / 2) < tol)) continue;
        out.push(w);
      }
    }
    return out;
  }

  function merge(overview, tiles, W, H) {
    const tol = Math.hypot(W, H) * 0.012;
    const src = tiles.length ? tiles.concat([overview]) : [overview];   // přednost mají detailní výřezy
    const all = (k) => src.flatMap(d => d[k] || []);
    const m = {
      drawing: { ...overview.drawing },
      title_block: { ...overview.title_block },
      title_block_bbox: overview.title_block_bbox,
      walls: mergeWalls(tiles.length ? tiles.flatMap(d => d.walls) : overview.walls, tol),
      openings: dedupe(all('openings'), o => o.kind, o => [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2], tol * 1.5),
      dimensions: dedupe(all('dimensions'), k => norm(k.value_text), k => [k.text_x, k.text_y], tol),
      texts: dedupe(all('texts'), t => norm(t.text), t => [t.x, t.y], tol),
      rooms: dedupe([overview.rooms || [], ...tiles.map(d => d.rooms)].flat(), r => norm(r.number + r.name), r => [r.label_x, r.label_y], tol * 3),
      stairs: dedupe(all('stairs'), s => norm(s.label), s => { const l = s.lines[0] || { x1: 0, y1: 0 }; return [l.x1, l.y1]; }, tol * 3),
      symbols: dedupe(all('symbols'), s => s.kind, s => [(s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2], tol),
      lines: all('lines'),
      unreadable: dedupe(all('unreadable'), () => '', u => [(u.x0 + u.x1) / 2, (u.y0 + u.y1) / 2], tol),
      warnings: [...new Set(src.flatMap(d => d.warnings || []))],
    };
    for (const d of tiles) {
      for (const [k, v] of Object.entries(d.title_block || {})) if (k !== 'other' && v && !m.title_block[k]) m.title_block[k] = v;
      if (!m.title_block_bbox && d.title_block_bbox) m.title_block_bbox = d.title_block_bbox;
      if (!m.drawing.scale_denominator && d.drawing && d.drawing.scale_denominator) {
        m.drawing.scale_denominator = d.drawing.scale_denominator; m.drawing.scale_text = d.drawing.scale_text;
      }
    }
    return m;
  }

  /**
   * Přečte celý list: přehled (razítko, měřítko, místnosti, celkové uspořádání) + výřezy v plném rozlišení.
   * sheet = {w, h}. Obrázky výřezů dodá Python (api.tile_jpeg) – telefon nemusí držet celý list v paměti.
   */
  async function analyze(sheet, cfg, onProgress, signal) {
    const A = await loadSdk();
    const client = new A({ apiKey: cfg.apiKey, dangerouslyAllowBrowser: true, maxRetries: 3 });
    const W = sheet.w, H = sheet.h;
    const tiles = planTiles(W, H, cfg.tiles);
    const jobs = [{ kind: 'overview', tile: { x: 0, y: 0, w: W, h: H },
      ctx: tiles.length
        ? 'Toto je CELÝ list (zmenšený). Vyplň hlavně drawing, title_block, title_block_bbox, rooms, warnings a hrubě walls. Kóty a drobné texty uveď jen ty dobře čitelné – podrobně se čtou z výřezů.'
        : 'Toto je celý list výkresu.' }];
    for (const t of tiles) jobs.push({ kind: 'tile', tile: t,
      ctx: `Toto je VÝŘEZ listu (${t.label}). Čti všechno v tomto výřezu. Zdi přesahující okraj výřezu zakresli až k okraji. Kóty, texty a otvory useknuté okrajem vynech (jsou i v sousedním výřezu). Razítko vyplň, jen když je ve výřezu celé.` });

    const results = new Array(jobs.length);
    let done = 0, inTok = 0, outTok = 0, modelUsed = cfg.model;
    onProgress && onProgress(0, jobs.length, `Posílám ${jobs.length} částí listu Claudovi…`);
    const runJob = async (i) => {
      const j = jobs[i];
      try {
        const t = await PY.call('tile_jpeg', { ...j.tile, max_side: cfg.maxImage || 2000, quality: 88 });
        const b64 = await Img.blobToBase64(new Blob([t._bin], { type: 'image/jpeg' }));
        const r = await callClaude(client, A, cfg, b64, t.out_w, t.out_h, j.ctx, signal);
        results[i] = { ok: true, kind: j.kind, data: transform(r.data, 1 / t.scale, t.x, t.y) };
        inTok += r.usage.input_tokens || 0; outTok += r.usage.output_tokens || 0; modelUsed = r.model;
      } catch (e) {
        if (signal && signal.aborted) throw e;
        results[i] = { ok: false, kind: j.kind, error: friendlyError(A, e) };
      }
      done++;
      onProgress && onProgress(done, jobs.length, `Přečteno ${done} z ${jobs.length} částí`);
    };
    let next = 0;
    await Promise.all(Array.from({ length: Math.min(3, jobs.length) }, async () => { while (next < jobs.length) await runJob(next++); }));

    const ok = results.filter(r => r.ok);
    if (!ok.length) throw new Error(results.map(r => r.error).find(Boolean) || 'Čtení selhalo.');
    const overview = results[0].ok ? results[0].data : ok[0].data;
    const merged = merge(overview, ok.filter(r => r.kind === 'tile').map(r => r.data), W, H);
    const failed = results.filter(r => !r.ok);
    if (failed.length) merged.warnings.unshift(`${failed.length} z ${jobs.length} částí listu se nepodařilo přečíst: ${failed[0].error}`);
    return { result: merged, usage: { input: inTok, output: outTok, model: modelUsed, requests: jobs.length } };
  }

  /** testovací režim: uložený výstup tests/fake_ai.py (při 300 DPI) přepočtený na DPI skenu */
  async function fake(sheet) {
    const r = await fetch('nastroje/test_ai_300dpi.json', { cache: 'no-store' });
    if (!r.ok) throw new Error('Testovací data nenalezena (nastroje/test_ai_300dpi.json).');
    const d = await r.json();
    const s = sheet.dpi / (d._test ? d._test.dpi : 300);
    delete d._test;
    return { result: transform(d, s), usage: { input: 0, output: 0, model: 'test (bez Claude)', requests: 0 } };
  }

  async function testKey(cfg) {
    const A = await loadSdk();
    const client = new A({ apiKey: cfg.apiKey, dangerouslyAllowBrowser: true });
    try {
      const m = await client.models.retrieve(cfg.model);
      return { ok: true, text: 'Klíč funguje – model ' + (m.display_name || m.id) + ' je dostupný.' };
    } catch (e) { return { ok: false, text: friendlyError(A, e) }; }
  }

  return { analyze, fake, testKey, planTiles, transform, SCHEMA, TEMPLATE, normalize, parseJson, toResult };
})();
