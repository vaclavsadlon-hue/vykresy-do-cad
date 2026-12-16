/* =====================================================================
   ai.js – čtení výkresu Claudem (vision, šablona JSON v zadání)
   Výstup odpovídá vstupu Reconstructor (py/vykresy/reconstruct.py),
   souřadnice v px srovnaného listu.

   Postup čtení (analyze):
     1. přehled celého listu (razítko, měřítko, místnosti)
     2. list rozdělený na výřezy s překryvem (A3 → 12), každý výřez čten
        zaměřenými průchody: geometrie / kóty a výšky / texty, šrafy, izolace
     3. sloučení (vlastnictví podle „jádra“ výřezu, spojení zdí, kót a čar přes hranice)
     4. kontrola úplnosti: každý výřez znovu se seznamem nalezeného → jen chybějící
     5. konečné sloučení; chybějící části do upozornění a do unreadable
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

  /* ---------- schéma ---------- */
  const num = { type: 'number' };
  const numN = { type: ['number', 'null'] };
  const numD = (d) => ({ type: 'number', def: d });           // chybí-li, doplní se výchozí hodnota (prvek se nezahodí)
  const str = { type: 'string' };
  const en = (...v) => ({ type: 'string', enum: v });          // poslední hodnota = náhradní při neznámé hodnotě
  const obj = (props) => ({ type: 'object', properties: props, required: Object.keys(props), additionalProperties: false });
  const arr = (items) => ({ type: 'array', items });
  const pt = { type: 'array', items: num, point: true };       // [x, y]
  const pts = (min) => ({ type: 'array', items: pt, minItems: min });
  const conf = en('high', 'medium', 'low');
  const box = obj({ x0: num, y0: num, x1: num, y1: num });

  const HATCH_PATTERNS = ['brick', 'block', 'stone', 'concrete', 'reinforced_concrete', 'insulation_thermal', 'insulation_water',
    'earth', 'gravel', 'sand', 'wood', 'steel', 'glass', 'other'];

  const SCHEMA = obj({
    drawing: obj({
      type: en('pudorys', 'rez', 'pohled', 'situace', 'detail', 'zaklady', 'krov', 'vykres_tvaru', 'vyztuz', 'tzb', 'jiny'),
      title: str, scale_text: str, scale_denominator: numN,
      dimension_unit: en('mm', 'cm', 'm'),
      floor_or_level: str, summary: str,
      unit_evidence: str, level_datum: str,
    }),
    title_block: obj({
      project: str, investor: str, location: str, author: str, drawn_by: str,
      date: str, drawing_number: str, part: str, stage: str,
      other: arr(obj({ key: str, value: str })),
    }),
    title_block_bbox: { anyOf: [box, { type: 'null' }] },
    walls: arr(obj({
      x1: num, y1: num, x2: num, y2: num, thickness_px: numD(0), thickness_mm: numN,
      material: en('brick', 'block', 'stone', 'concrete', 'reinforced_concrete', 'partition', 'wood', 'insulation', 'unknown'),
      exterior: { type: 'boolean' }, confidence: conf,
    })),
    openings: arr(obj({
      kind: en('door', 'double_door', 'window', 'opening', 'gate', 'other'),
      x1: num, y1: num, x2: num, y2: num, label: str, width_mm: numN, height_mm: numN,
      hinge_x: numN, hinge_y: numN, swing_x: numN, swing_y: numN, note: str,
    })),
    dimensions: arr(obj({
      value_text: str, value_mm: numN, value_alt_mm: numN, x1: num, y1: num, x2: num, y2: num, text_x: num, text_y: num,
      chain_role: en('detail', 'structure', 'axis', 'overall', 'interior', 'thickness', 'other'), note: str, confidence: conf,
    })),
    axes: arr(obj({ label: str, x1: num, y1: num, x2: num, y2: num, bubble_x: numN, bubble_y: numN })),
    element_marks: arr(obj({ text: str, frame: en('circle', 'rectangle', 'hexagon', 'triangle', 'none', 'other'), x: num, y: num,
      leader_x: numN, leader_y: numN, refers_to: str })),
    notes: arr(obj({ kind: en('note', 'legend', 'composition', 'table', 'specification', 'title_block', 'other'), text: str,
      x0: num, y0: num, x1: num, y1: num, leader_x: numN, leader_y: numN })),
    levels: arr(obj({ text: str, value_m: numN, x: num, y: num })),
    texts: arr(obj({
      text: str, x: num, y: num, height_px: numD(0), angle_deg: numD(0),
      category: en('room_name', 'room_number', 'area', 'level', 'note', 'label', 'title_block', 'axis', 'material',
        'composition', 'legend', 'section', 'mark', 'correction', 'other'),
      confidence: conf,
    })),
    rooms: arr(obj({
      number: str, name: str, area_m2: numN, floor_finish: str, height_text: str, label_x: num, label_y: num,
    })),
    hatch_regions: arr(obj({ polygon: pts(3), pattern: en(...HATCH_PATTERNS), angle_deg: numN, spacing_px: numN, note: str })),
    insulation: arr(obj({ kind: en('thermal', 'waterproofing', 'vapor', 'sound', 'other'), polyline: pts(2), thickness_px: numN, label: str })),
    stairs: arr(obj({ lines: arr(obj({ x1: num, y1: num, x2: num, y2: num })), label: str, steps: numN })),
    symbols: arr(obj({ kind: en('chimney', 'vent', 'sanitary', 'kitchen', 'heating', 'north_arrow', 'section_mark', 'column',
      'axis_mark', 'level_mark', 'arrow', 'detail_mark', 'penetration', 'shaft', 'other'),
      label: str, x0: num, y0: num, x1: num, y1: num })),
    lines: arr(obj({ kind: en('hidden', 'hidden_above', 'axis', 'stairs', 'diagonal', 'slab_diagonal', 'penetration_cross', 'arc', 'section_line', 'leader',
      'terrain', 'break_line', 'outline', 'other'),
      x1: num, y1: num, x2: num, y2: num })),
    unreadable: arr(obj({ x0: num, y0: num, x1: num, y1: num, what: str, note: str })),
    warnings: arr(str),
  });
  const ALL_KEYS = Object.keys(SCHEMA.properties);

  /* ---------- šablona do zadání + kontrola odpovědi ----------
     Schéma se NEposílá jako structured output (API ho odmítlo: „compiled grammar is too large“).
     Claude dostane šablonu v textu a odpověď se tu zkontroluje a doplní podle SCHEMA. */
  function template(s) {
    if (s.anyOf) return template(s.anyOf.find(x => x.type !== 'null'));
    if (s.point) return ['number', 'number'];
    if (s.enum) return s.enum.join('|');
    if (Array.isArray(s.type)) return s.type.join('|');
    if (s.type === 'object') { const o = {}; for (const [k, v] of Object.entries(s.properties)) o[k] = template(v); return o; }
    if (s.type === 'array') return [template(s.items)];
    return s.type === 'boolean' ? 'true|false' : s.type;
  }
  const TEMPLATE = JSON.stringify(template(SCHEMA));

  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
  const toNum = (v) => isNum(v) ? v : (typeof v === 'string' && v.trim() !== '' && Number.isFinite(+v.replace(',', '.')) ? +v.replace(',', '.') : NaN);
  const nullable = (s) => !!s.anyOf || Array.isArray(s.type);
  /** doplní chybějící pole, opraví typy; prvek s chybějící povinnou hodnotou (souřadnice, bod, polygon) zahodí (vrací null) */
  function normalize(v, s) {
    if (s.anyOf) {
      if (v == null) return null;
      return normalize(v, s.anyOf.find(x => x.type !== 'null'));
    }
    if (s.point) {
      const p = Array.isArray(v) ? v : (v && typeof v === 'object' ? [v.x, v.y] : []);
      const x = toNum(p[0]), y = toNum(p[1]);
      return Number.isFinite(x) && Number.isFinite(y) ? [x, y] : null;
    }
    if (s.enum) return s.enum.includes(v) ? v : (s.enum.includes('cm') ? 'cm' : s.enum[s.enum.length - 1]);
    if (Array.isArray(s.type)) { const n = toNum(v); return Number.isFinite(n) ? n : null; }
    switch (s.type) {
      case 'number': { const n = toNum(v); return Number.isFinite(n) ? n : ('def' in s ? s.def : NaN); }
      case 'string': return v == null ? '' : (typeof v === 'object' ? JSON.stringify(v) : String(v));
      case 'boolean': return v === true || v === 'true';
      case 'array': {
        const a = (Array.isArray(v) ? v : []).map(x => normalize(x, s.items)).filter(x => x !== null);
        return s.minItems && a.length < s.minItems ? null : a;
      }
      case 'object': {
        const src = v && typeof v === 'object' && !Array.isArray(v) ? v : {};
        const o = {};
        for (const [k, ps] of Object.entries(s.properties)) {
          o[k] = normalize(src[k], ps);
          if (ps.type === 'number' && Number.isNaN(o[k])) return null;      // bez povinné souřadnice je prvek k ničemu
          if (o[k] === null && !nullable(ps)) return null;                 // bod / polygon / polyline nepoužitelný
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
    const s = t.slice(a, b + 1);
    try { return JSON.parse(s); } catch (e) {
      // [úspora] drobné syntaktické chyby opravit místo placeného opakování celé části
      try { return JSON.parse(repairJson(s)); } catch (e2) { throw e; }
    }
  }
  /** opraví časté chyby JSON z modelu: skutečné konce řádků a tabulátory uvnitř textů, čárka před } nebo ] */
  function repairJson(s) {
    let out = '', inStr = false, esc = false;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (inStr) {
        if (esc) { esc = false; out += c; continue; }
        if (c === '\\') { esc = true; out += c; continue; }
        if (c === '"') { inStr = false; out += c; continue; }
        out += c === '\n' ? '\\n' : c === '\r' ? '' : c === '\t' ? '\\t' : c;
        continue;
      }
      if (c === '"') { inStr = true; out += c; continue; }
      if (c === ',') {
        let k = i + 1;
        while (k < s.length && /\s/.test(s[k])) k++;
        if (s[k] === '}' || s[k] === ']') continue;            // přebytečná čárka
      }
      out += c;
    }
    return out;
  }
  /**
   * [spolehlivost] záchrana zaplacené odpovědi, která je useknutá (max_tokens, přerušené spojení) nebo jinak
   * neplatný JSON: vezme se vše až po poslední celou položku (uzavřený objekt / pole) a otevřené závorky se doplní.
   * Vrací objekt (jen hotové prvky) nebo null, když se nedá zachránit nic.
   */
  function salvageJson(text) {
    let t = String(text || '').replace(/^\s*```(?:json)?\s*/i, '');
    const a = t.indexOf('{');
    if (a < 0) return null;
    t = repairJson(t.slice(a));
    const stack = [];
    let inStr = false, esc = false, cut = -1, cutStack = null;
    for (let i = 0; i < t.length; i++) {
      const c = t[i];
      if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === '"') inStr = false; continue; }
      if (c === '"') { inStr = true; continue; }
      if (c === '{' || c === '[') stack.push(c);
      else if (c === '}' || c === ']') {
        if (!stack.length || (c === '}' ? '{' : '[') !== stack[stack.length - 1]) break;   // rozbitá struktura – dál nic
        stack.pop();
        if (!stack.length) { try { return JSON.parse(t.slice(0, i + 1)); } catch (e) { break; } }
        cut = i + 1; cutStack = stack.slice();
      }
    }
    if (cut < 0) return null;
    let s = t.slice(0, cut).replace(/,\s*$/, '');
    for (let k = cutStack.length - 1; k >= 0; k--) s += cutStack[k] === '{' ? '}' : ']';
    try { return JSON.parse(s); } catch (e) { return null; }
  }
  /** počet prvků ve výsledku (pro hlášky o zachráněné části) */
  const countItems = (r) => Object.values(r || {}).reduce((n, v) => n + (Array.isArray(v) ? v.length : 0), 0);
  function toResult(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('odpověď neodpovídá šabloně');
    const r = normalize(raw, SCHEMA);
    if (!r) throw new Error('odpověď neodpovídá šabloně');
    return r;
  }

  /* ---------- zadání ---------- */
  const SYSTEM = `Jsi zkušený český stavební technik a kreslič. Digitalizuješ stavební výkresy (často staré, ručně nebo šablonou kreslené, tuš či tužka, české zvyklosti a ČSN 01 3420 / 01 3406) do AutoCADu. Výstup v AutoCADu má odpovídat papíru 1:1.
Dostaneš srovnaný sken listu nebo jeho výřez. Tvým úkolem je NEJÚPLNĚJŠÍ možné vyčtení: v digitální verzi nesmí chybět nic, co je na papíře – žádná kóta, výšková kóta, osa, text, popis, číslo, označení prvku, značka, šipka, šrafa, izolace ani čára. Geometrii pak program přichytí na čáry ve skenu a vyrovná podle kót (rozhoduje číslo kóty, ne měřítko kresby) – souřadnice proto stačí přibližné (do 1–2 % rozměru obrázku), ale ČÍSLA, TEXTY a VZTAHY musí být přesně.
ZÁSADY: přednost má vždy to, co je na konkrétním papíře (normy jen pomáhají s výkladem). Texty a čísla přepisuj doslova (diakritika, zkratky, závorky, horní indexy, velká písmena) – nic neopravuj, rozpory jen hlas do warnings. Nic nepřidávej a nevymýšlej; nejisté označ confidence low a místo dej do unreadable.

POSTUP: (1) druh výkresu, měřítko a JEDNOTKY kót; (2) razítko, legenda, poznámky, specifikace; (3) osy a jejich označení; (4) obrys a nosné konstrukce (zdi, sloupy, průvlaky); (5) otvory, prostupy, příčky, schodiště, šachty; (6) všechny řetězce kót na všech stranách vně i uvnitř, výškové kóty; (7) šrafy a izolace; (8) texty, označení prvků, odkazy, místnosti, tabulky. Procházej obrázek systematicky po pásech shora dolů a v každém pásu zleva doprava, včetně okrajů listu. Než odpověď uzavřeš, projdi obrázek ještě jednou a doplň, co chybí.

SOUŘADNICE: v pixelech PŘILOŽENÉHO obrázku, počátek vlevo nahoře, x doprava, y dolů. Rozměr obrázku je v zadání. Body [x, y]. Výkres může být na obrázku natočený (texty svisle) – souřadnice jsou vždy v pixelech obrázku.

JEDNOTKY: jednotku délkových kót URČI Z VÝKRESU, nepředpokládej ji. Dnešní a konstrukční výkresy kótují v mm (9630, 2140, tloušťky 100/170/230/300/440); staré stavební výkresy často v cm s horním indexem pro mm (31⁵ = 315 mm, 360 = 3600 mm). Rozhodni podle více vodítek: velikosti (místnost 2,5–6 m; zeď v mm 150/300/450, v cm 15/30/45), horní index (= cm), poznámka „kóty v mm/cm“ a podle zápisu; do drawing.dimension_unit zapiš mm|cm|m a do drawing.unit_evidence krátce proč. Výšky jsou v m se znaménkem a 3 desetinnými místy (+5,830, −0,150, ±0,000); údaj typu „±0,000 = 346,50 m n. m.“ zapiš doslova do drawing.level_datum. Plány před 1950 mohou mít m nebo staré míry (sáhy, stopy, palce: 3° 2' 6") – value_text doslova, value_mm null, do warnings.

OSY (axes): každá osa (tenká čerchovaná čára s dlouhými čárkami, často končí kroužkem s označením – čísla 1, 2, 3… zleva doprava, písmena A, B, C… zdola nahoru). x1,y1 → x2,y2 = celý viditelný průběh osy, label = označení v kroužku doslova ("" když chybí), bubble_x,bubble_y = střed kroužku (null, když není). Kroužek osy dej i do symbols jako axis_mark. Osy se do lines NEdávají.

ZDI (walls) – každá rovná část zdi jako úsečka po OSE zdi (uprostřed mezi líci, pokud kóty neurčují jinak) od konce ke konci (v rohu protáhni až na průsečík os).
- thickness_px = tloušťka zdi v px obrázku; thickness_mm = tloušťka v mm, jen když je okótovaná nebo jednoznačná, jinak null.
- material podle šrafy (viz ŠRAFY) nebo legendy: brick, block, stone, concrete, reinforced_concrete, partition (tenké příčky do 150 mm), wood, insulation; když nejde poznat, unknown. Silný obrys a šrafa = nosná konstrukce. Šrafa jen pásem podél líce (staré ruční výkresy) platí pro celou zeď.
- exterior = obvodová zeď. Zeď přerušenou otvorem zadej jako jednu průběžnou zeď (otvory jsou zvlášť). V řezech jsou zdmi i svislé konstrukce řezu.
- Bourané konstrukce (podle legendy, čárkovaný/tečkovaný obrys) do walls NEdávej: obrys do lines (outline) a do warnings „bourané konstrukce“.
- Sloupy, pilíře, komíny, šachty: obrys do symbols (column, chimney, shaft) s označením a jejich šrafu do hatch_regions.

OTVORY (openings): x1,y1 → x2,y2 = začátek a konec otvoru po ose zdi. label = označení a popis jak je napsaný (např. "900/1970", "80/197", "O1", "D3").
- U dveří: hinge_x,hinge_y = bod PANTU (střed oblouku otevírání); swing_x,swing_y = bod na oblouku otevírání. U oken a otvorů bez křídla null.
- width_mm/height_mm z popisu (podle jednotek výkresu: "80/197" v cm = 800 × 1970 mm). Parapet ("p=900", "P 0,850"), nadpraží, kování a další údaje doslova do note.
- V PŮDORYSU se u otvoru píše NAD kótovací čáru šířka otvoru (úsek řetězce → dimensions) a POD čáru výška otvoru, v závorce parapet: "1750(850)" = výška 1750, parapet 850 (nadpraží 2600). Spodní údaj dej do height_mm a note („pod čarou 1750(850)“), do dimensions NE – není to délka.
- Prostup / otvor v desce (obdélník přeškrtnutý křížem): obrys do symbols (penetration) s popisem, obě úhlopříčky do lines (penetration_cross), kóty prostupu do dimensions.

KÓTY (dimensions) – VŠECHNY kótovací řetězce na všech stranách: vně obrysu (podrobné kóty otvorů a pilířů nejblíž, pak členění obrysu, kóty os, celková kóta nejdál – bývá jich 2–5 rovnoběžně), uvnitř obrysu (tloušťky stěn a desek, průřezy sloupů, světlé rozměry, polohy otvorů a prostupů), drobné kóty tlouštěk (60, 100, 170, 230…), svislé kóty v řezech a detailech, šikmé kóty. Každý úsek řetězce zvlášť, i celkové kóty.
- x1,y1 a x2,y2 = konce měřené vzdálenosti NA KÓTOVACÍ ČÁŘE (průsečík s pomocnou čarou, šikmá čárka 45° nebo tečka). text_x,text_y = střed čísla.
- Číslo přiřaď k úseku podle hraničních značek a pomocných čar, ne jen podle vzdálenosti (při nedostatku místa bývají čísla střídavě nad a pod čarou nebo vedle na prodloužení).
- value_text = zápis PŘESNĚ jak je na papíře, včetně horního indexu a závorek ("315", "12⁵", "3,60", "1500(870)", "750(1620)"). Dvojí hodnota na úseku mezi hraničními značkami (výkres tvaru, řez) je kóta; údaj pod čarou u otvoru v půdorysu ne (viz OTVORY).
- value_mm = první hodnota převedená na mm podle jednotek výkresu (mm: "9630" = 9630; cm: "12⁵" = 125, "360" = 3600; m s čárkou: "3,60" = 3600). value_alt_mm = hodnota v závorce v mm (jinak null).
- chain_role: detail (podrobné kóty otvorů/pilířů), structure (členění obrysu, zdi), axis (kóty mezi osami), overall (celková kóta), interior (vnitřní kóty), thickness (tloušťky), other.
- note: přeškrtnutí, ruční opravy a dopsané hodnoty (např. „870 přeškrtnuto, ručně dopsáno 1000“) – nikdy je neignoruj; platí nová hodnota (value_mm = 1000, stará jen do note); ruční opravu přidej i do texts (category correction) a do warnings.
- Do dimensions NEpatří čísla, která nejsou délkovou kótou: průřezy b/h (14/16, 250/450), profily (I 16, L 60/6), výztuž (5× Ø12, Ø8 á 150), DN/Js potrubí, rozměry otvorů 900/1970 (→ openings), schodiště 14× 175/280 (→ stairs), souřadnice, staničení, výkony – ty patří do texts, element_marks nebo notes.
- Kóta, jejíž číslo leží mimo přiložený výřez: uveď ji s value_text "?" a value_mm null (konce na kótovací čáře až k okraji obrázku) – program ji spojí se sousedním výřezem.
- Když číslo nejde jistě přečíst, value_mm = null, confidence low a místo přidej do unreadable.

VÝŠKOVÉ KÓTY (levels): všechny výškové údaje – "±0,000", "+5,830", "-0,450", hodnota nad trojúhelníkem, v obdélníčku nebo na odkazové čáře, úrovně terénu, základové spáry, podlah, horních a spodních hran desek, průvlaků, věnců, nadpraží, parapetů, hřebene, atiky. text = doslova, value_m = číslo v m (±0,000 → 0), x,y = bod, ke kterému se kóta vztahuje (špička trojúhelníku, šipka na hraně, křížek), jinak střed textu. Značku dej do symbols jako level_mark. Do dimensions je nedávej.

OZNAČENÍ PRVKŮ (element_marks): každé označení v kroužku, rámečku nebo šestiúhelníku (F1, F2, D1, ST1, S2, P3, T2, DOB, O1…) – text doslova, frame = tvar rámečku (circle, rectangle, hexagon, triangle, none, other), x,y = střed značky, leader_x,leader_y = konec odkazové čáry (kam ukazuje; null bez odkazu), refers_to = k čemu se vztahuje (např. „pole desky mezi osami“, „zeď“, „sloup“), šipky u značky (např. směr uložení) popiš v refers_to. Jen do element_marks – do texts je znovu nedávej.

TEXTY (texts): VŠECHNY ostatní čitelné texty doslova (kromě čísel kót, výškových kót, označení prvků a celých bloků poznámek). x,y = střed, height_px = výška písmen, angle_deg = natočení (0 vodorovně, 90 svisle zdola nahoru). category: room_name, room_number, area (plochy m²), level (jiné výškové poznámky), note (krátké poznámky), label (nadpisy výkresu a pohledů), title_block (razítko), axis (označení os mimo kroužek), material (popisy materiálů a konstrukcí: "zdivo CP 45", "ŽB věnec", "izolace 2× IPA"), composition (řádky skladeb), legend, section (označení řezů a detailů: "A–A", "detail 3"), mark (jiné značky), correction (ruční opravy, dopisky, přeškrtnutí – i jinou barvou), other.

POZNÁMKY, SKLADBY, TABULKY (notes): každý souvislý blok textu jako celek – poznámky, legenda hmot, skladby podlah/střech/stěn (praporek u odkazové čáry), tabulky a výpisy prvků (okna, dveře, překlady, ocel), specifikace betonu a zdiva, razítko. text = celý obsah doslova, řádky oddělené \\n, buňky tabulky oddělené " | "; x0..y1 = obdélník bloku; leader_x,leader_y = kam míří odkazová čára skladby (null bez odkazu). Jednotlivé řádky dej zároveň do texts (category podle obsahu), aby šly umístit.

MÍSTNOSTI (rooms): číslo, název, plocha m² ("18,45" = 18.45), podlaha (floor_finish), světlá výška (height_text); label_x,label_y = poloha popisu místnosti.

ŠRAFY (hatch_regions) – každá šrafovaná, tečkovaná nebo vyplněná plocha, která NENÍ obyčejnou zdí z walls (u zdí stačí material): sloupy a pilíře, základy, desky, věnce, překlady, vrstvy skladeb v řezu, terén a zemina, štěrkové a pískové lože, izolační vrstvy, dřevo, ocel, výplně v detailech; i zeď, ve které je jiná šrafa než její material.
- polygon = obrys plochy jako seznam bodů [[x,y],…] (min. 3 body, u obdélníku 4 rohy), angle_deg = úhel šrafovacích čar (45, 135, 0…; null u teček a nepravidelných vzorů), spacing_px = rozteč čar v px (null, když nejde určit), note = co to je, popis vzoru a popis z výkresu (např. „křížová šrafa – sloup“).
- Šrafuje se jen v řezu. pattern podle LEGENDY výkresu, je-li na listu (má přednost), jinak podle ČSN 01 3406:
  brick = zdivo cihelné: souběžné šikmé čáry 45°;
  block = tvárnice, příčkovky, jiné zdivo: šikmé čáry střídavě husté nebo dvojité;
  stone = kamenné zdivo: nepravidelné obrysy kamenů (křížová šrafa jen podle legendy);
  concrete = prostý beton: tečky a malé trojúhelníčky;
  reinforced_concrete = železobeton: šrafa s tečkami, dvojitá plná + čerchovaná, šedá nebo černá výplň; KŘÍŽOVÁ šikmá šrafa u sloupů a pilířů bez legendy = reinforced_concrete s poznámkou „křížová šrafa“;
  insulation_thermal = tepelná izolace: vlnovka nebo cik-cak mezi dvěma čarami;
  insulation_water = hydroizolační vrstva kreslená jako plocha;
  earth = rostlá zemina: šikmé čáry s krátkými čárkami u povrchu;
  gravel = štěrk, štěrkopísek, škvára: kroužky; sand = písek: jemné nepravidelné tečky;
  wood = dřevo v řezu: letokruhy, úhlopříčky v obdélníku, šikmé čáry s vlnkou;
  steel = ocel / malé ŽB průřezy: plná černá;
  glass = sklo: tenké souběžné čáry; other = jiný vzor – popiš ho v note.

IZOLACE (insulation) – každá izolace kreslená ČAROU nebo pásem: hydroizolace (kombinace silné a tenké čáry, čárkování podél, popis "lepenka", "IPA", "2× A400H"), parozábrana (vapor), tepelná izolace pásem s vlnovkou (thermal), kročejová (sound). polyline = průběh bod po bodu [[x,y],…] (min. 2 body, po ose pásu), thickness_px = tloušťka pásu v px (null u čáry), label = popis doslova (i když je u odkazové čáry). Tepelnou izolaci vyplněnou vzorem uveď i v hatch_regions.

SCHODIŠTĚ (stairs): čáry stupňů (lines), popis (např. "14× 175/280"), počet stupňů; výstupní čáru (kroužek na začátku, šipka na konci) dej do lines (stairs).
SYMBOLY (symbols): komíny, šachty, prostupy, průduchy, zařizovací předměty, kamna, severka, značky řezů (section_mark), kroužky os (axis_mark), značky výškových kót (level_mark), šipky – stoupání, spád se sklonem, směr pohledu, směr uložení (arrow), odkazy na detaily (detail_mark), sloupy – ohraničující obdélník + popis (label) doslova.
ČÁRY (lines): čárkované zakryté hrany (hidden), tlusté čárkované hrany nad rovinou řezu (hidden_above), úhlopříčky polí desek a dílců (slab_diagonal – jediná úhlopříčka přes pole vymezuje rozsah desky, často s označením F1, D1), kříž prostupu (penetration_cross), jiné šikmé čáry a ztužení (diagonal), oblouky (arc – rozlož na úsečky), stopy řezů (section_line), odkazové čáry k popisům a značkám (leader), linie terénu (terrain), čáry přerušení (break_line), obrysy, které nejsou zdí (outline – obrys základu, římsy, desky, hrany v pohledu), schodišťové a výstupní čáry (stairs). Osy patří do axes. Plné vodorovné a svislé čáry zdí a kót NEuváděj – najdou se automaticky.
RAZÍTKO: title_block (stavba=project, investor, místo=location, projektant/vypracoval=author, kreslil=drawn_by, datum, číslo výkresu, část, stupeň; vše ostatní – objekt, název výkresu, kontroloval, formát, měřítko, číslo zakázky, změny – do other jako key/value) a title_block_bbox = obdélník razítka (null, když na obrázku celé není). Specifikace betonu a zdiva nad razítkem do notes.
MĚŘÍTKO: scale_text doslova ("M 1:100"), scale_denominator číslo (100), jinak null.

VĚCNÁ KONTROLA – přečtené porovnej s tím, co je u českých staveb běžné (normy ani tabulky nikdy nemají přednost před papírem):
- zdi: cihla plná 150/300/450/600 (s omítkou +30–50), CDm a tvárnice 240/290/375/440, příčky 65–150, panely 140–190, ŽB stěny 150–300; tloušťka < 50 nebo > 1500 mm = chyba čtení nebo jednotky;
- dveře 600/700/800/900 (dvoukřídlé 1250–1600) × 1970 (stará 1950–2100), otvor pro zárubeň +70–100 / +30–60; výška dveří > šířka (jinak vrata nebo prohozená čísla); okna 600–2400, parapet obytné 850–900, kuchyně 1050–1200, WC a koupelna 1200–1500, nadpraží 2000–2600 (staré domy až 3200);
- konstrukční výška podlaží 2700–3300 (staré 3200–4000, sklep 2200–2800), světlá výška 2500–3500; výšky podlaží na sebe navazují;
- schodiště „n× h/b“: 2h+b ≈ 630, h 150–200, b 250–320, n×h = rozdíl podlah;
- plochy místností 1–40 m² (větší sály); číslo místnosti začíná podlažím (101 = 1NP, 001/S01 = suterén); „1. patro“ starých výkresů = 2NP;
- řetězce dávají stejný součet jako celková kóta; celková kóta se v měřítku vejde na list; u zdiva z cihel jsou délky často násobky 125 (jen vodítko pro nejistou číslici).
Když něco vychází jako nesmysl, přečti místo znovu (záměny 1↔7, 3↔8, 5↔6, ztracený horní index či čárka, jiná jednotka); nesedí-li to ani potom, přepiš doslova, confidence low a rozpor do warnings.

NEČITELNÁ MÍSTA (unreadable): každé místo, kde nejde jistě přečíst číslo, text nebo kresbu (skvrna, přehyb, vybledlá tužka, přeškrtnutí, utržený roh, slité čáry, odlesk) – obdélník + co tam je (what) + poznámka (note). Raději nahlas víc než méně – NIKDY nehádej potichu.
warnings: česky stručně celková upozornění (např. „papír je zvlněný“, „chybí měřítko“, „součet řetězce nesouhlasí s celkovou kótou“, „ruční oprava kóty“).

FORMÁT ODPOVĚDI: vrať POUZE jeden JSON objekt (bez dalšího textu a bez \`\`\`), zapsaný kompaktně bez odsazení a bez mezer a zalomení mezi prvky; souřadnice a rozměry v px zaokrouhli na celé pixely (čísla kót, výšky a plochy piš přesně). Struktura je níže; zadání řekne, které klíče máš vrátit (ostatní vynech). Hodnoty v šabloně říkají typ: "number" = číslo, "number|null" = číslo nebo null, "string" = text (neznámé = ""), "a|b|c" = jedna z uvedených hodnot, [ … ] = seznam takových prvků (může být prázdný), ["number","number"] = bod [x, y]. title_block_bbox může být i null.
${TEMPLATE}`;

  /* zaměřené průchody: klíče, které má Claude vrátit, a na co se soustředit */
  const PASSES = {
    overview: {
      label: 'přehled listu',
      keys: ['drawing', 'title_block', 'title_block_bbox', 'rooms', 'warnings'],
      focus: 'Toto je CELÝ list (zmenšený). Vyplň jen celkové údaje: drawing (druh výkresu, název, měřítko, JEDNOTKY kót určené z výkresu + unit_evidence, údaj ±0,000 = … do level_datum, podlaží, stručné shrnutí), title_block a title_block_bbox, rooms (místnosti s čísly, názvy a plochami) a warnings (celkový stav listu, ruční opravy). Podrobnosti se čtou z výřezů.',
    },
    geom: {
      label: 'zdi, osy a otvory',
      keys: ['walls', 'axes', 'openings', 'stairs', 'symbols', 'lines', 'unreadable', 'warnings'],
      focus: 'PRŮCHOD GEOMETRIE: soustřeď se jen na kresbu – osy s kroužky a označením (axes), všechny zdi a příčky (i krátké pilíře a ozuby), sloupy, šachty, prostupy, všechny otvory (okna, dveře, průchody, vrata, výklenky) s popisy, schodiště a výstupní čáry, symboly a značky (komíny, zařizovací předměty, značky řezů, kroužky os, značky výškových kót, šipky) a čáry (úhlopříčky polí desek, kříže prostupů, šikmé čáry a ztužení, zakryté hrany, hrany nad řezem, stopy řezů, odkazové čáry, terén, obrysy, oblouky). Kóty, texty a šrafy v tomto průchodu NEČTI.',
    },
    dims: {
      label: 'kóty a výšky',
      keys: ['dimensions', 'levels', 'unreadable', 'warnings'],
      focus: 'PRŮCHOD KÓT: soustřeď se jen na kóty. Nejdřív urči jednotky kót z výkresu. Pak najdi KAŽDÝ kótovací řetězec na všech stranách vně obrysu (podrobné kóty, členění obrysu, kóty os, celková kóta – bývá jich několik rovnoběžně) i uvnitř (tloušťky stěn a desek, drobné kóty 60/100/170…, světlé rozměry, prostupy, otvory), svislé a šikmé kóty, a každý jeho úsek; číslo přiřaď k úseku podle hraničních značek. Dvojí hodnoty „1500(870)“ na úseku čti celé (value_mm + value_alt_mm); údaj pod čarou u otvoru v půdorysu (výška(parapet)) není kóta. Přeškrtnutí a ruční opravy do note. Pak všechny výškové kóty (+5,830, ±0,000 …) do levels. Čísla čti s maximální pečlivostí; nejistá čísla do unreadable. Nic jiného v tomto průchodu nečti.',
    },
    text: {
      label: 'texty, označení, šrafy a izolace',
      keys: ['texts', 'element_marks', 'notes', 'rooms', 'hatch_regions', 'insulation', 'title_block', 'title_block_bbox', 'drawing', 'unreadable', 'warnings'],
      focus: 'PRŮCHOD TEXTŮ, OZNAČENÍ, ŠRAF A IZOLACÍ: (1) označení prvků v kroužcích a rámečcích (F1, D1, ST1, DOB…) s tvarem rámečku a odkazem (element_marks); (2) všechny texty doslova – místnosti, plochy, popisy materiálů a konstrukcí, skladby, poznámky, legenda, označení řezů, nadpisy, razítko, ruční opravy a dopisky (texts); (3) bloky poznámek, skladeb, tabulek, specifikací a legendy jako celek (notes); (4) všechny šrafované a vyplněné plochy včetně sloupů (hatch_regions) se vzorem podle legendy nebo ČSN; (5) izolace kreslené čarou nebo pásem s popisem (insulation). Kóty, výškové kóty a zdi v tomto průchodu nečti (čísla kót do texts nepatří).',
    },
    all: {
      label: 'vše',
      keys: ALL_KEYS,
      focus: 'Přečti VŠECHNO podle pokynů: jednotky, osy, zdi, otvory, všechny kóty a výškové kóty, označení prvků, všechny texty, poznámky a tabulky, místnosti, šrafy, izolace, schodiště, symboly, čáry, razítko, nečitelná místa.',
    },
    check: {
      label: 'kontrola úplnosti',
      keys: ALL_KEYS.filter(k => !['drawing', 'title_block', 'title_block_bbox'].includes(k)),
      focus: '',
    },
  };
  /* režimy čtení: průchody na výřez + kontrola úplnosti */
  const DEPTHS = {
    fast: { passes: ['all'], check: false, label: 'rychlé (1 průchod)' },
    check: { passes: ['all'], check: true, label: 'důkladné (1 průchod + kontrola)' },
    max: { passes: ['geom', 'dims', 'text'], check: true, label: 'nejdetailnější (3 průchody + kontrola)' },
  };

  /* ---------- přepočet souřadnic ---------- */
  const XK = ['x', 'x1', 'x2', 'text_x', 'label_x', 'hinge_x', 'swing_x', 'x0', 'bubble_x', 'leader_x'];
  const YK = ['y', 'y1', 'y2', 'text_y', 'label_y', 'hinge_y', 'swing_y', 'y0', 'bubble_y', 'leader_y'];
  const LK = ['thickness_px', 'height_px', 'spacing_px'];
  const PK = ['polygon', 'polyline'];
  /** px = v * s + off (rekurzivně pro všechny souřadnicové klíče a seznamy bodů) */
  function transform(o, s, ox = 0, oy = 0) {
    if (Array.isArray(o)) return o.map(v => transform(v, s, ox, oy));
    if (!o || typeof o !== 'object') return o;
    const r = {};
    for (const [k, v] of Object.entries(o)) {
      if (typeof v === 'number') r[k] = XK.includes(k) ? v * s + ox : YK.includes(k) ? v * s + oy : LK.includes(k) ? v * s : v;
      else if (PK.includes(k) && Array.isArray(v)) r[k] = v.map(p => Array.isArray(p) ? [p[0] * s + ox, p[1] * s + oy] : p);
      else r[k] = transform(v, s, ox, oy);
    }
    return r;
  }

  /* ---------- dělení na výřezy ----------
     Výřezy se překrývají; „jádro“ (core) výřezu je jeho podíl na rozdělení listu bez překryvu –
     jádra všech výřezů pokrývají list přesně jednou. Prvek patří výřezu, v jehož jádru leží. */
  function gridFor(W, H, mode, dpi) {
    if (mode === '1') return [1, 1];
    if (mode === 'auto') {
      const mmW = W / dpi * 25.4, mmH = H / dpi * 25.4, target = 105;     // ≈ 105 mm papíru na výřez (A3 → 4×3, A4 → 3×2)
      return [Math.min(5, Math.max(1, Math.round(mmW / target))), Math.min(5, Math.max(1, Math.round(mmH / target)))];
    }
    const n = parseInt(mode, 10), land = W >= H;
    const g = { 4: [2, 2], 6: [3, 2], 9: [3, 3], 12: [4, 3], 16: [4, 4], 20: [5, 4] }[n] || [1, 1];
    return land ? g : [g[1], g[0]];
  }
  function planTiles(W, H, mode, dpi = 300) {
    const [cols, rows] = gridFor(W, H, mode || 'auto', dpi || 300);
    const tw = W / cols, th = H / rows;
    const ovx = cols > 1 ? Math.max(0.12 * tw, 12 / 25.4 * dpi) : 0;     // překryv na každou stranu: ≥ 12 mm papíru
    const ovy = rows > 1 ? Math.max(0.12 * th, 12 / 25.4 * dpi) : 0;
    const tiles = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const x0 = Math.max(0, c * tw - ovx), y0 = Math.max(0, r * th - ovy);
      const x1 = Math.min(W, (c + 1) * tw + ovx), y1 = Math.min(H, (r + 1) * th + ovy);
      tiles.push({
        x: x0, y: y0, w: x1 - x0, h: y1 - y0, row: r, col: c, rows, cols,
        core: { x0: c * tw, y0: r * th, x1: (c + 1) * tw, y1: (r + 1) * th },
        label: cols * rows === 1 ? 'celý list' : `řádek ${r + 1} ze ${rows}, sloupec ${c + 1} ze ${cols}`,
        overlap_mm: Math.round(Math.max(ovx, ovy) / dpi * 25.4),
      });
    }
    return tiles;
  }

  /** úlohy čtení pro list: [{phase, pass, tile|null, ti}]
   *  [úspora] cfg.skip = indexy prázdných výřezů (bez kresby, viz emptyTiles) → neposílají se.
   *  [historie] cfg.overview === false → bez přehledu celého listu (dočtení jen nejistých výřezů).
   *  Více průchodů na výřez (max): pořadí po skupinách 3 výřezů (geom t0–t2, kóty t0–t2, texty t0–t2, …),
   *  aby další průchod téhož výřezu začal do 5 min od prvního a obrázek výřezu se četl z cache. */
  function plan(sheet, cfg) {
    const W = sheet.w, H = sheet.h, dpi = sheet.dpi || 300;
    const depth = DEPTHS[cfg.depth] || DEPTHS.max;
    const tiles = planTiles(W, H, cfg.tiles, dpi);
    const skip = new Set(tiles.length > 1 ? (cfg.skip || []) : []);
    const live = tiles.map((t, ti) => ti).filter(ti => !skip.has(ti));
    const jobs = [];
    if (tiles.length > 1 && cfg.overview !== false) jobs.push({ phase: 1, pass: 'overview', tile: { x: 0, y: 0, w: W, h: H, core: { x0: 0, y0: 0, x1: W, y1: H }, label: 'celý list' }, ti: -1 });
    const G = depth.passes.length > 1 ? 3 : live.length || 1;
    for (let g = 0; g < live.length; g += G)
      for (const p of depth.passes) for (const ti of live.slice(g, g + G)) jobs.push({ phase: 1, pass: p, tile: tiles[ti], ti, cacheImage: depth.passes.length > 1 });
    if (depth.check) for (const ti of live) jobs.push({ phase: 2, pass: 'check', tile: tiles[ti], ti });
    if (cfg.output === 'compact') for (const j of jobs) if (j.pass !== 'overview') j.compact = true;
    return { tiles, jobs, depth, skipped: tiles.length - live.length };
  }

  /* ---------- obrázek podle limitů API ----------
     Claude Opus/Sonnet 4.7+: nejvýš 2576 px delší strana a 4784 obrazových tokenů (ceil(w/28)·ceil(h/28)).
     Větší obrázek by API samo zmenšilo a souřadnice z odpovědi by pak neodpovídaly rozměru v zadání
     (týkalo se přehledu celého listu 2400 × 1697 px = 5246 tokenů). Proto se posílá už zmenšený. */
  const IMG_EDGE = 2576, IMG_TOK = 4784;
  const imgTokens = (w, h) => Math.ceil(w / 28) * Math.ceil(h / 28);
  /** delší strana obrázku pro výřez w×h: ≤ maxSide, ≤ 2576 a ≤ 4784 tokenů */
  function fitSide(w, h, maxSide) {
    const L = Math.max(w, h), S = Math.min(w, h), lim = Math.min(maxSide || 2400, IMG_EDGE);
    if (L <= lim && imgTokens(Math.ceil(L) + 1, Math.ceil(S) + 1) <= IMG_TOK) return lim;   // vejde se celý → bez zmenšení
    let side = Math.min(Math.floor(L), lim);
    while (side > 28 && imgTokens(side, Math.ceil(S * side / L)) > IMG_TOK) side -= 4;
    return side;
  }

  /** [úspora] indexy výřezů bez kresby (Python jádro, linework.tile_content) – jen při dělení na víc výřezů */
  async function emptyTiles(sheet, cfg, call) {
    const tiles = planTiles(sheet.w, sheet.h, cfg.tiles, sheet.dpi || 300);
    if (tiles.length < 2) return [];
    const r = await (call || ((c, a) => PY.call(c, a)))('tile_ink', { tiles: tiles.map(t => ({ x: t.x, y: t.y, w: t.w, h: t.h })) });
    return (r.tiles || []).map((x, i) => (x && x.blobs === 0 ? i : -1)).filter(i => i >= 0);
  }

  /* ---------- odhad požadavků, tokenů, času a ceny ---------- */
  const PRICES = {                        // $ za 1 M tokenů: vstup, výstup, čtení z cache
    'claude-opus-5-5': [4, 20, 0.2],
    'claude-sonnet-5-5': [2, 10, 0.1],
    'claude-fable-5-2': [8, 40, 0.2],
  };
  const OUT_TOK = { overview: 3000, geom: 7000, dims: 7000, text: 9000, all: 14000, check: 6000 };   // vč. přemýšlení, effort high (odhad, zpřesní se z naměřených čtení)
  const EFFORT_K = { low: 0.4, medium: 0.65, high: 1, xhigh: 1.5, max: 2 };
  const COMPACT_K = 0.8;                  // úsporný výstup: JSON jen z jádra výřezu, bez prázdných klíčů (≈ −34 % JSON, přemýšlení beze změny)
  const CZK_PER_USD = 23;                 // orientační kurz jen pro zobrazení odhadu
  const SYSTEM_TOK = Math.round(SYSTEM.length / 3);
  /* naměřené výstupní tokeny (vč. přemýšlení) z dokončených čtení – odhad se jimi zpřesňuje */
  const OUT_STATS_KEY = 'vykresy.outtok';
  const statKey = (pass, cfg) => `${pass}|${cfg.effort || 'high'}|${cfg.output === 'compact' ? 'c' : 'f'}`;
  function loadOutStats() { try { return JSON.parse(localStorage.getItem(OUT_STATS_KEY) || '{}') || {}; } catch (e) { return {}; } }
  /** uloží výstupní tokeny částí dokončeného čtení (parts = {klíč: {usage}}), drží posledních ~40 hodnot na průchod */
  function recordUsage(parts, cfg) {
    try {
      const st = loadOutStats();
      for (const [k, rec] of Object.entries(parts || {})) {
        const o = rec && rec.usage && rec.usage.output_tokens;
        if (!o || rec.recorded) continue;
        if (rec.model && !/^claude-/.test(rec.model)) continue;   // simulace a testy (model 'sim', 'simulace'…) nesmí kazit odhad ceny
        const sk = statKey(k.split(':')[0], cfg), s = st[sk] || { n: 0, sum: 0 };
        if (s.n >= 40) { s.sum *= 39 / 40; s.n = 39; }
        s.n++; s.sum += o; st[sk] = s; rec.recorded = true;
      }
      localStorage.setItem(OUT_STATS_KEY, JSON.stringify(st));
    } catch (e) { /* jen pomůcka */ }
  }
  function outTokens(pass, cfg, stats) {
    const s = stats[statKey(pass, cfg)];
    if (s && s.n >= 3) return s.sum / s.n;
    return OUT_TOK[pass] * (EFFORT_K[cfg.effort] || 1) * (cfg.output === 'compact' && pass !== 'overview' ? COMPACT_K : 1);
  }
  function estimate(sheet, cfg) {
    const { tiles, jobs, depth, skipped } = plan(sheet, cfg);
    const maxSide = cfg.maxImage || 2400, stats = loadOutStats();
    let inTok = 0, writeTok = 0, readTok = 0, outTok = 0, sec = 0;
    const imgSeen = new Set(), fsSeen = new Set();
    jobs.forEach((j, i) => {
      const fs = fewshotTok(cfg, j.pass);                          // [few-shot] ukázky: zápis do cache jednou na průchod, pak čtení
      if (fs && fsSeen.has(j.pass)) readTok += fs; else if (fs) { fsSeen.add(j.pass); writeTok += fs; }
      const L = Math.max(j.tile.w, j.tile.h), s = Math.min(1, fitSide(j.tile.w, j.tile.h, maxSide) / L);
      const img = imgTokens(Math.round(j.tile.w * s), Math.round(j.tile.h * s));
      if (i === 0) writeTok += SYSTEM_TOK; else readTok += SYSTEM_TOK;   // system prompt: jeden zápis, pak čtení z cache
      if (j.cacheImage && imgSeen.has(j.ti)) readTok += img;
      else if (j.cacheImage) { imgSeen.add(j.ti); writeTok += img; } else inTok += img;
      inTok += 250 + (j.pass === 'check' ? 3000 : 0);
      const o = outTokens(j.pass, cfg, stats);
      outTok += o; sec += 10 + o / 60;                            // ≈ 60 tokenů/s výstupu + režie požadavku
    });
    const conc = Math.min(3, jobs.length);
    const p = PRICES[cfg.model] || PRICES['claude-opus-5-5'];
    const k = cfg.batch ? 0.5 : 1;                                // Message Batches: poloviční cena všech tokenů
    const usd = k * (inTok * p[0] + writeTok * p[0] * 1.25 + readTok * p[2] + outTok * p[1]) / 1e6;
    return { requests: jobs.length, tiles: tiles.length, skipped, passes: depth.passes.length, check: depth.check, batch: !!cfg.batch,
      input: Math.round(inTok + writeTok + readTok), output: Math.round(outTok), minutes: sec / conc / 60, usd, czk: usd * CZK_PER_USD };
  }
  function describeEstimate(e) {
    const tis = (n) => Math.round(n / 1000);
    const min = e.batch ? 'obvykle do 1 h (nejvýš 24 h)' : e.minutes < 1.5 ? '1–2 min' : `${Math.max(1, Math.round(e.minutes * 0.7))}–${Math.round(e.minutes * 1.3)} min`;
    const live = e.tiles - (e.skipped || 0);
    return `${e.requests} požadavků (${live} ${live === 1 ? 'výřez' : live > 1 && live < 5 ? 'výřezy' : 'výřezů'} × ${e.passes} ${e.passes === 1 ? 'průchod' : 'průchody'}` +
      `${e.check ? ' + kontrola úplnosti' : ''}${e.tiles > 1 ? ' + přehled' : ''}${e.skipped ? `; ${e.skipped} prázdných výřezů se neposílá` : ''}), ` +
      `≈ ${tis(e.input)} tis. vstupních a ${tis(e.output)} tis. výstupních tokenů, ≈ ${min}, ≈ $${e.usd.toFixed(e.usd < 1 ? 2 : 1)} (≈ ${Math.round(e.czk)} Kč)` +
      `${e.batch ? ' – dávkové čtení se slevou 50 %' : ''}`;
  }

  function friendlyError(A, e) {
    if (A && e instanceof A.AuthenticationError) return 'Neplatný API klíč (401). Zkontrolujte klíč v Nastavení.';
    if (A && e instanceof A.PermissionDeniedError) return 'Klíč nemá oprávnění k tomuto modelu (403).';
    if (A && e instanceof A.NotFoundError) return 'Model nenalezen (404) – zkontrolujte model v Nastavení.';
    if ((A && e instanceof A.RateLimitError) || (e && e.status === 429)) return 'Překročen limit API (429) ani po opakovaném čekání. Hotové části jsou uložené – za pár minut dejte „Dokončit čtení“.';
    if (e && e.status === 529) return 'Servery Claude jsou přetížené (529) ani po opakovaném čekání. Hotové části jsou uložené – za chvíli dejte „Dokončit čtení“.';
    if (A && e instanceof A.BadRequestError) return 'Chybný požadavek (400): ' + (e.message || '');
    if ((A && e instanceof A.APIConnectionError) || transientKind(e) === 'net') return 'Spojení se serverem Anthropic se přerušilo (internet, appka na pozadí nebo zhasnutá obrazovka): ' + (e.message || '');
    if (A && e instanceof A.APIError) return `Chyba API (${e.status || '?'}): ${e.message}`;
    return e && e.message ? e.message : String(e);
  }
  /** chyby, po kterých nemá smysl posílat další části */
  const isFatal = (A, e) => !!(e && (e.fatal || (A && (e instanceof A.AuthenticationError || e instanceof A.PermissionDeniedError || e instanceof A.NotFoundError))));

  /* ---------- [few-shot, VYPNUTO – čeká na ostré čtení s klíčem] ukázky správného čtení z projektů kanceláře ----------
     Balík vzniká lokálně (nastroje/uceni/uceni.py fewshot --balik → fewshot_balik.json, mimo git) a do appky se dá
     přes AI.setFewshot(balík). Ukázky jdou jen s cfg.fewshot === true: před skutečný výřez se vloží dvojice
     uživatel (obrázek ukázky) → asistent (vzorový JSON, jen klíče průchodu). Poslední ukázka nese zarážku cache,
     takže se ukázky zaplatí jednou (zápis 1,25×) a další výřezy je čtou z cache (0,05× ceny vstupu).
     Přehled listu a kontrola úplnosti ukázky nedostávají (ukázky jsou výřezy, kontrola vrací jen chybějící prvky).
     Bez balíku nebo s cfg.fewshot ≠ true je požadavek bajt po bajtu stejný jako dřív. */
  const FS_MAX = 4;
  let FEWSHOT = [];
  function setFewshot(bundle, opts = {}) {
    const list = bundle && bundle.format === 'vykresy-fewshot' && Array.isArray(bundle.ukazky) ? bundle.ukazky : [];
    FEWSHOT = list.filter(u => u && u.b64 && u.answer && u.w > 0 && u.h > 0 && (u.overeno || opts.all))
      .slice(0, FS_MAX).map(u => ({ id: String(u.id || ''), media_type: u.media_type || 'image/jpeg', b64: u.b64, w: u.w, h: u.h, answer: u.answer }));
    return FEWSHOT.length;
  }
  const fewshotOn = (cfg, pass) => !!(cfg && cfg.fewshot === true && FEWSHOT.length && PASSES[pass] && pass !== 'overview' && pass !== 'check');
  /** zprávy s ukázkami pro průchod `pass` (prázdné, když je few-shot vypnutý) */
  function fewshotTurns(cfg, pass) {
    if (!fewshotOn(cfg, pass)) return [];
    const keys = PASSES[pass].keys, msgs = [];
    FEWSHOT.forEach((u, i) => {
      const ans = {};
      keys.forEach(k => { if (u.answer[k] !== undefined) ans[k] = u.answer[k]; });
      msgs.push({ role: 'user', content: [
        { type: 'image', source: { type: 'base64', media_type: u.media_type, data: u.b64 } },
        { type: 'text', text: `UKÁZKA ${i + 1} z ${FEWSHOT.length}: výřez z JINÉHO výkresu téže kanceláře a jeho správné přečtení (vzor zápisu, značek, kót a jednotek). Rozměr obrázku: ${u.w} × ${u.h} px.\n${PASSES[pass].focus}\nVrať JSON jen s klíči: ${keys.join(', ')} (ostatní klíče vynech).` },
      ] });
      msgs.push({ role: 'assistant', content: [{ type: 'text', text: JSON.stringify(ans) }] });
    });
    msgs[msgs.length - 1].content[0].cache_control = { type: 'ephemeral' };
    return msgs;
  }
  /** tokeny ukázek jednoho požadavku (pro odhad ceny) */
  const fewshotTok = (cfg, pass) => fewshotOn(cfg, pass) ? FEWSHOT.reduce((a, u) => a + imgTokens(u.w, u.h) + 150 + Math.round(JSON.stringify(u.answer).length / 3), 0) : 0;

  /** parametry požadavku (stejné pro živé čtení i dávku); cacheImage = obrázek výřezu do cache (víc průchodů téhož výřezu);
      opts.pass = průchod (jen pro few-shot ukázky) */
  function buildParams(cfg, b64, userText, opts = {}) {
    const image = { type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data: b64 } };
    if (opts.cacheImage) image.cache_control = { type: 'ephemeral' };
    const shots = fewshotTurns(cfg, opts.pass);
    if (shots.length) {
      return {
        model: cfg.model,
        max_tokens: 64000,
        thinking: { type: 'adaptive' },
        system: [{ type: 'text', text: SYSTEM, cache_control: { type: 'ephemeral' } }],
        output_config: { effort: cfg.effort },
        messages: [...shots, { role: 'user', content: [image, { type: 'text', text: userText }] }],
      };
    }
    return {
      model: cfg.model,
      max_tokens: 64000,
      thinking: { type: 'adaptive' },
      system: [{ type: 'text', text: SYSTEM, cache_control: { type: 'ephemeral' } }],   // stejné pro všechny části → čtení z cache
      output_config: { effort: cfg.effort },
      messages: [{ role: 'user', content: [image, { type: 'text', text: userText }] }],
    };
  }
  /** text a data z hotové odpovědi; chyby odmítnutí / useknutí / neplatného JSON */
  const msgText = (msg) => (msg && Array.isArray(msg.content) ? msg.content : []).filter(b => b && b.type === 'text').map(b => b.text || '').join('');
  /**
   * Text → data části. Platný JSON → {data}. Useknutý / poškozený JSON → zachrání se hotové prvky
   * ({data, truncated: true}) – zaplacená odpověď se tak nezahodí. Nedá-li se zachránit nic, vyhodí chybu.
   */
  function textToData(text, why) {
    try { return { data: toResult(parseJson(text)) }; } catch (e) {
      const raw = salvageJson(text);
      let data = null;
      try { data = raw ? toResult(raw) : null; } catch (x) { data = null; }
      if (data && (countItems(data) > 0 || why === 'max_tokens')) return { data, truncated: why || 'json', items: countItems(data) };
      const err = new Error(why === 'max_tokens' ? 'odpověď byla useknuta (příliš mnoho prvků) a nedá se z ní nic použít – zvolte v Nastavení více výřezů'
        : 'odpověď modelu není platný JSON (' + e.message + ')');
      if (why === 'max_tokens') err.truncated = true; else err.badJson = true;
      throw err;
    }
  }
  /** text a data z hotové odpovědi; chyby odmítnutí / useknutí / neplatného JSON */
  function readMessage(msg) {
    if (msg.stop_reason === 'refusal') {
      const why = msg.stop_details && msg.stop_details.explanation ? ': ' + msg.stop_details.explanation : '';
      throw Object.assign(new Error('Model požadavek odmítl' + why), { refusal: true });
    }
    const text = msgText(msg);
    return { text, ...textToData(text, msg.stop_reason === 'max_tokens' ? 'max_tokens' : '') };
  }

  /* [spolehlivost] hlídání zaseknutého spojení: když proud odpovědi nepošle nic (ani ping) déle než IDLE_MS,
     pokus se ukončí a zopakuje – jinak by čtení po výpadku sítě nebo uspání telefonu viselo donekonečna. */
  const IDLE_MS = 180000;
  const stalledErr = (s) => Object.assign(new Error(`spojení se zaseklo – ${Math.round(s)} s bez odpovědi serveru (timeout)`), { name: 'StreamStalled', stalled: true });

  /**
   * Jeden požadavek (proud). opts.onRaw(rec) se zavolá s každou zaplacenou odpovědí HNED po přijetí – ještě před
   * zpracováním (rec = {text, stop, usage, model}); u přerušeného proudu s rozepsaným textem (partial: true).
   */
  async function callClaude(client, A, cfg, b64, userText, signal, opts = {}) {
    let lastErr = null;
    const usage = { input_tokens: 0, output_tokens: 0, cache_read: 0, cache_write: 0 };
    const addU = (u) => { u = u || {}; usage.input_tokens += u.input_tokens || 0; usage.output_tokens += u.output_tokens || 0; usage.cache_read += u.cache_read_input_tokens || 0; usage.cache_write += u.cache_creation_input_tokens || 0; };
    const idleMs = opts.idleMs || IDLE_MS;
    for (let attempt = 0; attempt < 2; attempt++) {
      const params = buildParams(cfg, b64, userText + (attempt ? '\nPOZOR: předchozí odpověď nebyla platný JSON. Vrať jen samotný JSON objekt, nic jiného.' : ''), opts);
      let msg, stream = null;
      // vlastní AbortController: zrušení zvenku + hlídání nečinnosti
      const ac = new AbortController();
      const onAbort = () => ac.abort();
      if (signal) { if (signal.aborted) ac.abort(); else signal.addEventListener('abort', onAbort, { once: true }); }
      let last = Date.now(), stalled = false;
      const dog = setInterval(() => { if (Date.now() - last > idleMs) { stalled = true; ac.abort(); } }, Math.min(5000, Math.max(20, idleMs / 4)));
      const started = (st) => { stream = st; try { st.on('streamEvent', () => { last = Date.now(); if (opts.onStart) opts.onStart(); }); } catch (x) { /* starší SDK */ } return st; };
      try {
        try {
          // server-side fallback: když model požadavek odmítne, API ho zopakuje na záložním modelu
          msg = await started(client.beta.messages.stream({ ...params, betas: ['server-side-fallback-2026-07-01'], fallbacks: 'default' }, { signal: ac.signal })).finalMessage();
        } catch (e) {
          if (A && e instanceof A.BadRequestError && /fallback/i.test(e.message || '')) {
            last = Date.now();
            msg = await started(client.messages.stream(params, { signal: ac.signal })).finalMessage();
          } else throw e;
        }
      } catch (e) {
        // přerušený proud: rozepsaný (zaplacený) text předat k uložení, chybu zařadit (zaseknutí = dočasná chyba)
        let snap = null; try { snap = stream && stream.currentMessage; } catch (x) { snap = null; }
        const err = stalled && !(signal && signal.aborted) ? stalledErr(idleMs / 1000) : e;
        const pt = msgText(snap);
        if (pt && opts.onRaw) { try { await opts.onRaw({ text: pt, stop: 'interrupted', partial: true, usage: snap.usage || null, model: snap.model || null }); } catch (x) { err.saveError = x; } }
        if (snap && snap.usage) { addU(snap.usage); err.usage = { ...usage }; }
        throw err;
      } finally {
        clearInterval(dog);
        if (signal) signal.removeEventListener('abort', onAbort);
      }
      addU(msg.usage);
      // 1) zaplacenou odpověď uložit HNED (dřív, než se zpracuje – zpracování může selhat)
      if (opts.onRaw) await opts.onRaw({ text: msgText(msg), stop: msg.stop_reason || '', usage: { ...usage }, model: msg.model || null });
      // 2) zpracování
      try {
        const r = readMessage(msg);
        return { text: r.text, data: r.data, truncated: r.truncated || null, items: r.items, usage, model: msg.model };
      } catch (e) {
        if (!e.badJson) { e.usage = usage; throw e; }     // odmítnutí / useknutí bez použitelných dat → neopakovat (platilo by se znovu)
        lastErr = e;
      }
    }
    const err = new Error('odpověď modelu není platný JSON (' + (lastErr && lastErr.message) + ')');
    err.usage = usage; err.badJson = true;
    throw err;
  }

  /* ---------- geometrie pro slučování ---------- */
  const norm = (s) => String(s || '').toLowerCase().replace(/[\s.,:;–—-]+/g, '');
  const inRect = (p, r) => p[0] >= r.x0 && p[0] < r.x1 && p[1] >= r.y0 && p[1] < r.y1;
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const rank = { high: 3, medium: 2, low: 1 };
  const bboxOf = (P) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const [x, y] of P) { if (x < x0) x0 = x; if (y < y0) y0 = y; if (x > x1) x1 = x; if (y > y1) y1 = y; }
    return { x0, y0, x1, y1 };
  };
  const iou = (a, b) => {
    const ix = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0)), iy = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
    const I = ix * iy, U = (a.x1 - a.x0) * (a.y1 - a.y0) + (b.x1 - b.x0) * (b.y1 - b.y0) - I;
    return U > 0 ? I / U : 0;
  };
  /** Sutherland–Hodgman: polygon oříznutý obdélníkem */
  function clipPoly(P, r) {
    const edges = [
      [p => p[0] >= r.x0, (a, b) => { const t = (r.x0 - a[0]) / (b[0] - a[0]); return [r.x0, a[1] + t * (b[1] - a[1])]; }],
      [p => p[0] <= r.x1, (a, b) => { const t = (r.x1 - a[0]) / (b[0] - a[0]); return [r.x1, a[1] + t * (b[1] - a[1])]; }],
      [p => p[1] >= r.y0, (a, b) => { const t = (r.y0 - a[1]) / (b[1] - a[1]); return [a[0] + t * (b[0] - a[0]), r.y0]; }],
      [p => p[1] <= r.y1, (a, b) => { const t = (r.y1 - a[1]) / (b[1] - a[1]); return [a[0] + t * (b[0] - a[0]), r.y1]; }],
    ];
    let out = P;
    for (const [inside, cut] of edges) {
      const src = out; out = [];
      for (let i = 0; i < src.length; i++) {
        const a = src[(i + src.length - 1) % src.length], b = src[i];
        if (inside(b)) { if (!inside(a)) out.push(cut(a, b)); out.push(b); } else if (inside(a)) out.push(cut(a, b));
      }
      if (!out.length) break;
    }
    return out;
  }
  /** Liang–Barsky: úsečka oříznutá obdélníkem → [x1,y1,x2,y2] nebo null */
  function clipSeg(x1, y1, x2, y2, r) {
    let t0 = 0, t1 = 1;
    const dx = x2 - x1, dy = y2 - y1;
    for (const [p, q] of [[-dx, x1 - r.x0], [dx, r.x1 - x1], [-dy, y1 - r.y0], [dy, r.y1 - y1]]) {
      if (p === 0) { if (q < 0) return null; continue; }
      const t = q / p;
      if (p < 0) { if (t > t1) return null; if (t > t0) t0 = t; } else { if (t < t0) return null; if (t < t1) t1 = t; }
    }
    return [x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy];
  }
  /** lomená čára oříznutá obdélníkem → seznam kusů */
  function clipPolyline(P, r) {
    const pieces = []; let cur = null;
    for (let i = 1; i < P.length; i++) {
      const c = clipSeg(P[i - 1][0], P[i - 1][1], P[i][0], P[i][1], r);
      if (!c) { cur = null; continue; }
      const a = [c[0], c[1]], b = [c[2], c[3]];
      if (cur && dist(cur[cur.length - 1], a) < 1e-6) cur.push(b);
      else { cur = [a, b]; pieces.push(cur); }
      if (dist(b, P[i]) > 1e-6) cur = null;                       // úsečka opustila obdélník
    }
    return pieces.filter(p => p.length >= 2 && dist(p[0], p[p.length - 1]) > 0.5);
  }
  /** spojí lomené čáry, které na sebe navazují (konec ≈ začátek) */
  function joinPolylines(items, getP, setP, same, tol) {
    const out = items.slice();
    let changed = true;
    while (changed) {
      changed = false;
      outer: for (let i = 0; i < out.length; i++) for (let j = 0; j < out.length; j++) {
        if (i === j || !same(out[i], out[j])) continue;
        const a = getP(out[i]), b = getP(out[j]);
        let m = null;
        if (dist(a[a.length - 1], b[0]) < tol) m = a.concat(b.slice(1));
        else if (dist(a[a.length - 1], b[b.length - 1]) < tol) m = a.concat(b.slice(0, -1).reverse());
        else if (dist(a[0], b[0]) < tol) m = a.slice().reverse().concat(b.slice(1));
        if (m) { setP(out[i], m); out.splice(j, 1); changed = true; break outer; }
      }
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

  /** úsečky stejného druhu ležící na jedné přímce a dotýkající se → jedna úsečka */
  function mergeSegs(segs, tol) {
    const out = [];
    for (const s0 of segs) {
      const s = { ...s0 };
      const L = Math.hypot(s.x2 - s.x1, s.y2 - s.y1);
      if (L < 1) continue;
      let merged = false;
      for (const u of out) {
        if (u.kind !== s.kind) continue;
        const Lu = Math.hypot(u.x2 - u.x1, u.y2 - u.y1), ux = (u.x2 - u.x1) / Lu, uy = (u.y2 - u.y1) / Lu;
        const sx = (s.x2 - s.x1) / L, sy = (s.y2 - s.y1) / L;
        if (Math.abs(ux * sy - uy * sx) > 0.05) continue;                                   // různý směr (> ~3°)
        const off = (p) => Math.abs((p[0] - u.x1) * uy - (p[1] - u.y1) * ux);
        if (off([s.x1, s.y1]) > tol || off([s.x2, s.y2]) > tol) continue;
        const pr = (p) => (p[0] - u.x1) * ux + (p[1] - u.y1) * uy;
        const a = pr([s.x1, s.y1]), b = pr([s.x2, s.y2]), lo = Math.min(a, b), hi = Math.max(a, b);
        if (lo > Lu + tol || hi < -tol) continue;                                            // nedotýkají se
        const n0 = Math.min(0, lo), n1 = Math.max(Lu, hi);
        const bx = u.x1, by = u.y1;
        u.x1 = bx + ux * n0; u.y1 = by + uy * n0; u.x2 = bx + ux * n1; u.y2 = by + uy * n1;
        merged = true; break;
      }
      if (!merged) out.push(s);
    }
    return out;
  }

  /** kóty: spojení kusů useknutých hranicí výřezu, odstranění duplicit, rozpory čtení → upozornění */
  function mergeDims(entries, tol, warn, unread) {
    const edgeTol = tol * 0.6;
    const clippedEnds = (d, t) => {
      if (!t) return [false, false];
      const near = (x, y) => (Math.abs(x - t.x) < edgeTol && t.x > 0.5) || (Math.abs(x - (t.x + t.w)) < edgeTol && t.x + t.w < t.W - 0.5) ||
        (Math.abs(y - t.y) < edgeTol && t.y > 0.5) || (Math.abs(y - (t.y + t.h)) < edgeTol && t.y + t.h < t.H - 0.5);
      return [near(d.x1, d.y1), near(d.x2, d.y2)];
    };
    const orientD = (d) => {                                    // kóty bývají vodorovné/svislé – volnější mez než u zdí
      const dx = Math.abs(d.x2 - d.x1), dy = Math.abs(d.y2 - d.y1);
      return dy < dx * 0.15 ? 'h' : dx < dy * 0.15 ? 'v' : 'd';
    };
    const recs = entries.map(({ it, s }) => {
      const d = { ...it }, o = orientD(d), c = clippedEnds(d, s.tile);
      let a0, a1, perp;
      if (o === 'h') { a0 = Math.min(d.x1, d.x2); a1 = Math.max(d.x1, d.x2); perp = (d.y1 + d.y2) / 2; }
      else if (o === 'v') { a0 = Math.min(d.y1, d.y2); a1 = Math.max(d.y1, d.y2); perp = (d.x1 + d.x2) / 2; }
      const unknown = d.value_text.trim() === '?' || (d.value_text.trim() === '' && d.value_mm == null);
      return { d, o, a0, a1, perp, clipped: c[0] || c[1], unknown };
    });
    const sameVal = (p, q) => norm(p.d.value_text) === norm(q.d.value_text) || (p.d.value_mm != null && p.d.value_mm === q.d.value_mm);
    const sameEnds = (p, q) => Math.min(
      Math.max(dist([p.d.x1, p.d.y1], [q.d.x1, q.d.y1]), dist([p.d.x2, p.d.y2], [q.d.x2, q.d.y2])),
      Math.max(dist([p.d.x1, p.d.y1], [q.d.x2, q.d.y2]), dist([p.d.x2, p.d.y2], [q.d.x1, q.d.y1]))) < tol;
    const out = [];
    for (const r of recs) {
      let done = false;
      for (const u of out) {
        if (!u.unknown && !r.unknown && sameVal(u, r) && sameEnds(u, r)) {          // táž kóta (i když jednou vyšla mírně šikmá)
          if ((rank[r.d.confidence] || 0) > (rank[u.d.confidence] || 0)) u.d.confidence = r.d.confidence;
          done = true; break;
        }
        if (u.o !== r.o) continue;
        if (r.o === 'd') {
          if (sameVal(u, r) && dist([u.d.text_x, u.d.text_y], [r.d.text_x, r.d.text_y]) < tol) { done = true; break; }
          continue;
        }
        if (Math.abs(u.perp - r.perp) > tol * 0.6) continue;
        // kusy téže kóty z různých výřezů se překrývají aspoň o pás překryvu výřezů;
        // sousední úseky řetězce mají jen společný bod (překryv ≈ 0) → nespojovat
        const ov = Math.min(u.a1, r.a1) - Math.max(u.a0, r.a0), short = Math.min(u.a1 - u.a0, r.a1 - r.a0);
        const strong = ov > Math.min(tol, 0.5 * short) && ov > 0.2 * short;
        const piece = (u.clipped || r.clipped) && strong;
        const wild = (u.unknown || r.unknown) && piece;
        if ((sameVal(u, r) && !u.unknown && (ov > 0.5 * short || piece)) || wild) {
          // stejná kóta z více výřezů → sjednotit rozsah (useknuté konce prodloužit)
          const L1 = u.a1 - u.a0, L2 = r.a1 - r.a0;
          u.perp = (u.perp * L1 + r.perp * L2) / (L1 + L2 || 1);
          u.a0 = Math.min(u.a0, r.a0); u.a1 = Math.max(u.a1, r.a1);
          if (u.unknown && !r.unknown) { u.d = { ...r.d }; u.unknown = false; }
          else if ((rank[r.d.confidence] || 0) > (rank[u.d.confidence] || 0) && !r.unknown) u.d.confidence = r.d.confidence;
          if (!r.unknown && r.d.note && !u.d.note) u.d.note = r.d.note;
          if (!r.unknown && r.d.value_alt_mm != null && u.d.value_alt_mm == null) u.d.value_alt_mm = r.d.value_alt_mm;
          u.clipped = u.clipped && r.clipped;
          done = true; break;
        }
        const sameSpan = Math.abs(u.a0 - r.a0) < tol && Math.abs(u.a1 - r.a1) < tol;
        if (!sameVal(u, r) && !u.unknown && !r.unknown && sameSpan && dist([u.d.text_x, u.d.text_y], [r.d.text_x, r.d.text_y]) < tol * 1.5) {
          // stejná kóta přečtená různě → ponechat jistější, nahlásit
          const better = (rank[r.d.confidence] || 0) > (rank[u.d.confidence] || 0);
          const a = u.d.value_text, b = r.d.value_text;
          if (better) u.d = { ...r.d, x1: u.d.x1, y1: u.d.y1, x2: u.d.x2, y2: u.d.y2 };
          if (!better || u.d.confidence !== 'high') u.d.confidence = 'low';
          warn.push(`Kóta přečtena různě: „${a}“ / „${b}“ – použito „${u.d.value_text}“, zkontrolujte.`);
          const tx = u.d.text_x, ty = u.d.text_y, R = tol;
          unread.push({ x0: tx - R, y0: ty - R, x1: tx + R, y1: ty + R, what: 'kóta', note: `přečteno různě: ${a} / ${b}` });
          done = true; break;
        }
      }
      if (!done) out.push(r);
    }
    return out.filter(r => !r.unknown).map(r => {
      const d = r.d;
      if (r.o === 'h') { const left = d.x1 <= d.x2; d.x1 = left ? r.a0 : r.a1; d.x2 = left ? r.a1 : r.a0; d.y1 = d.y2 = r.perp; }
      if (r.o === 'v') { const up = d.y1 <= d.y2; d.y1 = up ? r.a0 : r.a1; d.y2 = up ? r.a1 : r.a0; d.x1 = d.x2 = r.perp; }
      return d;
    });
  }

  /**
   * Sloučení výsledků. sources = [{kind:'overview'|'tile'|'check', pass, tile, data}] (data v px listu).
   * Pořadí přednosti: prvky z jádra výřezu → z překryvu → z kontroly úplnosti → z přehledu.
   */
  function merge(sources, W, H) {
    const tol = Math.hypot(W, H) * 0.012;
    const warn = [], unread = [];
    for (const s of sources) if (s.tile) { s.tile.W = W; s.tile.H = H; }
    const isTile = (s) => s.kind !== 'overview';
    const ordered = (key, anchor) => {
      const core = [], rest = [], chk = [], ov = [];
      for (const s of sources) for (const it of (s.data[key] || [])) {
        const e = { it, s };
        if (s.kind === 'overview') ov.push(e);
        else if (s.kind === 'check') chk.push(e);
        else (!s.tile || inRect(anchor(it), s.tile.core) ? core : rest).push(e);
      }
      return core.concat(rest, chk, ov);
    };
    const dedupe = (entries, same) => {
      const out = [];
      for (const e of entries) if (!out.some(o => same(o.it, e.it))) out.push(e);
      return out.map(e => e.it);
    };
    const mid = (o) => [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2];
    const boxMid = (o) => [(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2];

    // texty: shoda textu a polohy; useknutý text u hranice výřezu nahradí celý
    const nearEdge = (p, t) => t && ((p[0] - t.x < t.w * 0.15 && t.x > 0.5) || (t.x + t.w - p[0] < t.w * 0.15 && t.x + t.w < W - 0.5) ||
      (p[1] - t.y < t.h * 0.15 && t.y > 0.5) || (t.y + t.h - p[1] < t.h * 0.15 && t.y + t.h < H - 0.5));
    const texts = [];
    for (const e of ordered('texts', t => [t.x, t.y])) {
      const a = norm(e.it.text);
      if (!a) continue;
      let skip = false;
      for (let i = 0; i < texts.length; i++) {
        const o = texts[i], b = norm(o.it.text), d = dist([o.it.x, o.it.y], [e.it.x, e.it.y]);
        if (a === b && d < tol) { skip = true; break; }
        if (a.length >= 3 && b.length >= 3 && d < tol * 3 && a !== b) {
          if (b.includes(a) && nearEdge([e.it.x, e.it.y], e.s.tile)) { skip = true; break; }
          if (a.includes(b) && nearEdge([o.it.x, o.it.y], o.s.tile)) { texts[i] = e; skip = true; break; }
        }
      }
      if (!skip) texts.push(e);
    }

    // šrafy, izolace, čáry: kusy z výřezů oříznout na jádro výřezu → navazují bez překryvu
    const hatches = [];
    for (const s of sources) for (const h of (s.data.hatch_regions || [])) {
      const P = s.tile && isTile(s) ? clipPoly(h.polygon, s.tile.core) : h.polygon;
      if (P.length < 3) continue;
      const b = bboxOf(P);
      if ((b.x1 - b.x0) < 1 || (b.y1 - b.y0) < 1) continue;
      if (hatches.some(o => o.pattern === h.pattern && iou(bboxOf(o.polygon), b) > 0.5)) continue;
      hatches.push({ ...h, polygon: P });
    }
    let insul = [];
    for (const s of sources) for (const z of (s.data.insulation || [])) {
      const pieces = s.tile && isTile(s) ? clipPolyline(z.polyline, s.tile.core) : [z.polyline];
      for (const P of pieces) {
        const b = bboxOf(P);
        const pad = (r) => ({ x0: r.x0 - tol / 2, y0: r.y0 - tol / 2, x1: r.x1 + tol / 2, y1: r.y1 + tol / 2 });
        if (insul.some(o => o.kind === z.kind && iou(pad(bboxOf(o.polyline)), pad(b)) > 0.6)) continue;
        insul.push({ ...z, polyline: P });
      }
    }
    insul = joinPolylines(insul, z => z.polyline, (z, P) => { z.polyline = P; }, (a, b) => a.kind === b.kind, tol * 0.5);
    const segs = [];
    for (const s of sources) for (const l of (s.data.lines || [])) {
      const c = s.tile && isTile(s) ? clipSeg(l.x1, l.y1, l.x2, l.y2, s.tile.core) : [l.x1, l.y1, l.x2, l.y2];
      if (c) segs.push({ ...l, x1: c[0], y1: c[1], x2: c[2], y2: c[3] });
    }

    const tileWalls = sources.filter(s => isTile(s)).flatMap(s => s.data.walls || []);
    // spojování závisí na pořadí (kus se připojí, až když soused doroste) → opakovat, dokud ubývá
    const fix = (items, fn) => { let n; do { n = items.length; items = fn(items); } while (items.length < n); return items; };
    const dimsMerged = fix(mergeDims(ordered('dimensions', d => [d.text_x, d.text_y]), tol, warn, unread),
      (ds) => mergeDims(ds.map(it => ({ it, s: {} })), tol, warn, unread));

    // osy: kusy z výřezů oříznout na jádro a spojit; označení a kroužek z kusu, který leží na téže přímce
    const axPieces = [];
    for (const s of sources) for (const a of (s.data.axes || [])) {
      const c = s.tile && isTile(s) ? clipSeg(a.x1, a.y1, a.x2, a.y2, s.tile.core) : [a.x1, a.y1, a.x2, a.y2];
      if (c) axPieces.push({ kind: 'axis', x1: c[0], y1: c[1], x2: c[2], y2: c[3] });
    }
    const allAx = sources.flatMap(s => s.data.axes || []);
    const axes = fix(axPieces, (ss) => mergeSegs(ss, tol * 0.3)).map(g => {
      const L = Math.hypot(g.x2 - g.x1, g.y2 - g.y1) || 1, ux = (g.x2 - g.x1) / L, uy = (g.y2 - g.y1) / L;
      const on = (a) => Math.abs(((a.x1 + a.x2) / 2 - g.x1) * uy - ((a.y1 + a.y2) / 2 - g.y1) * ux) < tol * 0.3 &&
        Math.abs((a.x2 - a.x1) * uy - (a.y2 - a.y1) * ux) < 0.05 * Math.hypot(a.x2 - a.x1, a.y2 - a.y1) + 1;
      const mine = allAx.filter(on);
      const lab = mine.find(a => a.label) || {};
      const bub = mine.find(a => a.bubble_x != null) || {};
      return { label: lab.label || '', x1: g.x1, y1: g.y1, x2: g.x2, y2: g.y2, bubble_x: bub.bubble_x ?? null, bubble_y: bub.bubble_y ?? null };
    });
    // bloky poznámek / tabulek: překrývající se bloky → ponechat delší (useknutý blok nahradí celý)
    const notes = [];
    for (const e of ordered('notes', n => [(n.x0 + n.x1) / 2, (n.y0 + n.y1) / 2])) {
      const b = { x0: e.it.x0, y0: e.it.y0, x1: e.it.x1, y1: e.it.y1 }, t = norm(e.it.text);
      if (!t) continue;
      const i = notes.findIndex(o => iou(o, b) > 0.3 || norm(o.text) === t || (t.length > 20 && norm(o.text).includes(t)));
      if (i < 0) notes.push(e.it);
      else if (t.length > norm(notes[i].text).length) notes[i] = e.it;
    }
    const m = {
      drawing: null, title_block: null, title_block_bbox: null,
      walls: fix(tileWalls.length ? tileWalls : sources.flatMap(s => s.data.walls || []), (ws) => mergeWalls(ws, tol)),
      openings: dedupe(ordered('openings', mid), (a, b) => a.kind === b.kind && dist(mid(a), mid(b)) < tol * 1.5),
      dimensions: dimsMerged,
      axes,
      element_marks: dedupe(ordered('element_marks', e => [e.x, e.y]), (a, b) => norm(a.text) === norm(b.text) && dist([a.x, a.y], [b.x, b.y]) < tol),
      notes,
      levels: dedupe(ordered('levels', l => [l.x, l.y]), (a, b) => norm(a.text) === norm(b.text) && dist([a.x, a.y], [b.x, b.y]) < tol * 1.5),
      texts: texts.map(e => e.it),
      rooms: dedupe(ordered('rooms', r => [r.label_x, r.label_y]),
        (a, b) => (norm(a.number + a.name) === norm(b.number + b.name) || (a.number && norm(a.number) === norm(b.number))) && dist([a.label_x, a.label_y], [b.label_x, b.label_y]) < tol * 3),
      hatch_regions: hatches,
      insulation: insul,
      stairs: dedupe(ordered('stairs', st => { const l = st.lines[0] || { x1: 0, y1: 0 }; return [l.x1, l.y1]; }),
        (a, b) => { const p = a.lines[0] || { x1: 0, y1: 0 }, q = b.lines[0] || { x1: 0, y1: 0 }; return norm(a.label) === norm(b.label) && dist([p.x1, p.y1], [q.x1, q.y1]) < tol * 3; }),
      symbols: dedupe(ordered('symbols', boxMid), (a, b) => a.kind === b.kind && dist(boxMid(a), boxMid(b)) < tol),
      // osy navíc i jako čáry kind 'axis' – současný Python kreslí osy z lines (až bude číst axes, tyto kopie má přeskočit: `_from_axes`)
      lines: fix(segs, (ss) => mergeSegs(ss, tol * 0.3)).concat(axes.map(a => ({ kind: 'axis', x1: a.x1, y1: a.y1, x2: a.x2, y2: a.y2, _from_axes: true }))),
      unreadable: [],
      warnings: [],
    };
    m.unreadable = dedupe(ordered('unreadable', boxMid).concat(unread.map(it => ({ it, s: {} }))), (a, b) => dist(boxMid(a), boxMid(b)) < tol);

    // celkové údaje: přednost má přehled, prázdná pole doplní výřezy
    const withD = sources.filter(s => s.data.drawing);
    const base = sources.find(s => s.kind === 'overview') || withD.find(s => s.data.drawing.title || s.data.drawing.scale_denominator) || withD[0];
    m.drawing = { ...(base ? base.data.drawing : normalize({}, SCHEMA.properties.drawing)) };
    m.title_block = { ...(base ? base.data.title_block : normalize({}, SCHEMA.properties.title_block)), other: [] };
    for (const s of [base, ...sources].filter(Boolean)) {
      const d = s.data.drawing || {}, tb = s.data.title_block || {};
      for (const [k, v] of Object.entries(d)) if (v && !m.drawing[k] && k !== 'type') m.drawing[k] = v;
      if (m.drawing.type === 'jiny' && d.type && d.type !== 'jiny') m.drawing.type = d.type;
      if (!m.drawing.scale_denominator && d.scale_denominator) { m.drawing.scale_denominator = d.scale_denominator; m.drawing.scale_text = d.scale_text || m.drawing.scale_text; }
      for (const [k, v] of Object.entries(tb)) if (k !== 'other' && v && !m.title_block[k]) m.title_block[k] = v;
      for (const o of (tb.other || [])) if (!m.title_block.other.some(x => norm(x.key) === norm(o.key))) m.title_block.other.push(o);
    }
    // jednotky kót: z části, která je zdůvodnila (jinak by vyhrála výchozí hodnota šablony)
    const ue = [base, ...sources].find(s => s && s.data.drawing && s.data.drawing.unit_evidence);
    if (ue) { m.drawing.dimension_unit = ue.data.drawing.dimension_unit; m.drawing.unit_evidence = ue.data.drawing.unit_evidence; }
    const tbTile = sources.find(s => isTile(s) && s.data.title_block_bbox);
    const tbAny = sources.find(s => s.data.title_block_bbox);
    m.title_block_bbox = (tbTile || tbAny) ? (tbTile || tbAny).data.title_block_bbox : null;
    m.warnings = [...new Set(sources.flatMap(s => s.data.warnings || []).concat(warn))];
    return m;
  }

  /** co už je nalezeno ve výřezu – zhuštěný seznam v px obrázku výřezu (pro kontrolu úplnosti) */
  function foundList(m, t) {
    const r = { x0: t.x, y0: t.y, x1: t.x + t.w, y1: t.y + t.h };
    const s = t.scale || 1, X = (x) => Math.round((x - t.x) * s), Y = (y) => Math.round((y - t.y) * s);
    const inT = (x, y) => inRect([x, y], r);
    const segIn = (o) => !!clipSeg(o.x1, o.y1, o.x2, o.y2, r);
    const bb = (b) => [X(b.x0), Y(b.y0), X(b.x1), Y(b.y1)];
    const out = {
      walls: m.walls.filter(segIn).map(w => [X(w.x1), Y(w.y1), X(w.x2), Y(w.y2)]),
      openings: m.openings.filter(o => segIn(o)).map(o => [o.kind, o.label, X(o.x1), Y(o.y1), X(o.x2), Y(o.y2)]),
      dimensions: m.dimensions.filter(d => inT(d.text_x, d.text_y) || segIn(d)).map(d => [d.value_text, X(d.x1), Y(d.y1), X(d.x2), Y(d.y2)]),
      levels: m.levels.filter(l => inT(l.x, l.y)).map(l => [l.text, X(l.x), Y(l.y)]),
      axes: m.axes.filter(segIn).map(a => [a.label, X(a.x1), Y(a.y1), X(a.x2), Y(a.y2)]),
      element_marks: m.element_marks.filter(e => inT(e.x, e.y)).map(e => [e.text, X(e.x), Y(e.y)]),
      notes: m.notes.filter(n => iou(n, r) > 0).map(n => [n.kind, n.text.slice(0, 40), ...bb(n)]),
      texts: m.texts.filter(x => inT(x.x, x.y)).map(x => [x.text, X(x.x), Y(x.y)]),
      rooms: m.rooms.filter(x => inT(x.label_x, x.label_y)).map(x => [x.number, x.name, X(x.label_x), Y(x.label_y)]),
      hatch_regions: m.hatch_regions.filter(h => { const b = bboxOf(h.polygon); return iou(b, r) > 0 || inT(b.x0, b.y0); }).map(h => [h.pattern, ...bb(bboxOf(h.polygon))]),
      insulation: m.insulation.filter(z => z.polyline.some(p => inT(p[0], p[1]))).map(z => [z.kind, z.label, ...bb(bboxOf(z.polyline))]),
      stairs: m.stairs.filter(st => st.lines.some(segIn)).map(st => [st.label, st.lines.length]),
      symbols: m.symbols.filter(y => inT((y.x0 + y.x1) / 2, (y.y0 + y.y1) / 2)).map(y => [y.kind, y.label, ...bb(y)]),
      lines: m.lines.filter(l => !l._from_axes && segIn(l)).map(l => [l.kind, X(l.x1), Y(l.y1), X(l.x2), Y(l.y2)]),
      unreadable: m.unreadable.filter(u => inT((u.x0 + u.x1) / 2, (u.y0 + u.y1) / 2)).map(u => [u.what, ...bb(u)]),
    };
    for (const k of Object.keys(out)) if (!out[k].length) delete out[k];
    return out;
  }

  function jobText(j, t) {
    const head = `Rozměr obrázku: ${t.out_w} × ${t.out_h} px.\n`;
    const keys = PASSES[j.pass].keys;
    const keysTxt = `Vrať JSON jen s klíči: ${keys.join(', ')} (ostatní klíče vynech).`;
    if (j.pass === 'overview') return `${head}${PASSES.overview.focus}\n${keysTxt}`;
    const where = j.tile.cols * j.tile.rows > 1
      ? `Toto je VÝŘEZ listu (${j.tile.label}); sousední výřezy se překrývají asi o ${j.tile.overlap_mm} mm. Zdi, čáry, šrafy, izolace a kóty přesahující okraj zakresli až k okraji obrázku. Texty a čísla useknutá okrajem vynech (celé jsou v sousedním výřezu). Razítko vyplň, jen když je ve výřezu celé.`
      : 'Toto je celý list výkresu.';
    if (j.pass === 'check') {
      return `${head}${where}\nKONTROLA ÚPLNOSTI. Z tohoto obrázku už bylo přečteno (souřadnice v px tohoto obrázku; zdi a čáry [x1,y1,x2,y2], kóty [číslo,x1,y1,x2,y2], texty [text,x,y], šrafy, izolace, symboly a nečitelná místa s obdélníkem [x0,y0,x1,y1]):\n` +
        `${JSON.stringify(j.found || {})}\n` +
        'Projdi obrázek systematicky po pásech shora dolů, zleva doprava, a najdi VŠE, co v seznamu CHYBÍ: každý úsek každého kótovacího řetězce na všech stranách (vnější, vnitřní, drobné tloušťky, svislé, kóty os, celkové; dvojí hodnoty v závorce, ruční opravy), výškové kóty, osy a jejich kroužky, označení prvků v kroužcích a rámečcích, každý text a řádek popisu, bloky poznámek, skladeb a tabulek, čísla a názvy místností, plochy, značky řezů, šipky, šrafované plochy (i sloupy), izolace, úhlopříčky polí a prostupů, ostatní čáry, otvory a zdi. ' +
        'Vrať JSON JEN s chybějícími prvky (co už v seznamu je, NEOPAKUJ); když nic nechybí, vrať prázdné seznamy. Zjevnou chybu v seznamu (špatně přečtené číslo, chybný text) napiš do warnings a místo dej do unreadable. Nečitelná místa vždy do unreadable.\n' + keysTxt;
    }
    return `${head}${where}\n${PASSES[j.pass].focus}\n${keysTxt}${compactText(j, t)}`;
  }
  /** [úspora, volitelné] úsporný výstup: bez prázdných klíčů a jen prvky z jádra výřezu (překryv čte soused) */
  function compactText(j, t) {
    if (!j.compact) return '';
    let s = '\nÚSPORNÝ ZÁPIS: klíče s hodnotou null, "" nebo false a thickness_px/height_px/angle_deg rovné 0 vynech (program je doplní); výčtové hodnoty (kind, category, confidence, material, chain_role…) piš vždy.';
    const c = j.tile.core, sc = t.scale || 1;
    if (j.tile.cols * j.tile.rows > 1 && c) {
      const X = (x) => Math.round((x - t.x) * sc), Y = (y) => Math.round((y - t.y) * sc), m = Math.round(0.5 * Math.min(c.x1 - c.x0, c.y1 - c.y0) * 0.1 * sc);
      s += ` Uváděj jen prvky, jejichž střed (u kót střed čísla, u čar a zdí kterýkoli bod) leží v obdélníku x ${Math.max(0, X(c.x0) - m)}–${X(c.x1) + m}, y ${Math.max(0, Y(c.y0) - m)}–${Y(c.y1) + m} px; prvky celé mimo něj přečte sousední výřez.`;
    }
    return s;
  }

  /* ---------- odolnost: dočasné chyby, limity API, viditelnost ---------- */
  const hdr = (e, k) => { try { const h = e && (e.headers || (e.response && e.response.headers)); return h ? (typeof h.get === 'function' ? h.get(k) : h[k]) : null; } catch (x) { return null; } };
  const apiType = (e) => (e && e.error && ((e.error.error && e.error.error.type) || e.error.type)) || '';
  /** 'rate' = limit / přetížení (počkat, snížit souběh), 'net' = dočasná síťová / serverová chyba, null = neopakovat */
  function transientKind(e) {
    if (!e || e.fatal || e.name === 'AbortError') return null;
    const st = e.status, t = apiType(e), m = String(e.message || '');
    if (st === 429 || st === 529 || /rate_limit|overloaded/.test(t) || /\b(429|529)\b|overloaded|rate.?limit/i.test(m)) return 'rate';
    if ([408, 409, 500, 502, 503, 504].includes(st) || t === 'api_error') return 'net';
    if (/APIConnection|ConnectionError|Timeout/i.test(e.name || (e.constructor && e.constructor.name) || '')) return 'net';
    if (e.name === 'TypeError' && /load failed|failed to fetch|network|fetch/i.test(m)) return 'net';
    if (/network|load failed|failed to fetch|connection (error|reset|closed)|timed? ?out|socket|ECONN|stream (ended|closed)|premature/i.test(m)) return 'net';
    return null;
  }
  /** jak dlouho počkat (ms): podle retry-after z API, jinak exponenciálně */
  function retryDelay(e, attempt, kind) {
    const ms = parseFloat(hdr(e, 'retry-after-ms'));
    if (Number.isFinite(ms) && ms > 0) return Math.min(ms, 180000);
    const s = parseFloat(hdr(e, 'retry-after'));
    if (Number.isFinite(s) && s >= 0) return Math.min(Math.max(s, 1) * 1000, 180000);
    const base = kind === 'rate' ? 15000 : 4000;
    return Math.min(base * Math.pow(2, attempt) * (0.85 + Math.random() * 0.3), kind === 'rate' ? 120000 : 60000);
  }
  const abortErr = () => new DOMException('Zrušeno', 'AbortError');
  function sleep(ms, signal) {
    return new Promise((res, rej) => {
      if (signal && signal.aborted) return rej(abortErr());
      const t = setTimeout(() => { if (signal) signal.removeEventListener('abort', on); res(); }, ms);
      const on = () => { clearTimeout(t); rej(abortErr()); };
      if (signal) signal.addEventListener('abort', on, { once: true });
    });
  }
  /** [spolehlivost] offline: nic neposílat (neplýtvat pokusy), počkat na připojení */
  const isOffline = () => typeof navigator !== 'undefined' && navigator.onLine === false;
  function waitOnline(signal) {
    if (!isOffline()) return Promise.resolve();
    return new Promise((res, rej) => {
      const done = () => { if (!isOffline()) { window.removeEventListener('online', done); clearInterval(t); if (signal) signal.removeEventListener('abort', ab); res(); } };
      const ab = () => { window.removeEventListener('online', done); clearInterval(t); rej(abortErr()); };
      const t = setInterval(done, 5000);
      window.addEventListener('online', done);
      if (signal) signal.addEventListener('abort', ab, { once: true });
    });
  }
  const pageVisible = () => typeof document === 'undefined' || document.visibilityState !== 'hidden';
  /** počká, až bude aplikace znovu na obrazovce (na pozadí iPhone síť přeruší) */
  function waitVisible(signal) {
    if (pageVisible()) return Promise.resolve();
    return new Promise((res, rej) => {
      const done = () => { if (pageVisible()) { document.removeEventListener('visibilitychange', done); if (signal) signal.removeEventListener('abort', ab); res(); } };
      const ab = () => { document.removeEventListener('visibilitychange', done); rej(abortErr()); };
      document.addEventListener('visibilitychange', done);
      if (signal) signal.addEventListener('abort', ab, { once: true });
    });
  }

  /** klíč části čtení (stejný pro stejný plán) a podpis plánu (když se liší, uložené části nejde použít) */
  const jobKey = (j) => `${j.pass}:${j.ti}`;
  function planSig(sheet, cfg) {
    return [Math.round(sheet.w), Math.round(sheet.h), Math.round(sheet.dpi || 300), cfg.tiles || 'auto', cfg.depth || 'max', cfg.maxImage || 2400]
      .concat(cfg.skip && cfg.skip.length ? ['s' + cfg.skip.join('.')] : []).concat(cfg.overview === false ? ['bez-prehledu'] : []).join('|');
  }

  /**
   * Přečte celý list. sheet = {w, h, dpi}. Obrázky výřezů dodá Python (api.tile_jpeg).
   * hooks:
   *   call(job, imageInfo, userText) → {data|text, usage, model}   (testy: místo Claude)
   *   tileImage(tile, maxSide) → {b64, x, y, scale, out_w, out_h}  (testy: místo Pythonu)
   *   saved: {klíč: {data, usage, model}} – už přečtené části (navázání po pádu); znovu se neposílají
   *   onPart(klíč, {data, usage, model}) – po každé úspěšné části (aplikace ji hned uloží)
   *   onFail(klíč, chyba, info) / onEvent(typ, info) – chyby a události (čekání na limit, snížení souběhu)
   *   concurrency (výchozí 3), maxAttempts (výchozí 6), sleep(ms, signal) (testy: bez čekání),
   *   ignoreVisibility (testy: nečekat na návrat appky na obrazovku)
   *   [úspora] batch: {phase: {id, keys}} – rozpracované dávky (cfg.batch); onBatch(phase, info|null) – uložit / smazat;
   *   batchClient (testy: místo client.messages.batches), pollMs (výchozí 30 s)
   */
  async function analyze(sheet, cfg, onProgress, signal, hooks = {}) {
    const W = sheet.w, H = sheet.h;
    const { jobs, tiles } = plan(sheet, cfg);
    const est = estimate(sheet, cfg);
    const t0 = Date.now();
    const zz = hooks.sleep || sleep;
    const ev = (type, info) => { try { if (hooks.onEvent) hooks.onEvent(type, info); } catch (x) { /* nic */ } };
    let A = hooks.A || null, client = hooks.client || null;
    if (!hooks.call && !hooks.batchClient && !client) {
      A = await loadSdk();
      // opakování řídí analyze (čekání podle retry-after, snížení souběhu, čekání na návrat appky na obrazovku)
      client = new A({ apiKey: cfg.apiKey, dangerouslyAllowBrowser: true, maxRetries: 0, timeout: 15 * 60 * 1000 });
    }
    const maxSide = cfg.maxImage || 2400;
    const imgCache = new Map();
    const tileImage = async (tile) => {
      const key = `${Math.round(tile.x)},${Math.round(tile.y)},${Math.round(tile.w)},${Math.round(tile.h)}`;
      if (!imgCache.has(key)) {
        const p = (async () => {
          const side = fitSide(tile.w, tile.h, maxSide);         // v limitech API → Claude obrázek nezmenšuje, souřadnice sedí
          if (hooks.tileImage) return hooks.tileImage(tile, side);
          const r = await PY.call('tile_jpeg', { x: tile.x, y: tile.y, w: tile.w, h: tile.h, max_side: side, quality: 88 });
          const b64 = await Img.blobToBase64(new Blob([r._bin], { type: 'image/jpeg' }));
          return { b64, x: r.x, y: r.y, w: r.w, h: r.h, scale: r.scale, out_w: r.out_w, out_h: r.out_h };
        })();
        imgCache.set(key, p);
        p.catch(() => imgCache.delete(key));                // chyba (např. restart jádra) → příště znovu
      }
      return imgCache.get(key);
    };

    const usage = { input: 0, output: 0, cache_read: 0, cache_write: 0, usd: 0 };
    const pr = PRICES[cfg.model] || PRICES['claude-opus-5-5'];
    const addUsage = (u) => {
      if (!u) return;
      usage.input += u.input_tokens || 0; usage.output += u.output_tokens || 0;
      usage.cache_read += u.cache_read || 0; usage.cache_write += u.cache_write || 0;
      usage.usd += ((u.input_tokens || 0) * pr[0] + (u.cache_write || 0) * pr[0] * 1.25 + (u.output_tokens || 0) * pr[1] + (u.cache_read || 0) * pr[2]) / 1e6 * (u.batch ? 0.5 : 1);
    };
    let done = 0, doneNew = 0, modelUsed = cfg.model, fatal = null, calls = 0;
    let limit = Math.max(1, hooks.concurrency || cfg.concurrency || 3);
    let pauseUntil = 0, waitNote = '';
    const maxAttempts = hooks.maxAttempts || 6;
    const results = new Array(jobs.length);
    const saved = hooks.saved || {};
    const savedRaw = hooks.savedRaw || {};
    let resumed = 0, salvaged = 0;
    /* [spolehlivost] uložení selhalo (plné úložiště…) → žádná další placená část; doběhlé zůstanou v paměti a vyhodí se stopErr */
    let stopErr = null;
    const storageStop = (x, key) => {
      if (!stopErr) {
        stopErr = Object.assign(new Error('Přečtenou část se nepodařilo uložit do telefonu (' + ((x && x.message) || x) + '). Čtení je zastavené, aby se neplatilo za části, které nejde uložit.'),
          { storage: true, partial: true, cause: x });
        fatal = stopErr.message;
      }
      ev('save_failed', { key, message: (x && x.message) || String(x) });
    };
    const truncatedKeys = [];
    /** zaplacená odpověď → uložit dřív, než se zpracuje */
    const saveRaw = async (key, rec, t) => {
      if (!hooks.onRaw) return;
      try { await hooks.onRaw(key, { ...rec, tile: t ? { x: t.x, y: t.y, scale: t.scale } : null, t: Date.now() }); }
      catch (x) { storageStop(x, key); }
    };
    jobs.forEach((j, i) => {
      const k = jobKey(j), s = saved[k];
      if (s && s.data) { results[i] = { ok: true, job: j, data: s.data, saved: true }; addUsage(s.usage); if (s.model) modelUsed = s.model; if (s.truncated) truncatedKeys.push(k); done++; resumed++; }
    });
    // uložená surová odpověď bez zpracovaných dat (pád mezi uložením a zpracováním, starší verze bez záchrany) → zpracovat zdarma
    for (let i = 0; i < jobs.length; i++) {
      const j = jobs[i], k = jobKey(j), raw = savedRaw[k];
      // přerušený proud (raw.partial) se čte znovu celý; rozepsaný text slouží jen jako záloha, když část nakonec selže
      if (results[i] || !raw || !raw.text || !raw.tile || raw.partial) continue;
      try {
        const r = textToData(raw.text, raw.stop === 'max_tokens' ? 'max_tokens' : '');
        const data = transform(r.data, 1 / raw.tile.scale, raw.tile.x, raw.tile.y);
        results[i] = { ok: true, job: j, data, saved: true };
        const rec = { data, usage: raw.usage || null, model: raw.model || null, truncated: r.truncated || null, fromRaw: true };
        if (r.truncated) truncatedKeys.push(k);
        addUsage(raw.usage); done++; resumed++; salvaged++;
        try { if (hooks.onPart) await hooks.onPart(k, rec); } catch (x) { storageStop(x, k); }
      } catch (e) { /* nejde použít → část se přečte znovu */ }
    }
    if (stopErr) throw stopErr;
    const tNew = Date.now();
    const report = (label) => {
      if (!onProgress) return;
      const left = jobs.length - done;
      const perJob = doneNew >= 2 ? (Date.now() - tNew) / 60000 / doneNew : est.minutes / Math.max(1, jobs.length);
      const min = left ? perJob * left : 0;
      const tok = Math.round((usage.input + usage.output + usage.cache_read) / 1000);
      const eta = !left ? '' : ` · zbývá asi ${min < 1 ? 'méně než minuta' : Math.round(min) + ' min'}`;
      onProgress(done, jobs.length, `${label}\nHotovo ${done} z ${jobs.length} částí${resumed ? ` (${resumed} z dřívějška)` : ''} · ${tok} tis. tokenů${eta}${waitNote ? '\n' + waitNote : ''}`);
    };
    report(resumed ? `Navazuji na rozpracované čtení – zbývá ${jobs.length - resumed} z ${jobs.length} částí…` : `Posílám výkres Claudovi – ${jobs.length} částí…`);

    /* [úspora] první požadavek čtení jde sám: ostatní čekají, až začne odpovídat (system prompt je pak v cache)
       – jinak by 3 souběžné požadavky zapsaly ~5,5 tis. tokenů do cache třikrát (zápis 1,25×, čtení 0,05×). */
    let warm = null;
    const warmGate = async () => {
      if (!warm) {
        let res; const p = new Promise(r => { res = r; });
        const t = setTimeout(() => res(), hooks.warmMs ?? 45000);   // pojistka: nečekat déle než 45 s
        warm = p;
        return () => { clearTimeout(t); res(); };
      }
      await warm;
      return null;
    };
    const partials = {};            // rozepsané odpovědi přerušených pokusů (záloha, když část nakonec selže)
    for (const [k, raw] of Object.entries(savedRaw)) if (raw && raw.partial && raw.text && raw.tile) partials[k] = raw;
    /** výsledek části → uložit (onPart) */
    const accept = async (i, data, r, extra = {}) => {
      const j = jobs[i], key = jobKey(j);
      results[i] = { ok: true, job: j, data };
      if (r.model) modelUsed = r.model;
      if (extra.truncated) truncatedKeys.push(key);
      try { if (hooks.onPart) await hooks.onPart(key, { data, usage: r.usage || null, model: r.model || null, ...(extra.truncated ? { truncated: extra.truncated, items: extra.items } : {}) }); }
      catch (x) { storageStop(x, key); }
    };
    const runJob = async (i) => {
      const j = jobs[i], key = jobKey(j);
      if (fatal) { results[i] = { ok: false, job: j, error: fatal, notSent: true }; return; }
      for (let attempt = 0; ; attempt++) {
        if (signal && signal.aborted) throw abortErr();
        for (let g = 0; Date.now() < pauseUntil && g < 400; g++) await zz(Math.min(1000, pauseUntil - Date.now()), signal);   // společná pauza po 429
        if (!hooks.ignoreVisibility) await waitVisible(signal);
        if (isOffline()) { waitNote = '📵 Bez internetu – čekám na připojení (nic se neplatí)'; report(`${PASSES[j.pass].label} – ${j.tile.label}`); ev('offline', { key }); await waitOnline(signal); waitNote = ''; }
        if (fatal) { results[i] = { ok: false, job: j, error: fatal, notSent: true }; return; }
        let t = null;
        try {
          t = await tileImage(j.tile);
          const text = jobText(j, t);
          calls++;
          const open = await warmGate();
          const onRaw = (rec) => { if (rec.partial) partials[key] = { ...rec, tile: { x: t.x, y: t.y, scale: t.scale } }; return saveRaw(key, rec, t); };
          let r;
          try {
            if (hooks.call) {
              try { r = await hooks.call(j, t, text, signal, { cacheImage: !!j.cacheImage, pass: j.pass }); }
              catch (e) { if (e && e.partialText) await onRaw({ text: e.partialText, stop: 'interrupted', partial: true, usage: e.usage || null }); throw e; }
              await saveRaw(key, { text: r.text != null ? r.text : JSON.stringify(r.data), stop: r.stop || 'end_turn', usage: r.usage || null, model: r.model || null }, t);
              if (r.stop === 'refusal') throw Object.assign(new Error('Model požadavek odmítl'), { refusal: true, usage: r.usage });
              if (!r.data) { const d = textToData(r.text, r.stop === 'max_tokens' ? 'max_tokens' : ''); r = { ...r, data: d.data, truncated: d.truncated, items: d.items }; }
            } else {
              r = await callClaude(client, A, cfg, t.b64, text, signal, { cacheImage: !!j.cacheImage, pass: j.pass, onStart: open || undefined, onRaw, idleMs: hooks.idleMs });
            }
          } finally { if (open) open(); }
          const data = transform(toResult(r.data), 1 / t.scale, t.x, t.y);
          addUsage(r.usage);
          waitNote = '';
          await accept(i, data, r, { truncated: r.truncated, items: r.items });
          break;
        } catch (e) {
          if (signal && signal.aborted) throw e.name === 'AbortError' ? e : abortErr();
          if (e && e.usage) addUsage(e.usage);
          const kind = fatal ? null : transientKind(e);
          if (kind && attempt + 1 < maxAttempts) {
            const wait = retryDelay(e, attempt, kind);
            if (kind === 'rate') {
              const was = limit;
              limit = Math.max(1, limit - 1);
              pauseUntil = Math.max(pauseUntil, Date.now() + wait);
              waitNote = `⏳ Limit API (${e.status || 'přetížení'}) – čekám ${Math.round(wait / 1000)} s, souběh ${limit}`;
              ev('rate_limit', { key, status: e.status, wait_s: Math.round(wait / 1000), limit, was, attempt: attempt + 1, error: e });
            } else {
              waitNote = `⏳ ${e && e.stalled ? 'Spojení se zaseklo' : 'Výpadek spojení'} – zkouším znovu za ${Math.round(wait / 1000)} s`;
              ev('retry', { key, status: e.status, wait_s: Math.round(wait / 1000), attempt: attempt + 1, error: e });
            }
            report(`${PASSES[j.pass].label} – ${j.tile.label}: opakuji (${attempt + 1}/${maxAttempts - 1})`);
            if (kind !== 'rate') await zz(wait, signal);
            continue;
          }
          // část nakonec selhala: zachránit aspoň rozepsanou odpověď z přerušeného pokusu (je zaplacená)
          const pa = partials[key];
          if (pa && !fatal) {
            try {
              const d = textToData(pa.text, 'max_tokens');
              if (countItems(d.data) > 0) {
                const data = transform(d.data, 1 / pa.tile.scale, pa.tile.x, pa.tile.y);
                await accept(i, data, { usage: null, model: pa.model }, { truncated: 'interrupted', items: d.items });
                ev('salvaged', { key, items: d.items });
                break;
              }
            } catch (x) { /* nic k záchraně */ }
          }
          const msg = friendlyError(A, e);
          if (isFatal(A, e)) fatal = msg;
          results[i] = { ok: false, job: j, error: msg };
          try { if (hooks.onFail) hooks.onFail(key, e, { message: msg, attempts: attempt + 1 }); } catch (x) { /* nic */ }
          break;
        }
      }
      done++; doneNew++;
      report(`${PASSES[j.pass].label[0].toUpperCase() + PASSES[j.pass].label.slice(1)} – ${j.tile.label}`);
    };
    /** fronta s proměnným souběhem: pracovník s pořadím ≥ limit skončí (souběh se po 429 snižuje až na 1) */
    const pool = async (idx) => {
      const todo = idx.filter(i => !results[i]);
      let next = 0;
      await Promise.all(Array.from({ length: Math.min(limit, todo.length) }, async (_, w) => {
        while (next < todo.length && w < limit) {
          if (signal && signal.aborted) throw abortErr();
          await runJob(todo[next++]);
        }
      }));
      // pracovníci, kteří skončili kvůli snížení souběhu, nechali frontu ostatním – dokončit zbytek
      while (next < todo.length) { if (signal && signal.aborted) throw abortErr(); await runJob(todo[next++]); }
    };
    const srcOf = (r) => ({ kind: r.job.pass === 'overview' ? 'overview' : r.job.pass === 'check' ? 'check' : 'tile', pass: r.job.pass, tile: r.job.tile, data: r.data });

    const run = (idx) => (cfg.batch ? runBatch(idx) : pool(idx));

    /* [úspora, volitelné] Message Batches API: všechny části fáze jedním požadavkem za poloviční cenu.
       Výsledek obvykle do hodiny (nejvýš 24 h). Číslo dávky se hned uloží (hooks.onBatch) – appku jde zavřít
       a po „Dokončit čtení“ se jen vyzvednou výsledky (nic se neplatí znovu). */
    const runBatch = async (idx) => {
      const todo = idx.filter(i => !results[i]);
      if (!todo.length) return;
      const phase = jobs[todo[0]].phase;
      const bc = hooks.batchClient || client.messages.batches;
      const cid = (j) => jobKey(j).replace(/[^a-zA-Z0-9_-]/g, '_');
      const byCid = new Map(todo.map(i => [cid(jobs[i]), i]));
      const imgs = new Map();
      for (const i of todo) imgs.set(i, await tileImage(jobs[i].tile));
      const savedB = (hooks.batch || {})[phase];
      let id = savedB && savedB.id && todo.every(i => (savedB.keys || []).includes(cid(jobs[i]))) ? savedB.id : null;
      const netRetry = async (fn, what) => {
        for (let a = 0; ; a++) {
          if (signal && signal.aborted) throw abortErr();
          if (!hooks.ignoreVisibility) await waitVisible(signal);
          try { return await fn(); } catch (e) {
            if (signal && signal.aborted) throw abortErr();
            const kind = transientKind(e);
            if (!kind || a + 1 >= maxAttempts) throw e;
            const wait = retryDelay(e, a, kind);
            waitNote = `⏳ ${what}: ${kind === 'rate' ? 'limit API' : 'výpadek spojení'} – zkouším znovu za ${Math.round(wait / 1000)} s`;
            report('Dávkové čtení'); ev('retry', { key: 'dávka', status: e.status, wait_s: Math.round(wait / 1000), attempt: a + 1, error: e });
            await zz(wait, signal);
          }
        }
      };
      if (id) {
        try { await netRetry(() => bc.retrieve(id), 'kontrola dávky'); } catch (e) {
          if (e && (e.status === 404 || (A && e instanceof A.NotFoundError))) id = null; else throw e;
        }
      }
      if (!id) {
        const requests = todo.map(i => {
          const j = jobs[i], t = imgs.get(i);
          return { custom_id: cid(j), params: buildParams(cfg, t.b64, jobText(j, t), { cacheImage: !!j.cacheImage, pass: j.pass }) };
        });
        report(`Odesílám dávku – ${requests.length} částí…`);
        if (fatal) throw stopErr || new Error(fatal);
        calls += requests.length;
        /* [spolehlivost] spojení spadlo po odeslání → dávka mohla na serveru vzniknout: než se pošle znovu (zaplatila by se
           dvakrát), hledá se mezi posledními dávkami ta, která vznikla po odeslání a má stejný počet částí */
        const sentAt = Date.now();
        let triedOnce = false;
        const b = await netRetry(async () => {
          if (triedOnce && bc.list) {
            try {
              const page = await bc.list({ limit: 20 });
              const arr = (page && (page.data || page)) || [];
              const hit = (Array.isArray(arr) ? arr : []).find(x => {
                const rc = x.request_counts || {}, n = (rc.processing || 0) + (rc.succeeded || 0) + (rc.errored || 0) + (rc.canceled || 0) + (rc.expired || 0);
                return Date.parse(x.created_at) >= sentAt - 120000 && n === requests.length && x.processing_status !== 'canceling';
              });
              if (hit) { ev('batch_adopted', { id: hit.id, phase }); return hit; }
            } catch (x) { if (transientKind(x)) throw x; /* seznam nepodporovaný → odeslat */ }
          }
          triedOnce = true;
          return bc.create({ requests });
        }, 'odeslání dávky');
        id = b.id;
        try { if (hooks.onBatch) await hooks.onBatch(phase, { id, keys: requests.map(r => r.custom_id), created: Date.now() }); }
        catch (x) { ev('save_failed', { key: 'dávka', message: x.message }); }   // dávka už běží (zaplaceno) → čekat dál; aplikace má zálohu čísla dávky
        ev('batch_created', { id, phase, n: requests.length });
      }
      // čekání na dokončení (appka může být zavřená – po návratu se pokračuje touto smyčkou)
      for (;;) {
        const b = await netRetry(() => bc.retrieve(id), 'kontrola dávky');
        const rc = b.request_counts || {};
        const fin = (rc.succeeded || 0) + (rc.errored || 0) + (rc.canceled || 0) + (rc.expired || 0);
        waitNote = `Dávka ${phase === 2 ? '(kontrola úplnosti) ' : ''}u Anthropicu: hotovo ${fin} z ${todo.length} · obvykle do 1 h, nejvýš 24 h.\nAppku můžete zavřít – po návratu dejte „Dokončit čtení“ (nic se neplatí znovu).`;
        report('Dávkové čtení – čekám na výsledky');
        if (b.processing_status === 'ended') break;
        await zz(hooks.pollMs ?? 30000, signal);
      }
      waitNote = '';
      const seen = new Set();
      const iter = await netRetry(() => bc.results(id), 'stažení výsledků');
      for await (const r of iter) {
        const i = byCid.get(r.custom_id);
        if (i == null || results[i]) continue;
        seen.add(i);
        const j = jobs[i], key = jobKey(j), t = imgs.get(i);
        const res = r.result || {};
        if (res.type === 'succeeded') {
          const msg = res.message, u = msg.usage || {};
          const us = { input_tokens: u.input_tokens || 0, output_tokens: u.output_tokens || 0, cache_read: u.cache_read_input_tokens || 0, cache_write: u.cache_creation_input_tokens || 0, batch: true };
          addUsage(us);
          await saveRaw(key, { text: msgText(msg), stop: msg.stop_reason || '', usage: us, model: msg.model || null, batch: id }, t);   // zaplaceno → uložit hned
          try {
            const rm = readMessage(msg);
            const data = transform(rm.data, 1 / t.scale, t.x, t.y);
            await accept(i, data, { usage: us, model: msg.model || null }, { truncated: rm.truncated, items: rm.items });
          } catch (e) {
            const m = friendlyError(A, e);
            results[i] = { ok: false, job: j, error: m };
            try { if (hooks.onFail) hooks.onFail(key, e, { message: m, attempts: 1 }); } catch (x) { /* nic */ }
          }
        } else {
          const er = res.error && (res.error.error || res.error);
          const m = res.type === 'expired' ? 'dávka vypršela (24 h) – dočtěte znovu' : res.type === 'canceled' ? 'dávka zrušena' : `chyba v dávce: ${(er && (er.message || er.type)) || res.type}`;
          results[i] = { ok: false, job: j, error: m };
          try { if (hooks.onFail) hooks.onFail(key, new Error(m), { message: m, attempts: 1 }); } catch (x) { /* nic */ }
        }
        done++; doneNew++;
        report(`Dávka – ${PASSES[j.pass].label} – ${j.tile.label}`);
      }
      for (const i of todo) if (!results[i]) { results[i] = { ok: false, job: jobs[i], error: 'výsledek chybí v dávce' }; done++; }
      if (stopErr) throw stopErr;           // něco se neuložilo → číslo dávky nechat, výsledky jde vyzvednout znovu (zdarma)
      try { if (hooks.onBatch) await hooks.onBatch(phase, null); } catch (x) { /* nic */ }
    };

    /* [spolehlivost] předběžná příprava: obrázky všech výřezů vzniknou PŘED prvním placeným požadavkem
       (pád jádra / nedostatek paměti se tak projeví dřív, než se cokoli zaplatí, a uprostřed čtení už jádro není potřeba) */
    if (hooks.prerender !== false) {
      const need = [...new Set(jobs.filter((j, i) => !results[i]).map(j => j.tile))];
      try { for (let n = 0; n < need.length; n++) { if (signal && signal.aborted) throw abortErr(); if (onProgress) onProgress(0, jobs.length, `Připravuji obrázky výřezů (${n + 1}/${need.length}) – zatím se nic neplatí…`); await tileImage(need[n]); } }
      catch (e) { if (e && e.name === 'AbortError') throw e; throw Object.assign(new Error('Obrázky výřezů se nepodařilo připravit (' + (e.message || e) + '). Nic se nezaplatilo.'), { preflight: true, cause: e, crashed: !!e.crashed, memory: !!e.memory }); }
    }

    // 1. přehled + zaměřené průchody
    const idx1 = jobs.map((j, i) => j.phase === 1 ? i : -1).filter(i => i >= 0);
    await run(idx1);
    if (stopErr) throw stopErr;
    const ok1 = idx1.map(i => results[i]).filter(r => r && r.ok);
    if (!ok1.length) {
      const e = new Error(idx1.map(i => results[i] && results[i].error).find(Boolean) || 'Čtení selhalo.');
      e.partial = true;
      throw e;
    }
    let merged = merge(ok1.map(srcOf), W, H);

    // 2. kontrola úplnosti (každý výřez se seznamem nalezeného)
    const idx2 = jobs.map((j, i) => j.phase === 2 ? i : -1).filter(i => i >= 0);
    if (idx2.length) {
      for (const i of idx2) {
        if (results[i]) continue;
        const t = await tileImage(jobs[i].tile);
        jobs[i].found = foundList(merged, { ...t, x: t.x, y: t.y, w: t.w || jobs[i].tile.w, h: t.h || jobs[i].tile.h });
      }
      await run(idx2);
      if (stopErr) throw stopErr;
      const okAll = results.filter(r => r && r.ok);
      merged = merge(okAll.map(srcOf), W, H);
    }
    imgCache.clear();

    // chybějící části → upozornění a nečitelná místa
    const failed = results.filter(r => r && !r.ok);
    if (failed.length) {
      const names = failed.map(r => `${PASSES[r.job.pass].label} (${r.job.tile.label})`);
      merged.warnings.unshift(`${failed.length} z ${jobs.length} částí čtení se nepodařilo: ${names.slice(0, 6).join('; ')}${names.length > 6 ? ' …' : ''}. Chyba: ${failed[0].error}. Chybějící části jde dočíst tlačítkem „Dočíst“ (zaplatí se jen ony).`);
      for (const r of failed) {
        if (r.job.pass === 'overview') continue;
        const c = r.job.tile.core;
        merged.unreadable.push({ x0: c.x0, y0: c.y0, x1: c.x1, y1: c.y1, what: `nepřečteno: ${PASSES[r.job.pass].label}`,
          note: `část čtení selhala (${r.error}) – zkontrolujte tuto oblast nebo ji dočtěte` });
      }
    }
    // zachráněné (useknuté) části → upozornění; data z nich se použila, nic se nezahodilo
    if (truncatedKeys.length) {
      const names = truncatedKeys.map(k => { const j = jobs.find(x => jobKey(x) === k); return j ? `${PASSES[j.pass].label} (${j.tile.label})` : k; });
      merged.warnings.unshift(`${truncatedKeys.length} ${truncatedKeys.length === 1 ? 'část byla useknutá' : 'části byly useknuté'} (dlouhá odpověď nebo přerušené spojení): ${names.slice(0, 6).join('; ')}${names.length > 6 ? ' …' : ''}. ` +
        'Použily se všechny hotové prvky, zbytek té oblasti mohl chybět – zkontrolujte ji' + (DEPTHS[cfg.depth] && DEPTHS[cfg.depth].check ? ' (kontrola úplnosti ji prošla znovu).' : '.'));
    }
    const usd = usage.usd;
    return {
      result: merged,
      failedKeys: failed.map(r => jobKey(r.job)),
      truncatedKeys, salvaged,
      calls, resumed,
      usage: { input: usage.input + usage.cache_read + usage.cache_write, output: usage.output, cache_read: usage.cache_read, model: modelUsed,
        requests: jobs.length, failed: failed.length, tiles: tiles.length, skipped: (cfg.skip || []).length, batch: !!cfg.batch, depth: cfg.depth || 'max', seconds: Math.round((Date.now() - t0) / 1000), usd },
    };
  }

  /* ---------- [zápis 42] čtení ve vlastním Claude Code na PC ----------
     Balík nese PŘESNĚ to, co by dostalo API: SYSTEM (s šablonou), SCHEMA, výřezy z planTiles + fitSide a text každé úlohy
     z jobText. Zadání má tak jediný zdroj (tento soubor). Výsledky úloh v px obrázku úlohy slučuje py/vykresy/cteni.py
     (port normalize / transform / merge) → cteni.json, který appka přijme přes fromCteni. */
  const CC_FILE = (j) => j.pass === 'overview' ? 'prehled.json' : `v${String(j.ti + 1).padStart(2, '0')}_${j.pass}.json`;
  function ccSpec(sheet, cfg, skip = []) {
    const W = sheet.w, H = sheet.h, maxSide = cfg.maxImage || 2400;
    const c = { ...cfg, skip, output: 'full', batch: false, overview: true, focus: null };
    const { tiles, jobs, depth } = plan(sheet, c);
    const sk = new Set(tiles.length > 1 ? skip : []);
    const ulohy = jobs.map((j, i) => {
      let txt = jobText(j.pass === 'check' ? { ...j, found: '__NALEZENO__' } : j, { out_w: '{OUT_W}', out_h: '{OUT_H}', scale: 1 });
      if (j.pass === 'check') {
        const own = depth.passes.map(p => '`cteni/' + CC_FILE({ ...j, pass: p }) + '`').join(', ');
        txt = txt.replace('"__NALEZENO__"', `(seznam = obsah tvých souborů ${own} pro tento výřez – souřadnice jsou v px téhož obrázku; přečti je)`);
      }
      return { poradi: i, faze: j.phase, pruchod: j.pass, vyrez: j.ti, soubor: CC_FILE(j), popis: `${PASSES[j.pass].label} – ${j.tile.label}`, zadani: txt };
    });
    const ov = jobs.find(j => j.pass === 'overview');
    const passes = {};
    for (const [k, p] of Object.entries(PASSES)) passes[k] = { label: p.label, keys: p.keys };
    return {
      system: SYSTEM, schema: SCHEMA, rezim: cfg.depth || 'max', rezim_popis: depth.label, pruchody: passes,
      prehled: ov ? { tile: ov.tile, side: fitSide(W, H, maxSide) } : null,
      vyrezy: tiles.map((t, ti) => ({ index: ti, tile: t, side: fitSide(t.w, t.h, maxSide), prazdny: sk.has(ti) })),
      ulohy,
    };
  }
  /** cteni.json z Claude Code (obálka „vykresy-cteni“ nebo holý objekt project.ai) → kontrola stejná jako u odpovědi API.
   *  sheet {w,h}: souřadnice musí ležet na listu. Chyba = Error s českou zprávou. */
  function fromCteni(d, sheet) {
    if (!d || typeof d !== 'object' || Array.isArray(d)) throw new Error('soubor není objekt JSON');
    let ai = d, env = null;
    if (d.format === 'vykresy-cteni') {
      env = d; ai = d.ai;
      if (!ai || typeof ai !== 'object' || Array.isArray(ai)) throw new Error('v souboru chybí přečtený výkres (část „ai“)');
    } else if (d.format === 'vykresy-balik-cc') throw new Error('to je sken_info.json z balíku, ne výsledek čtení – vyberte cteni.json');
    else if (d.casti && !d.ai) throw new Error('soubor obsahuje jen části čtení – nejdřív v balíku spusťte „python sloucit.py“');
    else if (d.format) throw new Error(`neznámý formát souboru „${d.format}“ – čeká se cteni.json z balíku pro Claude Code`);
    else if (!['walls', 'dimensions', 'texts', 'drawing'].some(k => k in d)) throw new Error('soubor není čtení výkresu (chybí „format: vykresy-cteni“ i klíče walls / dimensions / texts)');
    const src = { ...ai, lines: (Array.isArray(ai.lines) ? ai.lines : []).filter(l => !(l && l._from_axes)) };
    const r = toResult(src);
    // osy i jako čáry kind 'axis' (jako merge); klíč _from_axes kontrola šablony zahodí
    r.lines = r.lines.concat(r.axes.map(a => ({ kind: 'axis', x1: a.x1, y1: a.y1, x2: a.x2, y2: a.y2, _from_axes: true })));
    if (Array.isArray(ai.confirmed)) r.confirmed = ai.confirmed;
    const counts = {};
    for (const [k, v] of Object.entries(r)) if (Array.isArray(v) && k !== 'confirmed') counts[k] = v.length;
    const main = ['walls', 'dimensions', 'texts', 'openings', 'lines', 'notes'].reduce((n, k) => n + (k === 'lines' ? counts.lines - r.axes.length : counts[k] || 0), 0);
    if (!main) throw new Error('čtení neobsahuje žádné zdi, kóty, texty ani čáry');
    const warns = [];
    if (sheet && sheet.w && sheet.h) {
      const W = sheet.w, H = sheet.h, pts = [];
      for (const k of ['walls', 'dimensions', 'openings', 'lines', 'axes']) for (const o of r[k]) pts.push([o.x1, o.y1], [o.x2, o.y2]);
      for (const o of r.texts) pts.push([o.x, o.y]);
      const out = pts.filter(([x, y]) => x < -0.05 * W || y < -0.05 * H || x > 1.05 * W || y > 1.05 * H).length;
      if (pts.length && out > 0.1 * pts.length) throw new Error(`${out} z ${pts.length} bodů leží mimo list ${W}×${H} px – souřadnice nejsou v px tohoto skenu (soubor je z jiného skenu, nebo části nesloučil sloucit.py)`);
      if (pts.length > 20) {
        const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
        if (Math.max(...xs) - Math.min(...xs) < 0.2 * W && Math.max(...ys) - Math.min(...ys) < 0.2 * H) warns.push('všechny prvky leží v malé části listu – nejsou souřadnice v px výřezu místo px skenu?');
      }
    }
    if (!r.drawing.scale_denominator) warns.push('v čtení chybí měřítko – appka ho odhadne z kót');
    return { ai: r, env, skenId: (env && env.sken_id) || null, listPx: (env && Array.isArray(env.list_px)) ? env.list_px : null, counts, warnings: warns };
  }

  /** testovací režim: uložený výstup tests/fake_ai.py (při 300 DPI) přepočtený na DPI skenu */
  async function fake(sheet) {
    const r = await fetch('nastroje/test_ai_300dpi.json', { cache: 'no-store' });
    if (!r.ok) throw new Error('Testovací data nenalezena (nastroje/test_ai_300dpi.json).');
    const d = await r.json();
    const s = sheet.dpi / (d._test ? d._test.dpi : 300);
    delete d._test;
    return { result: transform(toResult(d), s), usage: { input: 0, output: 0, model: 'test (bez Claude)', requests: 0 } };
  }

  /**
   * [spolehlivost] předběžná kontrola klíče ZDARMA (seznam modelů se neúčtuje): neplatný klíč, model bez oprávnění
   * nebo výpadek spojení se zjistí dřív, než se zaplatí první požadavek. → {ok, kind: 'key'|'net'|'other', text}
   */
  async function preflightKey(cfg, hooks = {}) {
    if (!cfg.apiKey || !/^sk-ant-[\w-]{10,}$/.test(String(cfg.apiKey).trim())) return { ok: false, kind: 'key', text: 'API klíč chybí nebo nemá správný tvar (začíná „sk-ant-“). Zkontrolujte ho v Nastavení.' };
    if (isOffline()) return { ok: false, kind: 'net', text: 'Telefon je bez internetu. Čtení potřebuje připojení – zkuste to po připojení.' };
    let A = hooks.A || null;
    try {
      const client = hooks.client || new (A = await loadSdk())({ apiKey: cfg.apiKey, dangerouslyAllowBrowser: true, maxRetries: 1, timeout: 30000 });
      await client.models.retrieve(cfg.model);
      return { ok: true };
    } catch (e) {
      const st = e && e.status;
      if (st === 401 || st === 403 || st === 404 || isFatal(A, e)) return { ok: false, kind: 'key', text: friendlyError(A, e), error: e };
      if (transientKind(e) === 'rate') return { ok: true, warn: friendlyError(A, e) };     // limit / přetížení: čtení si počká samo
      if (transientKind(e) === 'net' || /import|module|fetch/i.test(String(e && e.message))) return { ok: false, kind: 'net', text: 'Server Anthropic teď není dostupný (' + ((e && e.message) || e) + '). Zkontrolujte internet a zkuste to znovu – nic se nezaplatilo.', error: e };
      return { ok: false, kind: 'other', text: friendlyError(A, e), error: e };
    }
  }

  async function testKey(cfg) {
    // tvar klíče a připojení se ověří bez dotazu na server
    if (!cfg.apiKey || !/^sk-ant-[\w-]{10,}$/.test(String(cfg.apiKey).trim())) return { ok: false, text: 'Klíč chybí nebo nemá správný tvar – začíná „sk-ant-“. Zkopírujte ho celý z console.anthropic.com.' };
    if (isOffline()) return { ok: false, text: 'Telefon je bez internetu – klíč ověříte po připojení.' };
    const A = await loadSdk();
    const client = new A({ apiKey: cfg.apiKey, dangerouslyAllowBrowser: true });
    try {
      const m = await client.models.retrieve(cfg.model);
      return { ok: true, text: 'Klíč funguje – model ' + (m.display_name || m.id) + ' je dostupný.' };
    } catch (e) { return { ok: false, text: friendlyError(A, e) }; }
  }

  return {
    analyze, fake, testKey, setFewshot, fewshotTurns, preflightKey, estimate, salvageJson, textToData, readMessage, callClaude, describeEstimate, plan, emptyTiles, fitSide, imgTokens, recordUsage, repairJson, buildParams, planTiles, planSig, jobKey, transientKind, retryDelay, transform, merge, foundList,
    SCHEMA, TEMPLATE, SYSTEM, PASSES, DEPTHS, normalize, parseJson, toResult, jobText, ccSpec, fromCteni,
    _geo: { clipPoly, clipSeg, clipPolyline, mergeDims, mergeSegs, mergeWalls },
  };
})();
