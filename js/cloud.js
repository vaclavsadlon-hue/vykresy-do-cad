/* cloud.js – účty a ukládání skenů a operací do cloudu (Supabase: Auth + Postgres + Storage)
 *
 * - Přihlášení e-mailem (registrace s potvrzením e-mailu) nebo jménem u starých účtů: jméno se převede na interní
 *   e-mail <jmeno>@<emailDomain>.
 * - Každý zápis jde přes trvalou frontu v IndexedDB (Store.queue) → appka funguje offline a po připojení
 *   se vše dopíše. Zápisy jsou idempotentní (upsert podle klíče z klienta), opakované pokusy nevadí.
 * - Velké soubory se nahrávají přes XHR s průběhem a opakováním (exponenciální čekání).
 * - Appka jde používat jen po přihlášení A se zaplaceným přístupem (zápis 43): registrace e-mailem a heslem
 *   (potvrzení e-mailu), pak platba (Edge Function zalozit-platbu → VS). Stav přístupu = rpc stav_pristupu();
 *   do zaplacení se kontroluje každých ~20 s a po zaplacení se appka sama odemkne. Zámek drží hlavně databáze
 *   (RLS: všechna data vyžadují ma_pristup()), klient jen zobrazuje. Staré účty se přihlašují jménem
 *   (<jmeno>@<emailDomain>) a mají trvalý přístup.
 *   Přihlášení se drží v localStorage (session Supabase) – přežije zavření appky a funguje i offline
 *   (i s prošlým přístupovým tokenem, dokud ho Supabase výslovně nezneplatní → SIGNED_OUT = „vypršelo“).
 * - ?cloud=fake → lokální falešný backend (testy bez Supabase, stejné chování RLS i Storage).
 */
'use strict';

const Cloud = (() => {
  const CFG = window.CLOUD_CONFIG || {};
  const BUCKET = 'vykresy';
  const DOMAIN = CFG.emailDomain || 'vykresy.local';
  const isFake = /[?&]cloud=fake\b/.test(location.search) || CFG.fake === true;
  let be = null;            // backend (Supabase nebo falešný)
  let user = null;          // {id, jmeno}
  const subs = new Set();
  const AUTH_KEY = 'vykresy.auth';
  let loggingOut = false;
  const st = { inited: false, expired: '', configured: false, ready: false, online: navigator.onLine, pending: 0, uploading: null, uploadsPending: 0, pendingProjects: [], lastError: '', lastSync: 0, syncing: false,
    pristup: null,          // true = zaplaceno / trvalý přístup, false = zamčeno (čeká na platbu), null = zatím neověřeno (offline)
    platba: null,           // poslední platba {id, vs, castka, mena, stav, …} ze stav_pristupu
    pristupInfo: null,      // celý výsledek stav_pristupu (cena, platnost, doklad, …)
    spravce: false,
    registrace: isFake || CFG.registrace === true };
  const ACC_KEY = 'vykresy.pristup.';     // + user_id → poslední známý stav přístupu (offline start)
  let pollMs = (Number(CFG.kontrolaPlatbySekund) || 20) * 1000;

  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  const nowIso = () => new Date().toISOString();
  const safe = (s) => (String(s || 'soubor').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^\w.-]+/g, '_').replace(/^_+|_+$/g, '') || 'soubor').slice(0, 80);
  function emit() { for (const f of subs) { try { f(status()); } catch (e) { /* nic */ } } }
  function status() { return { ...st, user, fake: isFake }; }

  /** jméno → normalizované (malá písmena, bez diakritiky); null = neplatné */
  function normName(s) {
    const n = String(s || '').trim().normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
    return /^[a-z0-9][a-z0-9._-]{2,31}$/.test(n) ? n : null;
  }
  const emailOf = (jmeno) => `${jmeno}@${DOMAIN}`;
  /** zobrazované jméno: u starých účtů jméno, u registrovaných e-mailem celý e-mail */
  const nameOf = (u) => {
    if (!u) return '';
    if (u.user_metadata && u.user_metadata.jmeno) return u.user_metadata.jmeno;
    const e = String(u.email || '');
    return e.toLowerCase().endsWith('@' + DOMAIN) ? e.split('@')[0] : e;
  };
  /** platný e-mail (jednoduchá kontrola; skutečnou dělá potvrzovací e-mail) */
  const isEmail = (s) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(String(s || '').trim());

  function device() {
    const DK = 'vykresy.device' + (typeof Store !== 'undefined' && Store.zarizeni ? '.' + Store.zarizeni : '');   // zápis 47: test dvou zařízení
    let id = localStorage.getItem(DK);
    if (!id) { id = Math.random().toString(36).slice(2, 10); try { localStorage.setItem(DK, id); } catch (e) { /* nic */ } }
    const ua = navigator.userAgent;
    const kind = /iPhone|iPad/.test(ua) ? 'iOS' : /Android/.test(ua) ? 'Android' : /Windows/.test(ua) ? 'Windows' : /Mac/.test(ua) ? 'Mac' : 'jiné';
    return `${kind} ${id}`;
  }

  /** chyba backendu → {net, status, message}; net = bez spojení / dočasná (opakovat) */
  function classify(e) {
    const status = e && (e.status || e.statusCode) ? Number(e.status || e.statusCode) : 0;
    const msg = (e && (e.message || e.error_description || e.error)) || String(e);
    const net = !status || status === 408 || status === 429 || status >= 500 || /fetch|network|Failed to fetch|NetworkError|timeout|offline/i.test(msg);
    return { net, status, message: msg };
  }
  class CloudError extends Error { constructor(message, status) { super(message); this.status = status; this.name = 'CloudError'; } }

  /** uložená session Supabase (i s prošlým tokenem) → uživatel; offline se tak dá pokračovat */
  function storedUser() {
    try {
      const s = JSON.parse(localStorage.getItem(AUTH_KEY) || 'null');
      const ses = s && (s.currentSession || s);
      return ses && ses.refresh_token && ses.user && ses.user.id ? ses.user : null;
    } catch (e) { return null; }
  }

  /* ================================================================ Supabase backend */
  function supabaseBackend() {
    const url = CFG.url.replace(/\/+$/, '');
    const sb = window.supabase.createClient(url, CFG.anonKey, {
      // detectSessionInUrl: po kliknutí na odkaz v potvrzovacím e-mailu se uživatel přihlásí rovnou
      auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, storageKey: AUTH_KEY },
    });
    const chk = (r) => { if (r.error) throw new CloudError(r.error.message || 'chyba databáze', r.status || r.error.status || 0); return r.data; };
    async function token() {
      const { data } = await sb.auth.getSession();
      if (!data.session) throw new CloudError('Nejste přihlášeni', 401);
      return data.session.access_token;
    }
    const encPath = (p) => p.split('/').map(encodeURIComponent).join('/');
    return {
      kind: 'supabase',
      async session() {
        // offline s prošlým tokenem vrací getSession null, ale session v úložišti zůstává (obnoví se po připojení)
        try { const { data } = await sb.auth.getSession(); if (data.session) return data.session.user; } catch (e) { /* offline */ }
        return storedUser();
      },
      onAuth(fn) { sb.auth.onAuthStateChange((ev, s) => fn(ev, s ? s.user : null)); },
      /** → {user, needsConfirm}; s potvrzením e-mailu (Supabase „Confirm email“) se session nevrací */
      async signUp(email, password, meta) {
        const redirect = location.origin + location.pathname;
        const r = await sb.auth.signUp({ email, password, options: { data: meta || {}, emailRedirectTo: redirect } });
        if (r.error) throw new CloudError(r.error.message, r.error.status);
        // existující e-mail: Supabase kvůli soukromí vrací uživatele bez identit a bez chyby
        if (r.data.user && Array.isArray(r.data.user.identities) && !r.data.user.identities.length) throw new CloudError('User already registered', 422);
        return { user: r.data.user, needsConfirm: !r.data.session };
      },
      async resend(email) {
        const r = await sb.auth.resend({ type: 'signup', email, options: { emailRedirectTo: location.origin + location.pathname } });
        if (r.error) throw new CloudError(r.error.message, r.error.status);
      },
      /** Edge Function zalozit-platbu (VS, částka, účet z tajemství) */
      async zalozitPlatbu() {
        const r = await sb.functions.invoke('zalozit-platbu', { method: 'POST', body: {} });
        if (r.error) {
          let b = null; try { b = await r.error.context.json(); } catch (e) { /* bez těla */ }
          const sc = (r.error.context && r.error.context.status) || 0;
          throw new CloudError(b ? `${b.chyba || ''}: ${b.zprava || ''}` : (r.error.message || 'zalozit-platbu selhala'), sc);
        }
        return r.data;
      },
      /** Edge Function poslat-doklad (PDF dokladu e-mailem na adresu účtu) */
      async poslatDoklad(id, pdfBase64) {
        const r = await sb.functions.invoke('poslat-doklad', { method: 'POST', body: { doklad_id: id, pdf_base64: pdfBase64 } });
        if (r.error) {
          let b = null; try { b = await r.error.context.json(); } catch (e) { /* bez těla */ }
          const sc = (r.error.context && r.error.context.status) || 0;
          throw new CloudError(b ? `${b.chyba || ''}: ${b.zprava || ''}` : (r.error.message || 'poslat-doklad selhala'), sc);
        }
        return r.data;
      },
      async signIn(email, password) {
        const r = await sb.auth.signInWithPassword({ email, password });
        if (r.error) throw new CloudError(r.error.message, r.error.status);
        return r.data.user;
      },
      async signOut() { await sb.auth.signOut({ scope: 'local' }); },
      async upsert(table, rows) { chk(await sb.from(table).upsert(rows, { onConflict: 'user_id,id' })); },
      async select(table, q = {}) {
        let b = sb.from(table).select(q.cols || '*');
        for (const [k, v] of Object.entries(q.eq || {})) b = b.eq(k, v);
        if (q.order) b = b.order(q.order, { ascending: !!q.asc });
        if (q.limit) b = b.limit(q.limit);
        return chk(await b) || [];
      },
      async remove(table, eq) {
        let b = sb.from(table).delete();
        for (const [k, v] of Object.entries(eq)) b = b.eq(k, v);
        chk(await b);
      },
      async rpc(name, args) { return chk(await sb.rpc(name, args || {})); },
      /** žádost o přístup – anonymní vložení (RLS: jen insert, bez čtení zpět) */
      async request(row) { chk(await sb.from('zadosti_o_pristup').insert(row)); },
      /** nahrání s průběhem (XHR – fetch průběh odesílání neumí) */
      async upload(path, blob, onProgress) {
        const tok = await token();
        return new Promise((res, rej) => {
          const x = new XMLHttpRequest();
          x.open('POST', `${url}/storage/v1/object/${BUCKET}/${encPath(path)}`);
          x.setRequestHeader('Authorization', 'Bearer ' + tok);
          x.setRequestHeader('apikey', CFG.anonKey);
          x.setRequestHeader('x-upsert', 'true');
          x.setRequestHeader('Content-Type', blob.type || 'application/octet-stream');
          x.setRequestHeader('cache-control', 'max-age=3600');
          x.timeout = Math.max(120000, blob.size / 20);        // aspoň 20 kB/s
          x.upload.onprogress = (e) => { if (onProgress && e.lengthComputable) onProgress(e.loaded, e.total); };
          x.onload = () => {
            if (x.status >= 200 && x.status < 300) return res();
            let m = x.responseText; try { const j = JSON.parse(m); m = j.message || j.error || m; } catch (e) { /* text */ }
            const sc = Number((() => { try { return JSON.parse(x.responseText).statusCode; } catch (e) { return 0; } })()) || x.status;
            rej(new CloudError(`Nahrání selhalo: ${m}`, sc));
          };
          x.onerror = () => rej(new CloudError('Nahrání selhalo – bez spojení', 0));
          x.ontimeout = () => rej(new CloudError('Nahrání selhalo – vypršel čas (timeout)', 0));
          x.send(blob);
        });
      },
      async download(path) {
        const r = await sb.storage.from(BUCKET).download(path);
        if (r.error) throw new CloudError('Stažení souboru selhalo: ' + (r.error.message || path), r.error.status || r.error.statusCode || 0);
        return r.data;
      },
      /** podepsaný odkaz ke stažení (soukromý bucket – odkaz platí jen do expirace) */
      async signedUrl(path, seconds, downloadName) {
        const r = await sb.storage.from(BUCKET).createSignedUrl(path, seconds, downloadName ? { download: downloadName } : undefined);
        if (r.error || !r.data) throw new CloudError('Odkaz ke stažení nejde vytvořit: ' + ((r.error && r.error.message) || path), (r.error && (r.error.status || r.error.statusCode)) || 0);
        return r.data.signedUrl;
      },
      /** zápis 45: podepsaný odkaz do soukromého bucketu „soukrome“ (RLS: čte jen ma_pristup(auth.uid())) */
      async signedUrlSoukrome(path, seconds, downloadName) {
        const r = await sb.storage.from('soukrome').createSignedUrl(path, seconds, downloadName ? { download: downloadName } : undefined);
        if (r.error || !r.data) throw new CloudError('Odkaz nejde vytvořit: ' + ((r.error && r.error.message) || path), (r.error && (r.error.status || r.error.statusCode)) || 400);
        return r.data.signedUrl;
      },
      async removeFiles(paths) {
        for (let i = 0; i < paths.length; i += 100) {
          const r = await sb.storage.from(BUCKET).remove(paths.slice(i, i + 100));
          if (r.error) throw new CloudError('Smazání souborů selhalo: ' + r.error.message, r.error.status || r.error.statusCode || 0);
        }
      },
    };
  }

  /* ================================================================ falešný backend (testy) */
  function fakeBackend() {
    // ?fakedb=jmeno → oddělená testovací databáze i session (souběžné testy v jiných kartách se nepřepisují)
    const SUF = ((/[?&]fakedb=([\w-]+)/.exec(location.search) || [])[1] || '');
    const DBN = 'vykresy-fakecloud' + (SUF ? '-' + SUF : '');
    let dbp = null;
    const db = () => dbp || (dbp = new Promise((res, rej) => {
      const r = indexedDB.open(DBN, 1);
      r.onupgradeneeded = () => r.result.createObjectStore('kv');
      r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
    }));
    const kv = async (mode, fn) => { const d = await db(); return new Promise((res, rej) => { const t = d.transaction('kv', mode); const o = fn(t.objectStore('kv')); t.oncomplete = () => res(o && o.result); t.onerror = () => rej(t.error); }); };
    const kget = (k) => kv('readonly', s => s.get(k));
    const kput = (k, v) => kv('readwrite', s => s.put(v, k));
    const kdel = (k) => kv('readwrite', s => s.delete(k));
    const F = { offline: false, delay: 0, failNext: 0 };
    const SKEY = 'vykresy.fakesession' + (SUF ? '.' + SUF : '');
    const authFns = [];
    const cur = () => { try { return JSON.parse(localStorage.getItem(SKEY) || 'null'); } catch (e) { return null; } };
    async function gate() {
      if (F.delay) await new Promise(r => setTimeout(r, F.delay));
      if (F.offline) throw new CloudError('Failed to fetch (fake offline)', 0);
      if (F.failNext > 0) { F.failNext--; throw new CloudError('fake 503', 503); }
    }
    function uid() { const s = cur(); if (!s) throw new CloudError('JWT missing', 401); return s.id; }
    const PK = { profily: ['user_id'] };
    const keyOf = (t, r) => (PK[t] || ['user_id', 'id']).map(k => r[k]).join('|');
    async function tables() { return (await kget('tables')) || {}; }
    /* --- registrace s platbou: stejná pravidla jako migrace 20261217_04 (ma_pristup, RLS, platby) --- */
    const DATA = ['projekty', 'skeny', 'cteni', 'vysledky', 'operace'];        // RLS: vlastní řádky A ma_pristup
    const READONLY = ['platby', 'profily', 'nastaveni', 'doklady'];              // klient jen čte
    const NAST0 = { cena: 500, mena: 'CZK', platnost_dni: null, doklad: 'faktura', dph_platce: false, sazba_dph: 21,
      predmet: 'Registrace a přístup do aplikace Výkresy do CAD (jednorázově, bez omezení doby)', zprava: 'Vykresy do CAD' };
    const TEST_IBAN = 'CZ3200000000000000001234';                                // testovací, neexistující účet
    const nast = async () => ({ ...NAST0, ...((await kget('nastaveni')) || {}) });
    const platne = (p, n) => p.stav === 'zaplaceno' && (n.platnost_dni == null || Date.parse(p.zaplaceno_at) + n.platnost_dni * 864e5 > Date.now());
    async function maPristup(me, t0) {
      const t = t0 || await tables(), n = await nast();
      const pr = (t.profily || []).find(r => r.user_id === me);
      if (pr && (pr.trvaly_pristup || pr.spravce)) return true;
      return (t.platby || []).some(p => p.user_id === me && platne(p, n));
    }
    const pragDate = (iso) => new Date(iso || Date.now()).toLocaleDateString('sv-SE', { timeZone: 'Europe/Prague' });
    /** jako public.vystavit_doklad: doklad k zaplacené platbě, číslo RRRR + 4 místa popořadě; bez prodávajícího nic */
    async function vystavitDoklad(t, p) {
      const n = await nast(), d = t.doklady = t.doklady || [];
      if (p.stav !== 'zaplaceno' || n.doklad !== 'faktura' || d.some(x => x.platba_id === p.id)) return null;
      const s = await kget('prodavajici');
      if (!s || (n.dph_platce && !s.dic)) return null;
      const dnes = pragDate(), rok = +dnes.slice(0, 4), rada = t.doklady_rada = t.doklady_rada || {};
      const poradi = rada[rok] = (rada[rok] || 0) + 1;
      const pr = (t.profily || []).find(r => r.user_id === p.user_id) || {};
      const u = ((await kget('users')) || []).find(x => x.id === p.user_id) || {};
      const zaklad = n.dph_platce ? Math.round(p.castka / (1 + n.sazba_dph / 100) * 100) / 100 : null;
      const row = { id: crypto.randomUUID(), cislo: rok + String(poradi).padStart(4, '0'), rok, poradi, platba_id: p.id, user_id: p.user_id,
        druh: n.dph_platce ? 'danovy_doklad' : 'faktura', vystaveno: dnes, datum_platby: pragDate(p.zaplaceno_at), castka: p.castka, mena: p.mena,
        dph_platce: !!n.dph_platce, sazba_dph: n.dph_platce ? n.sazba_dph : null, zaklad, dph: n.dph_platce ? Math.round((p.castka - zaklad) * 100) / 100 : null,
        predmet: n.predmet, vs: p.vs, prodavajici: { ...s }, kupujici: { ...(pr.fakturacni || {}), ...(u.email ? { email: u.email } : {}) }, vytvoreno: nowIso() };
      d.push(row); return row;
    }
    const isAdmin = async (me) => { const pr = ((await tables()).profily || []).find(r => r.user_id === me); return !!(pr && pr.spravce); };
    const denied = (table) => new CloudError(`permission denied for table ${table}`, 403);
    const newVs = () => String(1000000000 + Math.floor(Math.random() * 9000000000));
    function profileName(u, t) {
      let z = String((u.jmeno || u.email.split('@')[0]) || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9._-]+/g, '').replace(/^[._-]+/, '');
      if (z.length < 3) z += 'ucet';
      z = z.slice(0, 24); let j = z, i = 0;
      while ((t.profily || []).some(r => r.jmeno === j)) j = `${z}-${(++i).toString(16).padStart(6, '0')}`;
      return j;
    }
    const api = {
      kind: 'fake', F,
      async session() { const s = cur(); return s ? { id: s.id, email: s.email, user_metadata: s.jmeno ? { jmeno: s.jmeno } : {} } : null; },
      onAuth(fn) { authFns.push(fn); },
      /** test: server zneplatnil přihlášení (jako SIGNED_OUT ze Supabase po neplatném refresh tokenu) */
      _expire() { localStorage.removeItem(SKEY); for (const f of authFns) f('SIGNED_OUT', null); },
      /** test: token tiše přestal platit (bez SIGNED_OUT) → zápisy dostanou 401 */
      _zneplatnit() { localStorage.removeItem(SKEY); },
      /** e-mail mimo interní doménu musí uživatel potvrdit (jako „Confirm email“ v Supabase) → bez session */
      async signUp(email, password, meta) {
        await gate();
        const users = (await kget('users')) || [];
        if (users.find(u => u.email === email)) throw new CloudError('User already registered', 422);
        if (String(password).length < 6) throw new CloudError('Password should be at least 6 characters.', 422);
        const needsConfirm = !email.toLowerCase().endsWith('@' + DOMAIN);
        const u = { id: crypto.randomUUID(), email, pw: password, jmeno: (meta && meta.jmeno) || '', confirmed: !needsConfirm };
        users.push(u); await kput('users', users);
        const t = await tables(); (t.profily = t.profily || []).push({ user_id: u.id, jmeno: profileName(u, t), vytvoreno: nowIso(), trvaly_pristup: false, spravce: false }); await kput('tables', t);
        if (!needsConfirm) localStorage.setItem(SKEY, JSON.stringify(u));
        return { user: { id: u.id, email, user_metadata: meta || {} }, needsConfirm };
      },
      async resend(email) { await gate(); if (!((await kget('users')) || []).some(u => u.email === email && !u.confirmed)) throw new CloudError('Email already confirmed or user not found', 400); },
      /** test: uživatel klikl na odkaz v potvrzovacím e-mailu */
      async _potvrdit(email) { const users = (await kget('users')) || []; const u = users.find(x => x.email === email); if (!u) throw new Error('neznámý e-mail'); u.confirmed = true; await kput('users', users); },
      async signIn(email, password) {
        await gate();
        const u = ((await kget('users')) || []).find(x => x.email === email && x.pw === password);
        if (!u) throw new CloudError('Invalid login credentials', 400);
        if (u.confirmed === false) throw new CloudError('Email not confirmed', 400);
        localStorage.setItem(SKEY, JSON.stringify(u));
        return { id: u.id, email, user_metadata: u.jmeno ? { jmeno: u.jmeno } : {} };
      },
      async signOut() { localStorage.removeItem(SKEY); },
      /** Edge Function zalozit-platbu (service role → platba_zalozit) */
      async zalozitPlatbu() {
        await gate(); const me = uid();
        const u = ((await kget('users')) || []).find(x => x.id === me);
        if (!u || u.confirmed === false) throw new CloudError('email_nepotvrzen: Nejdřív potvrďte e-mail.', 403);
        const t = await tables(), n = await nast(); const a = t.platby = t.platby || [];
        let p = a.find(x => x.user_id === me && x.stav === 'ceka');
        if (!p) {
          if (await maPristup(me, t) && (n.platnost_dni == null || a.some(x => x.user_id === me && x.stav === 'zaplaceno' && Date.parse(x.zaplaceno_at) + n.platnost_dni * 864e5 > Date.now() + 30 * 864e5)))
            throw new CloudError('pristup_uz_je: Účet už má zaplacený přístup.', 409);
          let vs; do vs = newVs(); while (a.some(x => x.vs === vs));
          p = { id: crypto.randomUUID(), user_id: me, vs, castka: n.cena, mena: n.mena, stav: 'ceka', vytvoreno: nowIso(), zaplaceno_at: null, zdroj_overeni: null, bankovni_id: null, potvrdil: null };
          a.push(p); await kput('tables', t);
        }
        return { platba_id: p.id, vs: p.vs, castka: p.castka, mena: p.mena, stav: p.stav, iban: TEST_IBAN, cislo_uctu: '1234/0000', zprava: n.zprava };
      },
      /** test: Edge Function overeni-platby našla platbu v bance (service role) */
      async _zaplatit(vs, o = {}) {
        const t = await tables(); const a = t.platby || [];
        const p = a.find(x => x.vs === vs && x.stav === 'ceka');
        if (!p) throw new CloudError('platba_neceka', 400);
        if (o.bankovni_id && a.some(x => x.bankovni_id === o.bankovni_id)) throw new CloudError('duplicate key value violates unique constraint "platby_bankovni_id_key"', 409);
        Object.assign(p, { stav: 'zaplaceno', zaplaceno_at: o.kdy || nowIso(), zdroj_overeni: o.zdroj || 'banka', bankovni_id: o.bankovni_id || null });
        await vystavitDoklad(t, p);                                                   // trigger platby_doklad_upd
        await kput('tables', t); return { ...p };
      },
      /** test: aktuálnímu uživateli zaplatit (jako ruční potvrzení správcem) – pro testy, které platbu neřeší */
      async _odemknout() { const r = await this.zalozitPlatbu(); return this._zaplatit(r.vs, { zdroj: 'rucne' }); },
      async _spravce(on = true, userId) { const t = await tables(); const pr = (t.profily || []).find(r => r.user_id === (userId || uid())); if (pr) pr.spravce = !!on; await kput('tables', t); },
      async _trvaly(on = true, userId) { const t = await tables(); const pr = (t.profily || []).find(r => r.user_id === (userId || uid())); if (pr) pr.trvaly_pristup = !!on; await kput('tables', t); },
      async _upravPlatbu(vs, o) { const t = await tables(); const p = (t.platby || []).find(x => x.vs === vs); if (!p) throw new Error('neznámý VS'); Object.assign(p, o); await kput('tables', t); },
      /** Edge Function poslat-doklad – testovací režim jen zaznamená „odeslaný“ e-mail */
      async poslatDoklad(id, pdfBase64) {
        await gate(); const me = uid();
        if (!pdfBase64 || !atob(pdfBase64).startsWith('%PDF-')) throw new CloudError('spatne_pdf', 400);
        const d = ((await tables()).doklady || []).find(x => x.id === id && x.user_id === me);
        if (!d) throw new CloudError('doklad_nenalezen', 404);
        const u = ((await kget('users')) || []).find(x => x.id === me) || {};
        if (String(u.email || '').toLowerCase().endsWith('@' + DOMAIN)) throw new CloudError('bez_emailu: Účet nemá skutečný e-mail.', 400);
        const out = (await kget('odeslane')) || []; out.push({ cislo: d.cislo, komu: u.email, t: nowIso() }); await kput('odeslane', out);
        return { odeslano: true, komu: u.email };
      },
      /** test: majitel vyplnil public.prodavajici (jen smyšlené údaje!) */
      async _prodavajici(o) { await kput('prodavajici', o); },
      async _nastavit(o) { await kput('nastaveni', { ...((await kget('nastaveni')) || {}), ...o }); },
      async upsert(table, rows) {
        await gate(); const me = uid();
        if (READONLY.includes(table)) throw denied(table);
        const t = await tables(); const arr = t[table] = t[table] || [];
        if (DATA.includes(table) && !(await maPristup(me, t))) throw new CloudError('new row violates row-level security policy for table "' + table + '"', 403);
        for (const r0 of [].concat(rows)) {
          const r = { ...r0 };
          if (r.user_id == null) r.user_id = me;
          if (r.user_id !== me) throw new CloudError('new row violates row-level security policy', 403);
          if (['skeny', 'cteni', 'vysledky'].includes(table) && !(t.projekty || []).some(p => p.user_id === me && p.id === r.projekt_id))
            throw new CloudError('violates foreign key constraint', 409);
          const k = keyOf(table, r), i = arr.findIndex(x => keyOf(table, x) === k);
          if (i >= 0) { if (arr[i].user_id !== me) throw new CloudError('row-level security', 403); arr[i] = { ...arr[i], ...r }; } else arr.push(r);
        }
        await kput('tables', t);
      },
      async select(table, q = {}) {
        await gate(); const me = uid();
        const t = await tables();
        if (table === 'nastaveni') return [await nast()];
        if (DATA.includes(table) && !(await maPristup(me, t))) return [];                // RLS: bez přístupu nic
        const admin = table === 'platby' && await isAdmin(me);
        let a = (t[table] || []).filter(r => admin || r.user_id === me);                // RLS
        for (const [k, v] of Object.entries(q.eq || {})) a = a.filter(r => r[k] === v);
        if (q.order) a.sort((x, y) => (x[q.order] > y[q.order] ? 1 : -1) * (q.asc ? 1 : -1));
        if (q.limit) a = a.slice(0, q.limit);
        return JSON.parse(JSON.stringify(a));
      },
      async remove(table, eq) {
        await gate(); const me = uid();
        if (READONLY.includes(table)) throw denied(table);
        const t = await tables();
        if (DATA.includes(table) && !(await maPristup(me, t))) return;                    // RLS: smaže 0 řádků
        const hit = (r) => r.user_id === me && Object.entries(eq).every(([k, v]) => r[k] === v);
        t[table] = (t[table] || []).filter(r => !hit(r));
        if (table === 'projekty') for (const c of ['skeny', 'cteni', 'vysledky']) t[c] = (t[c] || []).filter(r => !(r.user_id === me && (eq.id == null || r.projekt_id === eq.id)));
        await kput('tables', t);
      },
      async request(row) {
        await gate();
        const t = await tables(); const a = t.zadosti_o_pristup = t.zadosti_o_pristup || [];
        const now = Date.now(), k = row.kontakt.toLowerCase();
        if (a.some(z => z.kontakt.toLowerCase() === k && now - z.t < 864e5)) throw new CloudError('zadost_duplicitni', 400);
        if (a.filter(z => now - z.t < 36e5).length >= 10) throw new CloudError('zadost_limit', 400);
        a.push({ ...row, t: now, stav: 'nova' }); await kput('tables', t);
      },
      async rpc(name, args = {}) {
        await gate(); const me = uid();
        const t = await tables(), n = await nast();
        const jenSpravce = async () => { if (!(await isAdmin(me))) throw new CloudError('jen_spravce', 403); };
        switch (name) {
          case 'smazat_muj_ucet':
            for (const k of Object.keys(t)) t[k] = t[k].filter(r => r.user_id !== me); await kput('tables', t);
            await kput('users', ((await kget('users')) || []).filter(u => u.id !== me));
            localStorage.removeItem(SKEY);
            return null;
          case 'ma_pristup': {
            const who = args.uzivatel || me;
            if (who !== me && !(await isAdmin(me))) return false;
            return maPristup(who, t);
          }
          case 'stav_pristupu': {
            const pr = (t.profily || []).find(r => r.user_id === me) || {};
            const mine = (t.platby || []).filter(p => p.user_id === me && p.stav !== 'zruseno')
              .sort((a, b) => ((b.stav === 'ceka') - (a.stav === 'ceka')) || (a.vytvoreno < b.vytvoreno ? 1 : -1));
            const paid = (t.platby || []).filter(p => p.user_id === me && p.stav === 'zaplaceno').map(p => p.zaplaceno_at).sort();
            const last = paid.length ? paid[paid.length - 1] : null;
            const p = mine[0] || null;
            return {
              pristup: await maPristup(me, t), trvaly: !!pr.trvaly_pristup, spravce: !!pr.spravce, jmeno: pr.jmeno || null,
              zaplaceno_at: last, platnost_do: n.platnost_dni != null && last ? new Date(Date.parse(last) + n.platnost_dni * 864e5).toISOString() : null,
              cena: n.cena, mena: n.mena, platnost_dni: n.platnost_dni, doklad: n.doklad, dph_platce: !!n.dph_platce, fakturacni: pr.fakturacni || null,
              doklady: (t.doklady || []).filter(d => d.user_id === me).sort((a, b) => (a.cislo < b.cislo ? 1 : -1)).map(d => ({ id: d.id, cislo: d.cislo, vystaveno: d.vystaveno })),
              platba: p && { id: p.id, vs: p.vs, castka: p.castka, mena: p.mena, stav: p.stav, vytvoreno: p.vytvoreno, zaplaceno_at: p.zaplaceno_at, zdroj_overeni: p.zdroj_overeni },
            };
          }
          case 'nastav_fakturacni_udaje': {
            if (!me) throw new CloudError('neprihlasen', 401);
            const u = args.udaje || {}, v = {};
            for (const [k, max] of [['jmeno', 120], ['adresa', 300], ['ico', 20], ['dic', 20]]) { const x = String(u[k] || '').trim().slice(0, max); if (x) v[k] = k === 'dic' ? x.toUpperCase() : x; }
            if (v.ico && !/^[0-9]{8}$/.test(v.ico)) throw new CloudError('ico_neplatne', 400);
            if (v.dic && !/^[A-Z]{2}[0-9A-Z]{2,12}$/.test(v.dic)) throw new CloudError('dic_neplatne', 400);
            const pr = (t.profily || []).find(r => r.user_id === me); if (pr) pr.fakturacni = Object.keys(v).length ? v : null;
            await kput('tables', t); return v;
          }
          case 'vystavit_chybejici_doklady': {
            await jenSpravce(); let k = 0;
            for (const p of (t.platby || []).filter(x => x.stav === 'zaplaceno').sort((a, b) => (a.zaplaceno_at > b.zaplaceno_at ? 1 : -1))) if (await vystavitDoklad(t, p)) k++;
            await kput('tables', t); return k;
          }
          case 'platby_cekajici': {
            await jenSpravce();
            const users = (await kget('users')) || [];
            return (t.platby || []).filter(p => p.stav === 'ceka').sort((a, b) => (a.vytvoreno > b.vytvoreno ? 1 : -1)).map(p => ({
              id: p.id, vs: p.vs, castka: p.castka, mena: p.mena, vytvoreno: p.vytvoreno,
              jmeno: ((t.profily || []).find(r => r.user_id === p.user_id) || {}).jmeno || null, email: (users.find(u => u.id === p.user_id) || {}).email || null }));
          }
          case 'platba_potvrdit': case 'platba_zrusit': {
            await jenSpravce();
            const p = (t.platby || []).find(x => x.id === args.platba && x.stav === 'ceka');
            if (!p) throw new CloudError('platba_neceka', 400);
            if (name === 'platba_potvrdit') { Object.assign(p, { stav: 'zaplaceno', zaplaceno_at: nowIso(), zdroj_overeni: 'rucne', potvrdil: me }); await vystavitDoklad(t, p); }
            else p.stav = 'zruseno';
            await kput('tables', t); return { ...p };
          }
          default: throw new CloudError('unknown rpc ' + name, 404);
        }
      },
      async upload(path, blob, onProgress) {
        const me = uid();
        if (path.split('/')[0] !== me || !(await maPristup(me))) throw new CloudError('new row violates row-level security policy', 403);
        for (let i = 1; i <= 4; i++) { await gate(); if (onProgress) onProgress(blob.size * i / 4, blob.size); await new Promise(r => setTimeout(r, 30)); }
        await kput('file:' + path, blob);
      },
      async download(path) {
        await gate(); const me = uid();
        if (path.split('/')[0] !== me || !(await maPristup(me))) throw new CloudError('Object not found', 400);
        const b = await kget('file:' + path); if (!b) throw new CloudError('Object not found', 404); return b;
      },
      async signedUrl(path) {
        await gate(); const me = uid();
        if (path.split('/')[0] !== me || !(await maPristup(me))) throw new CloudError('Object not found', 400);
        const b = await kget('file:' + path); if (!b) throw new CloudError('Object not found', 404);
        return URL.createObjectURL(b);                     // testovací režim: místní odkaz místo podepsané URL
      },
      /** zápis 45: soukromý bucket „soukrome“ se ma_pristup (F.maPristup true/false přebije, jinak skutečné maPristup falešného backendu) */
      async signedUrlSoukrome(path) {
        await gate(); const me = uid();
        const ok = typeof F.maPristup === 'boolean' ? F.maPristup : await maPristup(me);
        if (!ok) throw new CloudError('Object not found', 400);          // jako Storage: RLS soubor skryje
        const b = await kget('soukrome:' + path); if (!b) throw new CloudError('Object not found', 404);
        return URL.createObjectURL(b);
      },
      /** test: správce nahrál soubor do „soukrome“ (v ostrém provozu nastroje/nahraj_mcp_soubor.py) */
      async _putSoukrome(path, blob) { await kput('soukrome:' + path, blob); },
      async removeFiles(paths) { await gate(); const me = uid(); if (!(await maPristup(me))) return; for (const p of paths) if (p.split('/')[0] === me) await kdel('file:' + p); },
      async _files() { const d = await db(); return new Promise(res => { const r = d.transaction('kv').objectStore('kv').getAllKeys(); r.onsuccess = () => res(r.result.filter(k => String(k).startsWith('file:'))); }); },
      async _tables() { return tables(); },
      /** test (zápis 47): poškodit / upravit tabulky přímo (např. list v cloudu „zmizel“) */
      async _upravTabulky(fn) { const t = await tables(); await fn(t); await kput('tables', t); },
    };
    // zápisy (čti–uprav–zapiš celé „tables“) za sebou, jinak by se souběžné zápisy přepisovaly
    let lockP = Promise.resolve();
    for (const k of ['signUp', 'zalozitPlatbu', '_zaplatit', '_spravce', '_trvaly', '_upravPlatbu', '_prodavajici', '_upravTabulky', 'upsert', 'remove', 'request', 'rpc']) {
      const f = api[k];
      api[k] = function (...a) { const r = lockP.then(() => f.apply(api, a)); lockP = r.catch(() => {}); return r; };
    }
    return api;
  }

  /* ================================================================ start a účet */
  async function init() {
    st.configured = isFake || !!(CFG.url && CFG.anonKey);
    if (!st.configured) { st.inited = true; emit(); return status(); }
    try {
      if (isFake) be = fakeBackend();
      else if (window.supabase && window.supabase.createClient) be = supabaseBackend();
      else {                              // knihovna se nenačetla (offline) → přihlášený uživatel pokračuje lokálně
        const su = storedUser();
        if (su) { user = { id: su.id, jmeno: nameOf(su) }; loadAccess(); }
        throw new Error('Knihovna Supabase se nenačetla (offline při prvním spuštění?)');
      }
      const u = await be.session();
      user = u ? { id: u.id, jmeno: nameOf(u) } : null;
      be.onAuth((ev, u2) => {
        if (ev === 'SIGNED_OUT') {
          if (user && !loggingOut) st.expired = user.jmeno || 'účet';   // zneplatněno serverem → znovu přihlásit
          user = null; clearAccess(); emit();
        } else if (u2 && (!user || user.id !== u2.id)) {               // i přihlášení odkazem z potvrzovacího e-mailu
          user = { id: u2.id, jmeno: nameOf(u2) }; st.expired = ''; loadAccess(); emit(); refreshAccess().then(() => kick());
        }
      });
      st.ready = true;
      if (user) { loadAccess(); await refreshAccess(); }
    } catch (e) { st.lastError = e.message; ErrLog.add('cloud – start', e); }
    st.inited = true;
    window.addEventListener('online', () => { st.online = true; emit(); if (user && st.pristup !== true) refreshAccess(); wake(); });
    window.addEventListener('offline', () => { st.online = false; emit(); });
    document.addEventListener('visibilitychange', () => { if (document.visibilityState !== 'visible') return; if (user && st.pristup === false) refreshAccess(); wake(); });
    // zápis 47: zavření appky během nahrávání → upozornit (data nezmizí, ale druhé zařízení je uvidí až po dalším otevření)
    window.addEventListener('beforeunload', (ev) => { if (unsentWarning()) { ev.preventDefault(); ev.returnValue = ''; } });
    await countPending();
    emit();
    kick(0);
    return status();
  }

  function authMessage(e) {
    const m = (e && e.message) || String(e);
    if (/already registered|already exists|duplicate/i.test(m)) return 'Účet s tímto e-mailem (jménem) už existuje – přihlaste se, nebo použijte jiný.';
    if (/email not confirmed/i.test(m)) return 'E-mail ještě není potvrzený – klikněte na odkaz v e-mailu, který vám přišel (zkontrolujte i spam). Potom se přihlaste.';
    if (/signups? not allowed|signup.*disabled/i.test(m)) return 'Registrace je na serveru zatím vypnutá. Zkuste to později.';
    if (/invalid login|invalid credentials/i.test(m)) return 'Špatný e-mail (jméno) nebo heslo.';
    if (/at least|password.*short|weak/i.test(m)) return 'Heslo je příliš krátké nebo slabé (aspoň 6 znaků).';
    if (/email.*invalid|invalid.*email/i.test(m)) return 'Server odmítl interní adresu účtu – je potřeba změnit emailDomain v js/config.js.';
    if (/rate limit|too many/i.test(m)) return 'Příliš mnoho pokusů – počkejte chvíli a zkuste to znovu.';
    if (classify(e).net) return 'Bez spojení se serverem – zkontrolujte internet.';
    return m;
  }
  /**
   * Registrace e-mailem a heslem → {user, needsConfirm}. Při needsConfirm přišel uživateli potvrzovací e-mail
   * a přihlásí se až po kliknutí na odkaz. Jméno místo e-mailu jen v testovacím cloudu (?cloud=fake).
   */
  async function register(kdo, heslo) {
    if (!st.registrace) throw new Error('Registrace je vypnutá.');
    if (!st.ready) throw new Error('Cloud není dostupný.');
    const raw = String(kdo || '').trim();
    let email, meta = {};
    if (raw.includes('@')) {
      if (!isEmail(raw)) throw new Error('Zadejte platný e-mail.');
      email = raw.toLowerCase();
    } else {
      if (!isFake) throw new Error('Pro registraci zadejte svůj e-mail.');
      const n = normName(raw);
      if (!n) throw new Error('Jméno: 3–32 znaků, písmena bez diakritiky, číslice, tečka, pomlčka nebo podtržítko.');
      email = emailOf(n); meta = { jmeno: n };
    }
    if (String(heslo || '').length < 8 && !meta.jmeno) throw new Error('Heslo musí mít aspoň 8 znaků.');
    let r;
    try { r = await be.signUp(email, heslo, meta); }
    catch (e) { throw new Error(authMessage(e)); }
    if (r.needsConfirm) return { user: null, needsConfirm: true, email };
    user = { id: r.user.id, jmeno: meta.jmeno || nameOf(r.user) };
    clearAccess(); await refreshAccess();
    emit(); op('ucet', 'registrace účtu', {}); kick(0);
    return { ...user, user, needsConfirm: false, email };
  }
  /** znovu poslat potvrzovací e-mail */
  async function resendConfirm(email) {
    if (!st.ready) throw new Error('Cloud není dostupný.');
    if (!isEmail(email)) throw new Error('Zadejte e-mail, se kterým jste se registrovali.');
    try { await be.resend(String(email).trim().toLowerCase()); } catch (e) { throw new Error(authMessage(e)); }
  }
  /** přihlášení e-mailem (noví uživatelé) nebo jménem (staré účty → <jmeno>@<emailDomain>) */
  async function login(kdo, heslo) {
    if (!st.ready) throw new Error('Cloud není dostupný.');
    const raw = String(kdo || '').trim();
    let email, n = null;
    if (raw.includes('@')) { if (!isEmail(raw)) throw new Error('Neplatný e-mail.'); email = raw.toLowerCase(); }
    else { n = normName(raw); if (!n) throw new Error('Neplatné jméno.'); email = emailOf(n); }
    try { const u = await be.signIn(email, heslo); user = { id: u.id, jmeno: nameOf(u) || n || email }; st.expired = ''; }
    catch (e) { throw new Error(authMessage(e)); }
    st.authExpired = false;
    loadAccess(); await refreshAccess();
    try { for (const q of await Store.queue.all()) if (q.user === user.id && q.next) { q.next = 0; q.attempts = 0; q.auth = 0; await Store.queue.put(q); } } catch (e) { /* nic */ }   // zápisy čekající po vypršení přihlášení hned odeslat
    emit(); op('ucet', 'přihlášení', {}); kick(0);
    return user;
  }
  async function logout() {
    if (!user) return;
    loggingOut = true;
    try {
      if (be) {
        await op('ucet', 'odhlášení', {});
        await flush(4000).catch(() => {});
        await be.signOut();
      } else localStorage.removeItem(AUTH_KEY);          // offline bez knihovny
    } finally { loggingOut = false; }
    user = null; st.expired = ''; clearAccess(); await countPending(); emit();
  }
  /** smaže všechna data účtu v cloudu (soubory, řádky) a účet; místní mezipaměť účtu taky */
  async function deleteAccount() {
    if (!user) return;
    const me = user.id;
    const paths = new Set();
    for (const r of await be.select('projekty', { cols: 'list_cesta' })) if (r.list_cesta) paths.add(r.list_cesta);
    for (const t of ['skeny', 'vysledky']) for (const r of await be.select(t, { cols: 'cesta' })) if (r.cesta) paths.add(r.cesta);
    if (paths.size) await be.removeFiles([...paths]);
    await be.rpc('smazat_muj_ucet');
    try { await be.signOut(); } catch (e) { /* uživatel už neexistuje */ }
    for (const q of await Store.queue.all()) if (q.user === me) await Store.queue.del(q.seq);
    for (const p of await Store.list()) if (p.owner === me) await Store.del(p.id);
    user = null; clearAccess(); await countPending(); emit();
  }

  /** žádost o přístup (bez účtu): jméno, kontakt, důvod; limity proti spamu hlídá i databáze */
  async function requestAccess(d) {
    if (!st.ready || !be) throw new Error('Server teď není dostupný – zkuste to později.');
    const jmeno = String(d.jmeno || '').trim(), kontakt = String(d.kontakt || '').trim(), duvod = String(d.duvod || '').trim();
    if (jmeno.length < 2 || jmeno.length > 80) throw new Error('Vyplňte jméno (2–80 znaků).');
    if (kontakt.length < 5 || kontakt.length > 120) throw new Error('Vyplňte kontakt – e-mail nebo telefon (5–120 znaků).');
    if (duvod.length > 1000) throw new Error('Důvod je moc dlouhý (nejvýš 1000 znaků).');
    const pj = d.pozadovane ? normName(d.pozadovane) : null;
    if (d.pozadovane && !pj) throw new Error('Přihlašovací jméno: 3–32 znaků, písmena bez diakritiky, číslice, tečka, pomlčka nebo podtržítko.');
    try { await be.request({ jmeno, kontakt, duvod, pozadovane_jmeno: pj, zarizeni: device() }); }
    catch (e) {
      const m = (e && e.message) || '';
      if (/zadost_duplicitni/.test(m)) throw new Error('Z tohoto kontaktu už žádost přišla – vyčkejte prosím na vyřízení.');
      if (/zadost_limit/.test(m)) throw new Error('Teď přišlo příliš mnoho žádostí – zkuste to prosím později.');
      if (classify(e).net) throw new Error('Bez spojení se serverem – zkontrolujte internet.');
      throw new Error('Žádost se nepodařilo odeslat: ' + m);
    }
  }


  /* ================================================================ přístup a platba (zápis 43) */
  let pollTimer = null;
  function loadAccess() {          // poslední známý stav (offline start bez ověření)
    if (!user) return;
    try {
      const c = JSON.parse(localStorage.getItem(ACC_KEY + user.id) || 'null');
      if (c) { st.pristup = !!c.pristup; st.platba = c.platba || null; st.spravce = !!c.spravce; st.pristupInfo = c; }
    } catch (e) { /* nic */ }
  }
  function clearAccess() { st.pristup = null; st.platba = null; st.spravce = false; st.pristupInfo = null; schedulePoll(); }
  /** zeptá se serveru na stav přístupu; vrací true/false, null = nejde ověřit (offline) */
  async function refreshAccess() {
    if (!user || !be || !st.ready) return st.pristup;
    const was = st.pristup;
    try {
      const s = await be.rpc('stav_pristupu');
      st.pristupInfo = s; st.pristup = !!s.pristup; st.platba = s.platba || null; st.spravce = !!s.spravce;
      try { localStorage.setItem(ACC_KEY + user.id, JSON.stringify({ ...s, t: Date.now() })); } catch (e) { /* nic */ }
      if (was === false && st.pristup) { op('platba', 'přístup odemčen (platba přijata)', { vs: st.platba && st.platba.vs }); kick(0); }
    } catch (e) {
      const c = classify(e);
      // migrace ještě není na serveru (funkce neexistuje) → zámek nevynucovat, data stejně chrání RLS
      if (/stav_pristupu|could not find the function|PGRST202|unknown rpc/i.test(c.message) && !c.net) { st.pristup = true; st.pristupInfo = { pristup: true, bezPlateb: true }; }
      else if (!c.net) ErrLog.add('cloud – stav přístupu', e);
    }
    schedulePoll(); emit();
    return st.pristup;
  }
  /** do zaplacení se stav kontroluje sám (~20 s); po zaplacení se appka odemkne bez dalšího kliknutí */
  function schedulePoll() {
    clearTimeout(pollTimer); pollTimer = null;
    if (user && st.pristup === false) pollTimer = setTimeout(() => { refreshAccess(); }, pollMs);
  }
  /** založí (nebo vrátí čekající) platbu: {vs, castka, mena, iban, cislo_uctu, zprava, stav} */
  async function zalozitPlatbu() {
    if (!user || !be || !st.ready) throw new Error('Nejste přihlášeni nebo server není dostupný.');
    let r;
    try { r = await be.zalozitPlatbu(); }
    catch (e) {
      const m = (e && e.message) || '';
      if (/pristup_uz_je/.test(m)) { await refreshAccess(); throw new Error('Účet už má zaplacený přístup.'); }
      if (/email_nepotvrzen/.test(m)) throw new Error('Nejdřív potvrďte e-mail (odkaz v e-mailu od nás).');
      if (/nenastaveno/.test(m)) throw new Error('Platby zatím nejsou na serveru nastavené. Zkuste to prosím později.');
      if (classify(e).net) throw new Error('Bez spojení se serverem – zkontrolujte internet.');
      throw new Error('Platbu se nepodařilo připravit: ' + m);
    }
    st.platba = { ...(st.platba || {}), id: r.platba_id, vs: r.vs, castka: r.castka, mena: r.mena, stav: r.stav };
    emit();
    return r;
  }
  /** správce: čekající platby a ruční potvrzení (záloha za automatické ověření z banky) */
  async function cekajiciPlatby() { if (!st.spravce) throw new Error('Jen pro správce.'); return (await be.rpc('platby_cekajici')) || []; }
  async function potvrditPlatbu(id) {
    if (!st.spravce) throw new Error('Jen pro správce.');
    const p = await be.rpc('platba_potvrdit', { platba: id });
    op('platba', `platba ${p && p.vs} potvrzena ručně`, { vs: p && p.vs, platba: id });
    return p;
  }
  /** doklady (faktury) přihlášeného účtu ze stav_pristupu: [{id, cislo, vystaveno}] */
  function doklady() { return (st.pristupInfo && st.pristupInfo.doklady) || []; }
  /** celý řádek dokladu (RLS: jen vlastní) → PDF přes Python (doklad.py); vrací File */
  async function dokladPdf(id) {
    if (!user || !be || !st.ready) throw new Error('Nejste přihlášeni nebo server není dostupný.');
    const rows = await be.select('doklady', { eq: { id } });
    if (!rows || !rows.length) throw new Error('Doklad se nenašel.');
    const r = await PY.call('doklad_pdf', { doklad: rows[0] });
    const f = r.files[0];
    return new File([r._bin.subarray(f.offset, f.offset + f.size)], f.name, { type: 'application/pdf' });
  }
  /** pošle doklad e-mailem na adresu účtu (Edge Function poslat-doklad) */
  async function poslatDoklad(id) {
    if (!user || !be || !st.ready) throw new Error('Nejste přihlášeni nebo server není dostupný.');
    if (!be.poslatDoklad) throw new Error('Posílání e-mailem tu není – PDF si stáhněte.');
    const f = await dokladPdf(id);
    const u8 = new Uint8Array(await f.arrayBuffer()); let bin = '';
    for (let i = 0; i < u8.length; i += 0x8000) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
    try { return await be.poslatDoklad(id, btoa(bin)); }
    catch (e) {
      const m = (e && e.message) || '';
      if (/nenastaveno/.test(m)) throw new Error('Posílání e-mailem zatím není na serveru nastavené – PDF si stáhněte.');
      if (/bez_emailu/.test(m)) throw new Error('Účet nemá e-mail – PDF si stáhněte nebo pošlete přes Sdílet.');
      if (classify(e).net) throw new Error('Bez spojení se serverem – zkontrolujte internet.');
      throw new Error('E-mail se nepodařilo poslat: ' + m);
    }
  }
  /** nepovinné fakturační údaje odběratele (platí pro doklady vystavené potom) */
  async function nastavFakturacni(udaje) {
    if (!user || !be || !st.ready) throw new Error('Nejste přihlášeni nebo server není dostupný.');
    try { const v = await be.rpc('nastav_fakturacni_udaje', { udaje }); await refreshAccess(); return v; }
    catch (e) {
      const m = (e && e.message) || '';
      if (/ico_neplatne/.test(m)) throw new Error('IČO má mít 8 číslic.');
      if (/dic_neplatne/.test(m)) throw new Error('DIČ má tvar CZ a číslice.');
      throw e;
    }
  }
  async function zrusitPlatbu(id) { if (!st.spravce) throw new Error('Jen pro správce.'); return be.rpc('platba_zrusit', { platba: id }); }

  /* ================================================================ fronta */
  let chain = Promise.resolve();
  let inflight = null;
  const serial = (fn) => (chain = chain.then(fn, fn));
  /** zápis 47: projekty, které mají ve frontě neodeslané zápisy (kromě operací) → stav „nahrává se“ / „čeká na připojení“ */
  const pidOf = (q) => q.projekt_id || (q.row && (q.row.projekt_id || (q.table === 'projekty' ? q.row.id : null))) || null;
  function setPending(items) {
    st.pending = items.length;
    st.uploadsPending = items.filter(q => q.kind === 'upload').length;
    st.pendingProjects = [...new Set(items.filter(q => q.table !== 'operace').map(pidOf).filter(Boolean))];
  }
  async function countPending() {
    try { setPending((await Store.queue.all()).filter(q => user && q.user === user.id)); } catch (e) { setPending([]); }
  }
  /** připojení / návrat do appky: čekání po síťové chybě zkrátit a nahrát hned */
  async function wake() {
    if (!user) return;
    const me = user.id;
    await serial(async () => {          // čtení i zápis uvnitř fronty – nesmí vrátit už odeslaný (smazaný) zápis
      try { for (const q of await Store.queue.all()) if (q.user === me && q.next && q.seq !== inflight && !q.auth) { q.next = 0; await Store.queue.put(q); } } catch (e) { /* nic */ }
    });
    kick(0);
  }
  /** je co ztratit zavřením appky? (online a neodeslané soubory / zápisy projektu) */
  function unsentWarning() { return !!(user && st.online && (st.uploading || st.uploadsPending || (st.pendingProjects || []).length)); }
  /** přidá zápis do fronty; se stejným `key` nahradí ještě neodeslaný starší zápis (zůstane na jeho místě) */
  function enqueue(item) {
    if (!user || st.pristup === false) return Promise.resolve(false);
    const it = { ...item, user: user.id, t: Date.now(), attempts: 0 };
    return serial(async () => {
      try {
        if (it.key) {
          const old = (await Store.queue.all()).find(q => q.key === it.key && q.user === it.user && q.seq !== inflight);
          if (old) { await Store.queue.put({ ...it, seq: old.seq }); return true; }
        }
        await Store.queue.add(it);
        await countPending(); emit();
        return true;
      } catch (e) { ErrLog.add('cloud – fronta', e); return false; }
    }).then((r) => { kick(); return r; });
  }

  let running = false, timer = null;
  function kick(delay = 200) {
    if (!st.ready || !user || st.pristup === false) return;
    clearTimeout(timer);
    timer = setTimeout(run, delay);
  }
  async function run() {
    if (running || !user || !st.ready) return;
    running = true; st.syncing = true; emit();
    try {
      for (;;) {
        if (!user) break;
        const items = (await Store.queue.all()).filter(q => q.user === user.id).sort((a, b) => a.seq - b.seq);
        setPending(items);
        if (!items.length) { st.lastSync = Date.now(); st.lastError = ''; break; }
        const it = items[0];
        if (it.next && it.next > Date.now()) { kick(it.next - Date.now()); break; }
        inflight = it.seq;
        try {
          await exec(it);
          await serial(() => Store.queue.del(it.seq));
          st.online = true; st.authExpired = false;
        } catch (e) {
          const c = classify(e);
          if (c.status === 401) {          // token se obnovuje / přihlášení vypršelo → zápis nikdy nezahazovat, počkat
            it.auth = (it.auth || 0) + 1;
            if (it.auth <= 2) { await serial(() => Store.queue.put(it)); continue; }
            // [spolehlivost] uživatel to musí vidět (čip „přihlásit znovu“) a v protokolu stačí jeden záznam
            if (!st.authExpired) ErrLog.add('cloud – přihlášení vypršelo', e, { kind: it.kind, table: it.table });
            st.authExpired = true;
            st.lastError = 'Přihlášení vypršelo – přihlaste se znovu, změny zatím počkají v telefonu';
            it.next = Date.now() + 30000;
            await serial(() => Store.queue.put(it));
            kick(30000);
            break;
          }
          if (c.status === 403 || /row-level security/i.test(c.message)) {   // přístup mezitím skončil? zápis nezahazovat
            if ((await refreshAccess()) === false) { it.next = Date.now() + 60000; await serial(() => Store.queue.put(it)); break; }
          }
          it.attempts++;
          st.lastError = c.message;
          if (!c.net && it.attempts >= 4) {                        // trvalá chyba (RLS, neplatná data) → zahodit se záznamem
            ErrLog.add('cloud – zápis zahozen', e, { kind: it.kind, table: it.table, path: it.path });
            await serial(() => Store.queue.del(it.seq));
            continue;
          }
          if (c.net && !navigator.onLine) st.online = false;
          it.next = Date.now() + Math.min(300000, 2000 * 2 ** Math.min(it.attempts, 8));
          await serial(() => Store.queue.put(it));
          if (it.attempts === 3) ErrLog.add('cloud – synchronizace', e, { kind: it.kind, table: it.table, attempts: it.attempts });
          kick(it.next - Date.now());
          break;
        } finally { inflight = null; st.uploading = null; }
        emit();
      }
    } finally { running = false; st.syncing = false; emit(); }
  }

  async function exec(it) {
    switch (it.kind) {
      case 'upsert': return be.upsert(it.table, it.row);
      case 'upload': {
        st.uploading = { path: it.path, name: it.label || it.path.split('/').pop(), loaded: 0, total: it.blob.size };
        emit();
        let lastEmit = 0;
        await be.upload(it.path, it.blob, (l, t) => {
          st.uploading = { ...st.uploading, loaded: l, total: t };
          if (Date.now() - lastEmit > 150 || l >= t) { lastEmit = Date.now(); emit(); }
        });
        if (it.table) await be.upsert(it.table, it.row);
        if (it.then) await be.upsert(it.then.table, it.then.row);       // zápis 47: např. list_cesta až po nahrání listu
        return;
      }
      case 'deleteProject': {
        const pid = it.projekt_id;
        const paths = new Set();
        for (const r of await be.select('projekty', { cols: 'list_cesta', eq: { id: pid } })) if (r.list_cesta) paths.add(r.list_cesta);
        for (const t of ['skeny', 'vysledky']) for (const r of await be.select(t, { cols: 'cesta', eq: { projekt_id: pid } })) if (r.cesta) paths.add(r.cesta);
        if (paths.size) await be.removeFiles([...paths]);
        return be.remove('projekty', { id: pid });
      }
      default: throw new CloudError('neznámý zápis ' + it.kind, 400);
    }
  }
  /** počká, než se fronta vyprázdní (nebo vyprší čas) */
  async function flush(timeoutMs = 60000) {
    const t0 = Date.now();
    kick(0);
    while (Date.now() - t0 < timeoutMs) {
      await countPending();
      if (!st.pending) return true;
      if (!running) kick(0);
      await new Promise(r => setTimeout(r, 250));
    }
    return false;
  }

  /* ================================================================ co se ukládá */
  const mine = (p) => !!(user && p && p.owner === user.id);
  const base = (pid) => `${user.id}/${pid}`;

  /** operace do časové osy (sken, čtení, oprava kóty, export, chyba…) */
  function op(typ, popis, parametry = {}, projektId = null) {
    if (!user) return Promise.resolve(false);
    return enqueue({ kind: 'upsert', table: 'operace', row: { id: newId(), projekt_id: projektId, kdy: nowIso(), typ, popis: String(popis || '').slice(0, 500), parametry: parametry || {}, zarizeni: device() } });
  }

  function projectRow(p) {
    return {
      id: p.id, nazev: p.name || '', vytvoreno: new Date(p.created || Date.now()).toISOString(), upraveno: new Date(p.updated || Date.now()).toISOString(),
      sheet: p.sheet || null, thumb: p.thumb || null, ai: p.ai || null, usage: p.usage || null, low_mem: !!p.lowMem,
      stav: { hasAi: !!p.ai, warnings: p.result ? p.result.warnings.length : null, reading: !!(p.read && p.read.parts && Object.keys(p.read.parts).length && !p.read.finished && !p.ai) },
      // zápis 47: list_cesta se tu NEPOSÍLÁ – zapíše ji až nahrání listu (jinak jiné zařízení vidí projekt dřív než list)
      cteni_id: p.cteniId || (p.read && p.read.id) || null,
    };
  }
  function readRow(p, extra = {}) {
    const r = p.read || {};
    const u = extra.usage || r.usage || null;
    return {
      id: extra.id || r.id, projekt_id: p.id, model: (r.cfg && r.cfg.model) || extra.model || null, rezim: (r.cfg && r.cfg.depth) || extra.rezim || null,
      cfg: r.cfg || null, sig: r.sig || null, casti: r.parts || {}, selhane: r.failed || {},
      usage: u, tokeny_vstup: u ? u.input || 0 : null, tokeny_vystup: u ? u.output || 0 : null, cena_usd: u && u.usd != null ? Math.round(u.usd * 10000) / 10000 : null,
      stav: extra.stav || (r.finished ? 'hotovo' : 'bezi'), zahajeno: new Date(r.started || Date.now()).toISOString(), upraveno: nowIso(),
      ...(extra.vysledek ? { vysledek: extra.vysledek, dokonceno: nowIso() } : {}),
    };
  }

  /** projekt uložen lokálně → do cloudu (řádek projektu, rozpracované čtení, srovnaný list jednou) */
  function saveProject(p) {
    if (!mine(p)) return;
    // řádek projektu první (skeny na něj odkazují cizím klíčem); se stejným klíčem se neodeslaný starší zápis jen nahradí
    enqueue({ kind: 'upsert', table: 'projekty', key: 'projekty:' + p.id, row: projectRow(p) });
    if (!p.cloudSheet && p.sheetPng) {
      /* zápis 47: list hned po naskenování (bez čtení). Pořadí ve frontě: soubor → řádek skeny → list_cesta v projektu,
         takže jiné zařízení dostane list_cesta, až když soubor v cloudu opravdu je. */
      const path = p.cloudSheet = `${base(p.id)}/list.png`;
      const sh = p.sheet || {};
      const int = (v) => (v == null ? null : Math.round(v));
      enqueue({ kind: 'upload', path, blob: p.sheetPng, label: 'srovnaný list', table: 'skeny',
        row: { id: p.id + '_list', projekt_id: p.id, druh: 'list', cesta: path, mime: 'image/png', velikost: p.sheetPng.size, sirka: int(sh.w), vyska: int(sh.h), dpi: sh.dpi || null, meta: { paper_mm: sh.paper_mm, source: sh.source } },
        then: { table: 'projekty', row: { id: p.id, list_cesta: path } } })
        .then((ok) => { if (!ok && p.cloudSheet === path) p.cloudSheet = null; });   // fronta zápis nepřijala → při dalším uložení znovu
    }
    if (p.read && p.read.id && p.read.cfg) enqueue({ kind: 'upsert', table: 'cteni', key: 'cteni:' + p.read.id, row: readRow(p) });
  }
  /** originální fotky / PDF / přehled a části detailního skenu */
  function saveOriginals(p, files) {
    if (!mine(p)) return;
    files.forEach((f, i) => {
      const ext = (f.file.name && /\.[\w]+$/.exec(f.file.name)) ? '' : ({ 'image/jpeg': '.jpg', 'image/png': '.png', 'application/pdf': '.pdf' }[f.file.type] || '');
      const path = `${base(p.id)}/orig/${String(i + 1).padStart(2, '0')}_${f.druh}_${safe(f.file.name || 'foto')}${ext}`;
      enqueue({ kind: 'upload', path, blob: f.file, label: f.druh === 'cast' ? `část ${f.meta && f.meta.n}` : 'originál', table: 'skeny',
        row: { id: `${p.id}_o${i + 1}`, projekt_id: p.id, druh: f.druh, cesta: path, mime: f.file.type || null, velikost: f.file.size, meta: { name: f.file.name || '', ...(f.meta || {}) } } });
    });
  }
  /** dokončené čtení (i testovací režim) */
  function saveRead(p, r, info = {}) {
    if (!mine(p)) return;
    if (info.test) {
      const id = newId(); p.cteniId = id;
      enqueue({ kind: 'upsert', table: 'cteni', row: { ...readRow({ ...p, read: null }, { id, model: 'test', rezim: 'test', usage: r.usage, stav: 'hotovo', vysledek: r.result }) } });
    } else if (p.read && p.read.id) {
      p.cteniId = p.read.id;
      enqueue({ kind: 'upsert', table: 'cteni', key: 'cteni:' + p.read.id, row: readRow(p, { vysledek: r.result, stav: r.failedKeys && r.failedKeys.length ? 'neuplne' : 'hotovo' }) });
    }
    saveProject(p);
  }
  function saveReadState(p, stav) {
    if (!mine(p) || !p.read || !p.read.id) return;
    enqueue({ kind: 'upsert', table: 'cteni', key: 'cteni:' + p.read.id, row: readRow(p, { stav }) });
  }
  /** rekonstrukce (model z kót) */
  function saveResult(p, res) {
    if (!mine(p) || !res) return;
    enqueue({ kind: 'upsert', table: 'vysledky', row: { id: newId(), projekt_id: p.id, druh: 'rekonstrukce', vytvoreno: nowIso(),
      data: { scale_den: res.scale_den, stats: res.stats, warnings: res.warnings, rooms: res.rooms, dims: res.dims } } });
  }
  /** export: DXF, vyčištěný sken PNG, protokol */
  function saveExport(p, ex) {
    if (!mine(p) || !ex) return;
    const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15);
    for (const [druh, f] of [['dxf', ex.dxf], ['png', ex.png], ['protokol', ex.txt]]) {
      if (!f) continue;                    // export bez obrázku skenu
      const path = `${base(p.id)}/export/${stamp}_${safe(f.name)}`;
      enqueue({ kind: 'upload', path, blob: f, label: f.name, table: 'vysledky',
        row: { id: `${p.id}_${stamp}_${druh}`, projekt_id: p.id, druh, cesta: path, velikost: f.size, vytvoreno: nowIso(), data: druh === 'dxf' ? ex.report || null : null } });
    }
  }
  /**
   * Velký export jako odkaz ke stažení: soubor se hned nahraje (mimo frontu – odkaz je potřeba teď)
   * a vrátí se podepsaný odkaz s expirací. Bucket je soukromý, bez odkazu se k souboru nikdo nedostane.
   */
  async function shareLink(p, file, days = 7, onProgress) {
    if (!user || !st.ready) throw new Error('Odkaz ke stažení potřebuje přihlášení k účtu (soubor se nahraje do cloudu).');
    if (!st.online) throw new Error('Odkaz ke stažení potřebuje připojení k internetu.');
    if (file.size > 50 * 1024 * 1024) throw new Error('Soubor je větší než 50 MB (limit úložiště). Zmenšete obrázek skenu.');
    const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15);
    const path = `${base(p.id)}/odkazy/${stamp}_${safe(file.name)}`;
    await be.upload(path, file, onProgress);
    const url = await be.signedUrl(path, Math.round(days * 86400), file.name);
    const expires = Date.now() + days * 86400000;
    op('odkaz', `odkaz ke stažení ${file.name} (${(file.size / 1e6).toFixed(1)} MB, platí ${days} dní)`, { cesta: path, velikost: file.size, platnost_dni: days }, p.id);
    return { url, path, expires };
  }
  function deleteProject(pid) {
    if (!user) return;
    serial(async () => {                 // neodeslané zápisy projektu zahodit (operace zůstávají)
      for (const q of await Store.queue.all()) {
        if (q.user !== user.id || q.seq === inflight || q.table === 'operace') continue;
        const rp = q.row && (q.row.projekt_id || (q.table === 'projekty' ? q.row.id : null));
        if (rp === pid) await Store.queue.del(q.seq);
      }
    });
    enqueue({ kind: 'deleteProject', projekt_id: pid, key: 'del:' + pid });
  }
  /** místní projekt (bez účtu) přidat do účtu */
  function adopt(p) {
    if (!user) return false;
    p.owner = user.id; p.cloudSheet = null;
    saveProject(p);
    if (p.ai) saveRead(p, { result: p.ai, usage: p.usage }, { test: !p.read });
    op('nahrani', 'místní projekt nahrán do účtu', { nazev: p.name }, p.id);
    return true;
  }

  /* ================================================================ čtení z cloudu */
  /** projekty účtu ze všech zařízení; zápis 47: list_ok = list v cloudu opravdu je (řádek skeny „<id>_list“ vzniká až po nahrání) */
  async function listProjects() {
    if (!user || !st.ready) return null;
    const rows = await be.select('projekty', { cols: 'id,nazev,vytvoreno,upraveno,thumb,stav,list_cesta', order: 'upraveno' });
    let have = null;
    try { have = new Set((await be.select('skeny', { cols: 'id,projekt_id', eq: { druh: 'list' } })).filter(s => s.id === s.projekt_id + '_list').map(s => s.projekt_id)); }
    catch (e) { have = null; }                      // bez seznamu skenů platí list_cesta jako dřív
    for (const r of rows) r.list_ok = !!r.list_cesta && (!have || have.has(r.id));
    return rows;
  }
  /**
   * zápis 47: vlastní projekt v tomto zařízení, jehož list v cloudu chybí (fronta ho dřív zahodila, plné úložiště, starší
   * verze appky), a nic k němu nečeká ve frontě → list nahrát znovu. Vrací true, když se projekt změnil (uložit do Store).
   * Projekt, který v cloudu vůbec není, se sám nenahrává (mohl být smazán na jiném zařízení) – to nabídne seznam.
   */
  function resync(p, row) {
    if (!mine(p) || !row || row.list_ok || !p.sheetPng || !p.sheetPng.size) return false;
    if ((st.pendingProjects || []).includes(p.id)) return false;
    p.cloudSheet = null;
    saveProject(p);                                  // řádek projektu (i data čtení) + list
    op('nahrani', 'list projektu chyběl v cloudu – nahrává se znovu', { nazev: p.name }, p.id);
    return true;
  }
  /** originální fotky / PDF projektu v cloudu (řádky skeny) – stáhnout jdou přes downloadFile(cesta) */
  async function originals(pid) {
    if (!user || !st.ready) return [];
    return (await be.select('skeny', { eq: { projekt_id: pid } })).filter(s => s.druh !== 'list');
  }
  async function downloadFile(path) {
    if (!be || !user) throw new Error('Cloud teď není dostupný.');
    return be.download(path);
  }
  /** projekt z cloudu → objekt projektu pro IndexedDB (stáhne srovnaný list a poslední čtení) */
  async function fetchProject(pid, onProgress) {
    if (!be || !user) throw new Error('Cloud teď není dostupný (offline) – otevřít jde jen projekty uložené v tomto zařízení.');
    const [row] = await be.select('projekty', { eq: { id: pid } });
    if (!row) throw new Error('Projekt v cloudu nenalezen.');
    const notYet = () => Object.assign(new Error('List výkresu se ještě nahrává ze zařízení, kde projekt vznikl. Otevřete appku na tom zařízení a nechte ji připojenou, dokud u projektu nebude „nahráno“.'), { notUploaded: true });
    if (!row.list_cesta) throw notYet();
    if (onProgress) onProgress('Stahuji list z cloudu…');
    let png;
    try { png = await be.download(row.list_cesta); }
    catch (e) { if (/not found/i.test(e.message || '') && !classify(e).net) throw notYet(); throw e; }
    let read = null;
    if (row.cteni_id) {
      const [c] = await be.select('cteni', { eq: { id: row.cteni_id } });
      if (c && c.cfg) read = { id: c.id, sig: c.sig, cfg: c.cfg, started: Date.parse(c.zahajeno), updated: Date.parse(c.upraveno), parts: c.casti || {}, failed: c.selhane || {}, finished: c.stav === 'hotovo' || c.stav === 'neuplne', usage: c.usage };
    }
    return {
      id: row.id, name: row.nazev, created: Date.parse(row.vytvoreno), updated: Date.parse(row.upraveno), sheet: row.sheet, thumb: row.thumb,
      ai: row.ai, usage: row.usage, lowMem: row.low_mem, result: null, read, cteniId: row.cteni_id,
      owner: user.id, cloudSheet: row.list_cesta, sheetPng: new Blob([png], { type: 'image/png' }),
    };
  }
  /* ================================================================ zápis 45: instalační soubor MCP (samostatný blok kvůli slučování) */
  /** podepsaný odkaz na plnou verzi NASTAVENI_AUTOCAD_MCP.md → {url} nebo {url: null, duvod: 'ucet'|'offline'|'pristup'|'sit'} */
  async function mcpSouborUrl() {
    if (!be || !user || !st.ready) return { url: null, duvod: 'ucet' };
    if (!navigator.onLine) return { url: null, duvod: 'offline' };
    if (!be.signedUrlSoukrome) return { url: null, duvod: 'pristup' };
    try { return { url: await be.signedUrlSoukrome('NASTAVENI_AUTOCAD_MCP.md', 600, 'NASTAVENI_AUTOCAD_MCP.md') }; }
    catch (e) { const c = classify(e); return { url: null, duvod: c.net ? 'sit' : 'pristup', chyba: c.message }; }
  }
  async function history(pid, limit = 200) {
    if (!user || !st.ready) return [];
    return be.select('operace', { eq: pid ? { projekt_id: pid } : {}, order: 'kdy', limit });
  }

  return {
    init, status, subscribe: (f) => { subs.add(f); return () => subs.delete(f); },
    register, login, logout, deleteAccount, normName, requestAccess, resendConfirm, isEmail,
    refreshAccess, zalozitPlatbu, cekajiciPlatby, potvrditPlatbu, zrusitPlatbu, doklady, dokladPdf, poslatDoklad, nastavFakturacni,
    op, saveProject, saveOriginals, saveRead, saveReadState, saveResult, saveExport, shareLink, deleteProject, adopt,
    listProjects, fetchProject, history, mcpSouborUrl, flush, kick: () => kick(0), newId,
    resync, originals, downloadFile, unsentWarning,
    get user() { return user; }, get configured() { return st.configured; }, get ready() { return st.ready; }, mine,
    _debug: { get be() { return be; }, classify, enqueue, run,
      setPoll(ms) { pollMs = ms; schedulePoll(); },
      /** testovací cloud: zaplatit přístup aktuálnímu účtu (pro testy, které platbu neřeší) */
      async odemknout() { if (!isFake) throw new Error('jen ?cloud=fake'); await be._odemknout(); return refreshAccess(); } },
  };
})();
