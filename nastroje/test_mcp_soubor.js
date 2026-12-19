/* Test stažení instalačního souboru MCP (zápis 45) v aplikaci – testovací cloud (?cloud=fake), bez Supabase a bez API.
   Ověřuje: obecná verze pro nepřihlášené / účet bez přístupu / offline, plná verze ze soukromého bucketu přes podepsaný
   odkaz (ma_pristup falešného backendu: F.maPristup i zaplacení přes Cloud._debug.odemknout), RLS skryje soubor bez přístupu, obsah obecné verze
   (kroky 0–9, bez stylu kanceláře) a že je obecná verze v APP_FILES service workeru (offline).
   Spuštění v aplikaci otevřené s ?cloud=fake (konzole):
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_mcp_soubor.js?' + Date.now() }))
   Výsledek: window.TEST_MCP_SOUBOR = { running, pass, rows }. */
'use strict';
(async () => {
  const rows = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const $ = (id) => document.getElementById(id);
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  window.TEST_MCP_SOUBOR = { running: true, rows };
  const origDownload = Img.download;
  let downloads = [];
  const be = () => Cloud._debug.be;
  // zkušební „plná verze“ – NE skutečný styl kanceláře (ten do repa nepatří)
  const PLNA = '# Nastavení (TEST plná verze)\n### Krok 6\n```json\n{"format":"vykresy-styl-kancelare","version":1,"hladiny":[{"name":"TEST"}]}\n```\nvykresy-autocad\n';
  async function klik() {
    downloads = [];
    $('btnMcpSoubor').click();
    for (let i = 0; i < 100 && ($('btnMcpSoubor').disabled || !downloads.length); i++) await wait(50);
    const d = downloads[0];
    return { d, text: d ? await d.f.text() : '', info: $('mcpInfo').textContent };
  }

  try {
    Img.download = (f, name) => { downloads.push({ f, name }); };
    const fake = Cloud.status().fake;
    ok('testovací cloud (?cloud=fake)', fake);
    ok('tlačítko v Nastavení', !!$('btnMcpSoubor') && /Stáhnout nastavení MCP pro Claude Code/.test($('btnMcpSoubor').textContent));
    ok('návod pod tlačítkem', /přetáhněte do okna a napište „postupuj podle tohoto souboru“/.test($('mcpCard').textContent));
    const obecna = await (await fetch('autocad/NASTAVENI_AUTOCAD_MCP_obecne.md', { cache: 'no-store' })).text();

    /* ---------- obsah obecné verze ---------- */
    ok('obecná verze: kroky 0–9', [0, 1, 2, 3, 4, 5, 6, 7, 8, 9].every(k => obecna.includes(`### Krok ${k} `)));
    ok('obecná verze: bez stylu kanceláře', !/vykresy-styl-kancelare|ISOCPEUR|velmi tlustá plná|00 kóty/.test(obecna));
    ok('obecná verze: učení a Desktop Commander', /zkusenosti\.md/.test(obecna) && /Po práci se uč/.test(obecna) && /Desktop Commander/.test(obecna));
    ok('obecná verze: bez cest k PC uživatele', !/C:\\Users\\|terezka|Sadli/i.test(obecna));

    /* ---------- service worker: offline ---------- */
    const sw = await (await fetch('sw.js', { cache: 'no-store' })).text();
    const af = (sw.match(/const APP_FILES = \[([\s\S]*?)\];/) || [])[1] || '';
    ok('sw.js APP_FILES obsahuje obecnou verzi', af.includes("'autocad/NASTAVENI_AUTOCAD_MCP_obecne.md'"));

    /* ---------- nepřihlášený → obecná ---------- */
    if (Cloud.user) await Cloud.logout();
    let r = await klik();
    ok('nepřihlášený: stáhne obecnou verzi', r.d && r.d.name === 'NASTAVENI_AUTOCAD_MCP.md' && r.text === obecna, r.d && r.d.name);
    ok('nepřihlášený: vysvětlí, že styl je pro zaplacené', /obecná verze/.test(r.info) && /zaplacené/.test(r.info), r.info);

    /* ---------- účet bez přístupu → obecná, soubor skrytý (RLS) ---------- */
    await Cloud.register('mcp' + Math.random().toString(36).slice(2, 7), 'heslo123');
    await be()._putSoukrome('NASTAVENI_AUTOCAD_MCP.md', new Blob([PLNA], { type: 'text/markdown' }));
    be().F.maPristup = undefined;
    const u0 = await Cloud.mcpSouborUrl();
    ok('bez přístupu: podepsaný odkaz se nevydá', !u0.url && u0.duvod === 'pristup', JSON.stringify(u0));
    r = await klik();
    ok('bez přístupu: stáhne obecnou verzi', r.text === obecna && /tento účet ho zatím nemá/.test(r.info), r.info);

    /* ---------- zaplaceno přes falešný backend (platbu přepne jen „server“, ne klient) → plná ---------- */
    await Cloud._debug.odemknout();
    const u1 = await Cloud.mcpSouborUrl();
    ok('zaplaceno (platby): podepsaný odkaz', !!u1.url, JSON.stringify({ ...u1, url: u1.url && u1.url.slice(0, 12) }));
    r = await klik();
    ok('zaplaceno: stáhne plnou verzi', r.text === PLNA && /plná verze se stylem kanceláře/.test(r.info), r.info);

    /* ---------- F.maPristup přebije tabulku ---------- */
    be().F.maPristup = false;
    r = await klik();
    ok('F.maPristup=false: obecná', r.text === obecna);
    be().F.maPristup = true;
    r = await klik();
    ok('F.maPristup=true: plná', r.text === PLNA);

    /* ---------- výpadek spojení → obecná s vysvětlením ---------- */
    be().F.offline = true;
    r = await klik();
    be().F.offline = false;
    ok('výpadek spojení: obecná verze', r.text === obecna && /spojení/.test(r.info), r.info);

    /* ---------- přístup bez nahraného souboru → obecná ---------- */
    const t = await be()._tables();   // jen kontrola, že testovací cloud běží
    ok('testovací tabulky dostupné', !!t);
    await Cloud.logout();
  } catch (e) {
    ok('test doběhl bez výjimky', false, e && (e.stack || e.message || e));
  } finally {
    Img.download = origDownload;
    const pass = rows.length > 0 && rows.every(x => x[1]);
    window.TEST_MCP_SOUBOR = { running: false, pass, rows };
    console.log(pass ? 'TEST MCP SOUBOR: VŠE OK' : 'TEST MCP SOUBOR: CHYBY');
  }
})();
