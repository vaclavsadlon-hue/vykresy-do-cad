/* cloud.js – účty a ukládání skenů a operací do cloudu (Supabase: Auth + Postgres + Storage)
 *
 * - Přihlášení jménem: jméno se převede na interní e-mail <jmeno>@<emailDomain> (potvrzování e-mailu je vypnuté).
 * - Každý zápis jde přes trvalou frontu v IndexedDB (Store.queue) → appka funguje offline a po připojení
 *   se vše dopíše. Zápisy jsou idempotentní (upsert podle klíče z klienta), opakované pokusy nevadí.
 * - Velké soubory se nahrávají přes XHR s průběhem a opakováním (exponenciální čekání).
 * - Appka jde používat jen po přihlášení (jeden společný účet, registrace je v Supabase vypnutá).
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
  const st = { inited: false, expired: '', configured: false, ready: false, online: navigator.onLine, pending: 0, uploading: null, lastError: '', lastSync: 0, syncing: false };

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
  const nameOf = (u) => (u && ((u.user_metadata && u.user_metadata.jmeno) || (u.email || '').split('@')[0])) || '';

  function device() {
    let id = localStorage.getItem('vykresy.device');
    if (!id) { id = Math.random().toString(36).slice(2, 10); try { localStorage.setItem('vykresy.device', id); } catch (e) { /* nic */ } }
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
      auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: false, storageKey: AUTH_KEY },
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
      async signUp(email, password, meta) {
        const r = await sb.auth.signUp({ email, password, options: { data: meta } });
        if (r.error) throw new CloudError(r.error.message, r.error.status);
        if (!r.data.session) throw new CloudError('Účet je založený, ale čeká na potvrzení e-mailu – v Supabase musí být vypnuté „Confirm email“.', 400);
        return r.data.user;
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
    const DBN = 'vykresy-fakecloud';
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
    const SKEY = 'vykresy.fakesession';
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
    return {
      kind: 'fake', F,
      async session() { const s = cur(); return s ? { id: s.id, email: s.email, user_metadata: { jmeno: s.jmeno } } : null; },
      onAuth(fn) { authFns.push(fn); },
      /** test: server zneplatnil přihlášení (jako SIGNED_OUT ze Supabase po neplatném refresh tokenu) */
      _expire() { localStorage.removeItem(SKEY); for (const f of authFns) f('SIGNED_OUT', null); },
      async signUp(email, password, meta) {
        await gate();
        const users = (await kget('users')) || [];
        if (users.find(u => u.email === email)) throw new CloudError('User already registered', 422);
        if (String(password).length < 6) throw new CloudError('Password should be at least 6 characters.', 422);
        const u = { id: crypto.randomUUID(), email, pw: password, jmeno: meta.jmeno };
        users.push(u); await kput('users', users);
        const t = await tables(); (t.profily = t.profily || []).push({ user_id: u.id, jmeno: u.jmeno, vytvoreno: nowIso() }); await kput('tables', t);
        localStorage.setItem(SKEY, JSON.stringify(u));
        return { id: u.id, email, user_metadata: meta };
      },
      async signIn(email, password) {
        await gate();
        const u = ((await kget('users')) || []).find(x => x.email === email && x.pw === password);
        if (!u) throw new CloudError('Invalid login credentials', 400);
        localStorage.setItem(SKEY, JSON.stringify(u));
        return { id: u.id, email, user_metadata: { jmeno: u.jmeno } };
      },
      async signOut() { localStorage.removeItem(SKEY); },
      async upsert(table, rows) {
        await gate(); const me = uid();
        const t = await tables(); const arr = t[table] = t[table] || [];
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
        let a = ((await tables())[table] || []).filter(r => r.user_id === me);          // RLS
        for (const [k, v] of Object.entries(q.eq || {})) a = a.filter(r => r[k] === v);
        if (q.order) a.sort((x, y) => (x[q.order] > y[q.order] ? 1 : -1) * (q.asc ? 1 : -1));
        if (q.limit) a = a.slice(0, q.limit);
        return JSON.parse(JSON.stringify(a));
      },
      async remove(table, eq) {
        await gate(); const me = uid();
        const t = await tables();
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
      async rpc(name) {
        await gate(); const me = uid();
        if (name !== 'smazat_muj_ucet') throw new CloudError('unknown rpc', 404);
        const t = await tables(); for (const k of Object.keys(t)) t[k] = t[k].filter(r => r.user_id !== me); await kput('tables', t);
        await kput('users', ((await kget('users')) || []).filter(u => u.id !== me));
        localStorage.removeItem(SKEY);
      },
      async upload(path, blob, onProgress) {
        const me = uid();
        if (path.split('/')[0] !== me) throw new CloudError('new row violates row-level security policy', 403);
        for (let i = 1; i <= 4; i++) { await gate(); if (onProgress) onProgress(blob.size * i / 4, blob.size); await new Promise(r => setTimeout(r, 30)); }
        await kput('file:' + path, blob);
      },
      async download(path) {
        await gate(); const me = uid();
        if (path.split('/')[0] !== me) throw new CloudError('Object not found', 400);
        const b = await kget('file:' + path); if (!b) throw new CloudError('Object not found', 404); return b;
      },
      async signedUrl(path) {
        await gate(); const me = uid();
        if (path.split('/')[0] !== me) throw new CloudError('Object not found', 400);
        const b = await kget('file:' + path); if (!b) throw new CloudError('Object not found', 404);
        return URL.createObjectURL(b);                     // testovací režim: místní odkaz místo podepsané URL
      },
      /** zápis 45: soukromý bucket „soukrome“ se zástupným ma_pristup (F.maPristup true/false, jinak zaplacený řádek v platby) */
      async signedUrlSoukrome(path) {
        await gate(); const me = uid();
        const maPristup = typeof F.maPristup === 'boolean' ? F.maPristup
          : ((await tables()).platby || []).some(r => r.user_id === me && (r.zaplaceno === true || ['zaplaceno', 'potvrzeno'].includes(r.stav)));
        if (!maPristup) throw new CloudError('Object not found', 400);          // jako Storage: RLS soubor skryje
        const b = await kget('soukrome:' + path); if (!b) throw new CloudError('Object not found', 404);
        return URL.createObjectURL(b);
      },
      /** test: správce nahrál soubor do „soukrome“ (v ostrém provozu nastroje/nahraj_mcp_soubor.py) */
      async _putSoukrome(path, blob) { await kput('soukrome:' + path, blob); },
      async removeFiles(paths) { await gate(); const me = uid(); for (const p of paths) if (p.split('/')[0] === me) await kdel('file:' + p); },
      async _files() { const d = await db(); return new Promise(res => { const r = d.transaction('kv').objectStore('kv').getAllKeys(); r.onsuccess = () => res(r.result.filter(k => String(k).startsWith('file:'))); }); },
      async _tables() { return tables(); },
    };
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
        if (su) user = { id: su.id, jmeno: nameOf(su) };
        throw new Error('Knihovna Supabase se nenačetla (offline při prvním spuštění?)');
      }
      const u = await be.session();
      user = u ? { id: u.id, jmeno: nameOf(u) } : null;
      be.onAuth((ev, u2) => {
        if (ev === 'SIGNED_OUT') {
          if (user && !loggingOut) st.expired = user.jmeno || 'účet';   // zneplatněno serverem → znovu přihlásit
          user = null; emit();
        } else if (u2 && (!user || user.id !== u2.id)) { user = { id: u2.id, jmeno: nameOf(u2) }; st.expired = ''; emit(); kick(); }
      });
      st.ready = true;
    } catch (e) { st.lastError = e.message; ErrLog.add('cloud – start', e); }
    st.inited = true;
    window.addEventListener('online', () => { st.online = true; emit(); kick(0); });
    window.addEventListener('offline', () => { st.online = false; emit(); });
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') kick(0); });
    await countPending();
    emit();
    kick(0);
    return status();
  }

  function authMessage(e) {
    const m = (e && e.message) || String(e);
    if (/already registered|already exists|duplicate/i.test(m)) return 'Toto jméno už je obsazené – zvolte jiné, nebo se přihlaste.';
    if (/invalid login|invalid credentials/i.test(m)) return 'Špatné jméno nebo heslo.';
    if (/at least|password.*short|weak/i.test(m)) return 'Heslo je příliš krátké nebo slabé (aspoň 6 znaků).';
    if (/email.*invalid|invalid.*email/i.test(m)) return 'Server odmítl interní adresu účtu – je potřeba změnit emailDomain v js/config.js.';
    if (/rate limit|too many/i.test(m)) return 'Příliš mnoho pokusů – počkejte chvíli a zkuste to znovu.';
    if (classify(e).net) return 'Bez spojení se serverem – zkontrolujte internet.';
    return m;
  }
  async function register(jmeno, heslo) {
    if (!isFake) throw new Error('Registrace je vypnutá – appka má jen jeden společný účet.');
    if (!st.ready) throw new Error('Cloud není dostupný.');
    const n = normName(jmeno);
    if (!n) throw new Error('Jméno: 3–32 znaků, písmena bez diakritiky, číslice, tečka, pomlčka nebo podtržítko.');
    try { const u = await be.signUp(emailOf(n), heslo, { jmeno: n }); user = { id: u.id, jmeno: n }; }
    catch (e) { throw new Error(authMessage(e)); }
    emit(); op('ucet', 'registrace účtu', { jmeno: n }); kick(0);
    return user;
  }
  async function login(jmeno, heslo) {
    if (!st.ready) throw new Error('Cloud není dostupný.');
    const n = normName(jmeno);
    if (!n) throw new Error('Neplatné jméno.');
    try { const u = await be.signIn(emailOf(n), heslo); user = { id: u.id, jmeno: nameOf(u) || n }; st.expired = ''; }
    catch (e) { throw new Error(authMessage(e)); }
    st.authExpired = false;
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
    user = null; st.expired = ''; await countPending(); emit();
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
    user = null; await countPending(); emit();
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

  /* ================================================================ fronta */
  let chain = Promise.resolve();
  let inflight = null;
  const serial = (fn) => (chain = chain.then(fn, fn));
  async function countPending() {
    try { st.pending = (await Store.queue.all()).filter(q => user && q.user === user.id).length; } catch (e) { st.pending = 0; }
  }
  /** přidá zápis do fronty; se stejným `key` nahradí ještě neodeslaný starší zápis (zůstane na jeho místě) */
  function enqueue(item) {
    if (!user) return Promise.resolve(false);
    const it = { ...item, user: user.id, t: Date.now(), attempts: 0 };
    return serial(async () => {
      try {
        if (it.key) {
          const old = (await Store.queue.all()).find(q => q.key === it.key && q.user === it.user && q.seq !== inflight);
          if (old) { await Store.queue.put({ ...it, seq: old.seq }); return true; }
        }
        await Store.queue.add(it);
        st.pending++; emit();
        return true;
      } catch (e) { ErrLog.add('cloud – fronta', e); return false; }
    }).then((r) => { kick(); return r; });
  }

  let running = false, timer = null;
  function kick(delay = 200) {
    if (!st.ready || !user) return;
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
        st.pending = items.length;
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
      list_cesta: p.cloudSheet || null, cteni_id: p.cteniId || (p.read && p.read.id) || null,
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
    if (!p.cloudSheet && p.sheetPng) {
      p.cloudSheet = `${base(p.id)}/list.png`;
      const sh = p.sheet || {};
      enqueue({ kind: 'upsert', table: 'projekty', key: 'projekty:' + p.id, row: projectRow(p) });
      enqueue({ kind: 'upload', path: p.cloudSheet, blob: p.sheetPng, label: 'srovnaný list', table: 'skeny',
        row: { id: p.id + '_list', projekt_id: p.id, druh: 'list', cesta: p.cloudSheet, mime: 'image/png', velikost: p.sheetPng.size, sirka: sh.w || null, vyska: sh.h || null, dpi: sh.dpi || null, meta: { paper_mm: sh.paper_mm, source: sh.source } } });
    }
    enqueue({ kind: 'upsert', table: 'projekty', key: 'projekty:' + p.id, row: projectRow(p) });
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
  async function listProjects() {
    if (!user || !st.ready) return null;
    return be.select('projekty', { cols: 'id,nazev,vytvoreno,upraveno,thumb,stav,list_cesta', order: 'upraveno' });
  }
  /** projekt z cloudu → objekt projektu pro IndexedDB (stáhne srovnaný list a poslední čtení) */
  async function fetchProject(pid, onProgress) {
    if (!be || !user) throw new Error('Cloud teď není dostupný (offline) – otevřít jde jen projekty uložené v tomto zařízení.');
    const [row] = await be.select('projekty', { eq: { id: pid } });
    if (!row) throw new Error('Projekt v cloudu nenalezen.');
    if (!row.list_cesta) throw new Error('Projekt v cloudu ještě nemá nahraný list (nahrává se z jiného zařízení?).');
    if (onProgress) onProgress('Stahuji list z cloudu…');
    const png = await be.download(row.list_cesta);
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
    register, login, logout, deleteAccount, normName, requestAccess,
    op, saveProject, saveOriginals, saveRead, saveReadState, saveResult, saveExport, shareLink, deleteProject, adopt,
    listProjects, fetchProject, history, mcpSouborUrl, flush, kick: () => kick(0), newId,
    get user() { return user; }, get configured() { return st.configured; }, get ready() { return st.ready; }, mine,
    _debug: { get be() { return be; }, classify, enqueue, run },
  };
})();
