/* Test registrace s platbou a zámku appky (zápis 43) v aplikaci s testovacím cloudem (?cloud=fake) – bez Supabase.
   Ověřuje: registraci e-mailem s potvrzením, zámek nezaplaceného účtu v UI i v „RLS“ falešného backendu (data, Storage,
   platby jen ke čtení), založení platby (VS 10 číslic, stejný VS napodruhé), automatické odemčení po přepnutí platby
   na zaplaceno, ochranu proti dvojímu započtení (bankovni_id), ruční potvrzení správcem, platnost ve dnech a trvalý přístup.
   Spuštění v aplikaci otevřené s ?cloud=fake&fakedb=registrace (konzole; fakedb = oddělená testovací databáze):
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_registrace.js?' + Date.now() }))
   Výsledek: window.TEST_REGISTRACE = { running, pass, rows }. */
'use strict';
(async () => {
  const rows = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const $ = (id) => document.getElementById(id);
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  const until = async (f, ms = 10000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { try { if (await f()) return true; } catch (e) { /* zkusit znovu */ } await wait(100); } return false; };
  const throws = async (f, re) => { try { await f(); return false; } catch (e) { return re ? re.test(e.message) : true; } };
  window.TEST_REGISTRACE = { running: true, rows };
  const origConfirm = window.confirm;
  const be = () => Cloud._debug.be;
  const rnd = () => Math.random().toString(36).slice(2, 8);
  const locked = () => document.body.classList.contains('locked');
  const submitLogin = async (kdo, heslo, reg) => {
    if (reg && $('loginPass2Row').hidden) $('btnRegister').click();
    if (!reg && !$('loginPass2Row').hidden) $('btnRegister').click();
    $('loginName').value = kdo; $('loginPass').value = heslo; if (reg) $('loginPass2').value = heslo;
    $('loginForm').requestSubmit();
    await until(() => !$('btnLogin').disabled && !/Zakládám|Přihlašuji/.test($('loginMsg').textContent), 8000);
  };

  try {
    window.confirm = () => true;
    ok('0 testovací cloud a registrace zapnutá', Cloud.status().fake && Cloud.status().registrace && !$('btnRegister').hidden);
    if (Cloud.user) await Cloud.logout();
    Cloud._debug.setPoll(700);                       // místo ~20 s – jinak stejná logika automatické kontroly

    /* ---------- 1. registrace e-mailem s potvrzením ---------- */
    const emailA = `test.${rnd()}@example.com`, heslo = 'tajneheslo1';
    ok('1 zamčeno bez přihlášení', locked() && !$('acctOut').hidden);
    await submitLogin(emailA, 'kratke', true);
    ok('1 krátké heslo (< 8) odmítnuto', /aspoň 8/.test($('loginMsg').textContent) || $('loginPass').validity.tooShort || !Cloud.user, $('loginMsg').textContent);
    await submitLogin(emailA, heslo, true);
    ok('1 po registraci výzva k potvrzení e-mailu, nepřihlášen', /poslali e-mail/.test($('loginMsg').textContent) && !Cloud.user && !$('btnResend').hidden, $('loginMsg').textContent);
    await submitLogin(emailA, heslo, false);
    ok('1 přihlášení před potvrzením → česká hláška', /není potvrzený/.test($('loginMsg').textContent) && !Cloud.user, $('loginMsg').textContent);
    ok('1 duplicitní registrace odmítnuta', await throws(() => Cloud.register(emailA, heslo), /už existuje/));
    await be()._potvrdit(emailA);
    await submitLogin(emailA, heslo, false);
    ok('1 po potvrzení přihlášen', Cloud.user && Cloud.user.jmeno === emailA, Cloud.user && Cloud.user.jmeno);

    /* ---------- 2. zámek nezaplaceného účtu ---------- */
    ok('2 stav přístupu = false (čeká na platbu)', Cloud.status().pristup === false, JSON.stringify(Cloud.status().pristupInfo));
    ok('2 UI zamčené: karta platby, ostatní inert', locked() && !$('acctPay').hidden && $('acctIn').hidden && document.querySelector('.tabbar').inert && $('cloudChip').hidden);
    ok('2 cena z nastavení (500 Kč) na tlačítku', /500\s*Kč/.test($('btnPayStart').textContent), $('btnPayStart').textContent);
    const me = Cloud.user.id;
    ok('2 RLS: zápis projektu odmítnut', await throws(() => be().upsert('projekty', { id: 'test' + rnd(), nazev: 'x' }), /row-level security/));
    ok('2 RLS: čtení dat vrací nic', (await be().select('projekty')).length === 0 && (await be().select('operace')).length === 0);
    ok('2 RLS: nahrání do Storage odmítnuto', await throws(() => be().upload(`${me}/x/list.png`, new Blob(['x'], { type: 'image/png' })), /row-level security/));
    const pend0 = Cloud.status().pending;
    Cloud.op('test', 'zápis zamčeného účtu');
    await wait(300);
    ok('2 fronta zamčeného účtu nic nepřidá (zápis by RLS odmítla)', Cloud.status().pending === pend0, `čeká ${Cloud.status().pending}`);
    ok('2 platby: klient nesmí vložit ani změnit stav', await throws(() => be().upsert('platby', { id: crypto.randomUUID(), user_id: me, vs: '1234567890', castka: 1, stav: 'zaplaceno' }), /permission denied/)
      && await throws(() => be().upsert('profily', { user_id: me, trvaly_pristup: true }), /permission denied/));
    ok('2 ruční potvrzení jen pro správce', await throws(() => be().rpc('platba_potvrdit', { platba: crypto.randomUUID() }), /jen_spravce/)
      && await throws(() => Cloud.cekajiciPlatby(), /správce/));

    /* ---------- 3. založení platby ---------- */
    $('btnPayStart').click();
    await until(() => !$('payBox').hidden && /\d{10}/.test($('payBox').textContent), 8000);
    const vs = (/(?<!\d)([1-9]\d{9})(?!\d)/.exec($('payBox').textContent) || [])[1];
    ok('3 údaje k platbě: VS 10 číslic, 500 Kč, IBAN, zpráva', !!vs && /500\s*Kč/.test($('payBox').textContent) && /CZ32/.test($('payBox').textContent) && /Vykresy do CAD/.test($('payBox').textContent), vs);
    ok('3 bez js/platba_qr.js zástupný blok (nebo QR, pokud soubor už je)', window.PlatbaQR ? !!$('payQr').children.length : /QR kód tu zatím není/.test($('payQr').textContent));
    const again = await Cloud.zalozitPlatbu();
    ok('3 druhé založení vrátí stejnou čekající platbu (stejný VS)', again.vs === vs, again.vs);
    ok('3 stav platby „ceka“ a tlačítko kontroly', Cloud.status().platba && Cloud.status().platba.stav === 'ceka' && !$('btnPayCheck').hidden);
    $('btnPayCheck').click();
    await until(() => /nedorazila/.test($('payMsg').textContent), 4000);
    ok('3 „Zkontrolovat platbu“ před zaplacením', /nedorazila/.test($('payMsg').textContent), $('payMsg').textContent);

    /* ---------- 4. automatické odemčení po zaplacení ---------- */
    const bid = 'cs-' + rnd();
    const t0 = Date.now();
    await be()._zaplatit(vs, { bankovni_id: bid });    // = Edge Function overeni-platby (service role) našla platbu
    const unlocked = await until(() => !locked() && Cloud.status().pristup === true, 8000);
    ok('4 po přepnutí platby na zaplaceno se appka sama odemkne', unlocked, `${Date.now() - t0} ms (kontrola každých 0,7 s; v ostrém režimu ~20 s)`);
    ok('4 hláška „Platba přijata – appka je odemčená“', /Platba přijata/.test($('toast').textContent), $('toast').textContent);
    ok('4 v Účtu potvrzení platby s VS', new RegExp(vs).test($('acctPaid').textContent) && /natrvalo/.test($('acctPaid').textContent), $('acctPaid').textContent);
    const pid = 'reg' + rnd();
    await be().upsert('projekty', { id: pid, nazev: 'po zaplaceni' });
    ok('4 po zaplacení data jdou zapsat i přečíst', (await be().select('projekty', { eq: { id: pid } })).length === 1);
    ok('4 nahrání do Storage po zaplacení', !(await throws(() => be().upload(`${me}/${pid}/list.png`, new Blob(['x'], { type: 'image/png' })))));
    ok('4 dvojí započtení stejného pohybu z banky odmítnuto', await throws(() => be()._zaplatit(vs, { bankovni_id: bid })));
    ok('4 nová platba už nejde (přístup je zaplacený)', await throws(() => Cloud.zalozitPlatbu(), /už má zaplacený/));

    /* ---------- 5. ruční potvrzení správcem ---------- */
    await Cloud.logout();
    const emailB = `druhy.${rnd()}@example.com`;
    await Cloud.register(emailB, heslo); await be()._potvrdit(emailB); await Cloud.login(emailB, heslo);
    const vsB = (await Cloud.zalozitPlatbu()).vs;
    ok('5 druhý účet zamčený s čekající platbou', Cloud.status().pristup === false && /^\d{10}$/.test(vsB) && vsB !== vs, vsB);
    await Cloud.logout();
    await Cloud.login(emailA, heslo);
    await be()._spravce(true);
    await Cloud.refreshAccess();
    ok('5 správce vidí sekci správy plateb', Cloud.status().spravce && !$('adminBox').hidden);
    $('adminBox').open = true; $('btnAdminLoad').click();
    await until(() => $('adminList').querySelector('[data-pay]'), 4000);
    const li = [...$('adminList').querySelectorAll('li')].find(l => l.textContent.includes(vsB));
    ok('5 čekající platba druhého účtu v seznamu (VS, e-mail)', li && li.textContent.includes(emailB));
    if (li) li.querySelector('[data-pay]').click();
    await until(() => !$('adminList').textContent.includes(vsB), 4000);
    ok('5 „Potvrdit platbu“ ji odebere ze seznamu', !$('adminList').textContent.includes(vsB));
    const tB = (await be()._tables()).platby.find(p => p.vs === vsB);
    ok('5 platba zaplacena ručně, zapsán správce', tB.stav === 'zaplaceno' && tB.zdroj_overeni === 'rucne' && tB.potvrdil === me && !!tB.zaplaceno_at);
    await Cloud.logout();
    await Cloud.login(emailB, heslo);
    ok('5 druhý účet po ručním potvrzení odemčený', Cloud.status().pristup === true && !locked());

    /* ---------- 6. platnost ve dnech (roční varianta) a trvalý přístup ---------- */
    await be()._nastavit({ platnost_dni: 365 });
    await Cloud.refreshAccess();
    ok('6 platnost 365 dní: přístup trvá, v Účtu „platí do“', Cloud.status().pristup === true && /platí do/.test($('acctPaid').textContent), $('acctPaid').textContent);
    await be()._upravPlatbu(vsB, { zaplaceno_at: new Date(Date.now() - 400 * 864e5).toISOString() });   // zaplaceno před 400 dny
    await Cloud.refreshAccess();
    ok('6 po roce bez nové platby zamčeno (data i UI)', Cloud.status().pristup === false && locked() && (await be().select('projekty')).length === 0);
    ok('6 obnova: jde založit novou platbu', /^\d{10}$/.test((await Cloud.zalozitPlatbu()).vs));
    await be()._nastavit({ platnost_dni: null });
    await Cloud.refreshAccess();
    ok('6 zpět na jednorázovou platbu → zase odemčeno', Cloud.status().pristup === true);
    await Cloud.logout();
    const jm = 'stary' + rnd();
    await Cloud.register(jm, 'heslo123');            // účet jménem (jako starý společný účet)
    ok('6 účet bez platby zamčený', Cloud.status().pristup === false);
    await be()._trvaly(true); await Cloud.refreshAccess();
    ok('6 trvalý přístup (stávající účty) odemyká bez platby', Cloud.status().pristup === true && !locked() && /trvalý/.test($('acctPaid').textContent));
    await Cloud.logout();
    ok('7 po odhlášení zase zamčeno', locked() && !$('acctOut').hidden);
  } catch (e) {
    ok('test doběhl bez výjimky', false, e.stack || e.message);
  } finally {
    window.confirm = origConfirm;
    try { Cloud._debug.setPoll(20000); await Cloud._debug.be._nastavit({ platnost_dni: null }); } catch (e) { /* nic */ }
    window.TEST_REGISTRACE = { ...window.TEST_REGISTRACE, running: false, pass: rows.every(r => r[1]), rows };
    console.log('TEST REGISTRACE A PLATBY:', window.TEST_REGISTRACE.pass ? 'VŠE PROŠLO' : 'SELHALO', `${rows.filter(r => r[1]).length}/${rows.length}`);
  }
})();
