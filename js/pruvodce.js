/* pruvodce.js – průvodce prvním použitím: přihlášení → klíč Anthropic → jak vyfotit A3 → první fotka.
   Spustí se sám při prvním spuštění (dokud ho uživatel nedokončí nebo nepřeskočí), znovu ho otevře Nastavení → Nápověda.
   Pruvodce.open('foto') ukáže jen krok „Jak vyfotit A3“ (tlačítko na úvodní obrazovce). Stav: localStorage 'vykresy.pruvodce'. */
'use strict';

const Pruvodce = (() => {
  const $ = (id) => document.getElementById(id);
  const KEY = 'vykresy.pruvodce';            // 'hotovo' | 'preskoceno'
  const STEPS = ['vitej', 'ucet', 'klic', 'foto', 'prvni'];
  const TITLES = { vitej: 'Vítejte', ucet: 'Přihlášení', klic: 'Klíč pro čtení', foto: 'Jak vyfotit A3', prvni: 'První fotka' };
  let step = 0, single = false, waitLogin = false, lastFocus = null, unsub = null;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const seen = () => { try { return !!localStorage.getItem(KEY); } catch (e) { return true; } };
  const mark = (v) => { try { localStorage.setItem(KEY, v); } catch (e) { /* nic */ } };
  const cloudOk = () => typeof Cloud !== 'undefined';

  /* ilustrace: telefon rovnoběžně nad listem A3, celý list v záběru s okrajem, světlo z boku bez stínu */
  const ILU = `<svg class="wiz-ilu" viewBox="0 0 320 170" role="img" aria-label="Telefon držený rovně nad celým listem, všechny čtyři rohy v záběru">
    <defs><pattern id="wizGrid" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M8 0H0V8" fill="none" stroke="currentColor" stroke-opacity=".12" stroke-width="1"/></pattern></defs>
    <rect x="40" y="96" width="240" height="66" rx="6" fill="var(--c-surface-2)" stroke="var(--c-line-strong)"/>
    <path d="M70 150 L100 108 H220 L250 150 Z" fill="var(--c-surface)" stroke="var(--c-ink-2)" stroke-width="1.6"/>
    <path d="M70 150 L100 108 H220 L250 150 Z" fill="url(#wizGrid)"/>
    <path d="M118 140 h40 v-18 h24 M200 140 v-22" fill="none" stroke="var(--c-ink-2)" stroke-width="1.4" stroke-linecap="round"/>
    <g stroke="var(--c-accent)" stroke-width="2.4" fill="none" stroke-linecap="round">
      <path d="M78 146 v-7 M78 146 h8"/><path d="M242 146 v-7 M242 146 h-8"/><path d="M105 112 v6 M105 112 h7"/><path d="M215 112 v6 M215 112 h-7"/>
    </g>
    <path d="M128 66 L76 150 M192 66 L244 150" stroke="var(--c-accent)" stroke-opacity=".35" stroke-dasharray="4 4" stroke-width="1.4"/>
    <rect x="128" y="14" width="64" height="52" rx="9" fill="var(--c-brand-2)" stroke="var(--c-ink)" stroke-width="1.6"/>
    <circle cx="160" cy="40" r="11" fill="none" stroke="#fff" stroke-width="2"/><circle cx="160" cy="40" r="4" fill="#fff"/>
    <g stroke="var(--c-warn-strong)" stroke-width="2.2" stroke-linecap="round"><path d="M28 30 l12 10 M20 52 h15 M30 72 l11 -7"/></g>
    <circle cx="20" cy="30" r="7" fill="var(--c-warn-strong)"/>
    <text x="214" y="34" font-size="12" fill="var(--c-ink-2)" font-family="system-ui, sans-serif">rovně nad středem</text>
    <path d="M210 30 h-12" stroke="var(--c-ink-2)" stroke-width="1.2"/>
  </svg>`;

  const TIPS = [
    ['Celý list i s okrajem', 'Všechny 4 rohy musí být v záběru, kolem listu kousek stolu. Appka list sama ořízne a srovná.'],
    ['Telefon rovně nad středem', 'Držte ho rovnoběžně s listem, ne šikmo. Raději o kus výš než nakřivo.'],
    ['Rovnoměrné světlo bez stínu', 'Denní světlo z boku nebo strop. Bez blesku a bez stínu vlastní ruky či telefonu.'],
    ['List narovnaný', 'Přeložený nebo zvlněný výkres zatižte v rozích, ať neleží „do vlny“.'],
    ['Ostrá fotka', 'Klepněte na výkres pro zaostření, chvilku nedýchejte a fotku zkontrolujte – písmo musí jít přečíst.'],
  ];

  function shell() {
    let el = $('pruvodce');
    if (!el) { el = document.createElement('div'); el.id = 'pruvodce'; el.className = 'wiz'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-labelledby', 'wizTitle'); el.hidden = true; document.body.appendChild(el); }
    return el;
  }

  function body(id) {
    const s = typeof App !== 'undefined' ? App.settings : {};
    if (id === 'vitej') return `
      <p class="wiz-lead">Appka převede starý ručně kreslený výkres do čistého výkresu pro AutoCAD.</p>
      <ol class="wiz-flow">
        <li><span data-icon="camera"></span><div><b>Vyfotíte list</b><small>telefonem, stačí jedna fotka</small></div></li>
        <li><span data-icon="search"></span><div><b>Claude ho přečte</b><small>zdi, okna, kóty, texty, místnosti</small></div></li>
        <li><span data-icon="check-circle"></span><div><b>Zkontrolujete nejistá místa</b><small>appka nic nehádá, zeptá se</small></div></li>
        <li><span data-icon="share"></span><div><b>Pošlete si výkres</b><small>soubor DXF pro AutoCAD</small></div></li>
      </ol>
      <p class="small muted">Průvodce zabere asi 2 minuty. Kdykoli ho otevřete znovu v Nastavení → Nápověda.</p>`;
    if (id === 'ucet') {
      if (!cloudOk()) return '<p>Přihlášení není v této verzi potřeba.</p>';
      const st = Cloud.status();
      if (!st.inited) return '<p class="muted">Ověřuji přihlášení…</p>';
      if (!st.configured) return '<p class="bad">Cloud není nastavený – appku zatím nejde používat. Ozvěte se správci appky.</p>';
      if (st.user) return `<div class="wiz-ok" data-icon="check-circle"><div><b>Jste přihlášen(a) jako ${esc(st.user.jmeno)}</b><small>Projekty se ukládají do cloudu, otevřete je i v jiném zařízení.</small></div></div>`;
      return `<p class="wiz-lead">Appka je jen pro přihlášené. Každý sken, čtení i export se ukládá do vašeho účtu.</p>
        <p class="small muted">Nemáte účet? Na přihlašovací obrazovce je „Požádat o přístup“ – majitel appky se vám ozve.</p>
        <button class="btn primary wide" data-act="login" data-icon="user">Přihlásit se</button>
        <p class="small muted">Po přihlášení průvodce pokračuje sám.</p>`;
    }
    if (id === 'klic') {
      let est = '';
      try { est = App.popisOdhadu(AI.estimate({ w: 4961, h: 3508, dpi: 300 }, App.readCfg())); } catch (e) { /* bez odhadu */ }
      return `<p class="wiz-lead">Výkres čte umělá inteligence Claude od firmy Anthropic. K tomu je potřeba váš vlastní klíč – čtení se platí přímo Anthropicu podle velikosti výkresu.</p>
        ${est ? `<p class="wiz-price" data-icon="info"><span>List A3: <b>${esc(est)}</b>.</span></p>` : ''}
        <details class="wiz-how"${s.apiKey ? '' : ' open'}><summary>Jak klíč získat</summary>
          <ol>
            <li>Otevřete <a href="https://console.anthropic.com/settings/keys" target="_blank" rel="noopener">console.anthropic.com</a> a přihlaste se (nebo založte účet).</li>
            <li>V části <b>Billing</b> nabijte kredit, např. 5 $ (asi 115 Kč).</li>
            <li>V části <b>API keys</b> klepněte na <b>Create Key</b>, pojmenujte ho třeba „Výkresy“ a zkopírujte.</li>
            <li>Klíč vložte sem. Začíná „sk-ant-“.</li>
          </ol>
        </details>
        <label class="field">Klíč Anthropic
          <input id="wizKey" type="password" autocomplete="off" spellcheck="false" placeholder="sk-ant-…" value="${esc(s.apiKey || '')}">
        </label>
        <div class="row"><button class="btn" data-act="testkey" data-icon="check-circle">Ověřit klíč</button><span id="wizKeyInfo" class="small" role="status"></span></div>
        <p class="small muted">Klíč zůstává jen v tomto zařízení. Doplnit nebo změnit ho jde i později v Nastavení.</p>`;
    }
    if (id === 'foto') return `${ILU}
      <ol class="wiz-tips">${TIPS.map(([b, t]) => `<li><b>${b}</b><small>${t}</small></li>`).join('')}</ol>
      <p class="small muted">Velký list (A2, A1) nebo drobné písmo? Na úvodní obrazovce v „Další způsoby“ je <b>Detailní sken z více fotek</b>.</p>`;
    if (id === 'prvni') {
      const N = typeof Notification !== 'undefined' ? Notification.permission : 'none';
      return `<p class="wiz-lead">Hotovo, můžete začít. Vyfoťte první list – appka pak najde jeho okraje a vy jen potvrdíte rohy.</p>
        <label class="bigbtn hero wiz-shot" for="inPhoto" tabindex="0" data-act="shot"><span class="ico" data-icon="camera"></span><span class="txt"><b>Vyfotit první list</b><small>otevře se fotoaparát</small></span></label>
        <label class="check"><input id="wizNotify" type="checkbox" ${s.notify ? 'checked' : ''}> Upozornit, až bude výkres přečtený (čtení trvá několik minut)</label>
        ${N === 'denied' ? '<p class="small muted">Upozornění má prohlížeč zakázaná – po dočtení zazní aspoň zvuk a vibrace.</p>' : ''}`;
    }
    return '';
  }

  function render() {
    const el = shell(), id = single ? 'foto' : STEPS[step];
    const last = single || step === STEPS.length - 1;
    const dots = single ? '' : `<ol class="wiz-dots" aria-label="Krok ${step + 1} z ${STEPS.length}">${STEPS.map((s, i) => `<li class="${i < step ? 'done' : i === step ? 'on' : ''}" title="${TITLES[s]}"></li>`).join('')}</ol>`;
    const needLogin = id === 'ucet' && cloudOk() && Cloud.status().configured && !Cloud.user;
    const next = single ? 'Rozumím' : id === 'vitej' ? 'Začít' : id === 'klic' && !(App.settings.apiKey) ? 'Doplním později' : last ? 'Teď ne, jen se rozhlédnu' : 'Pokračovat';
    el.innerHTML = `<div class="wizbox">
      <div class="wiz-top">${dots}${single ? '<button class="btn wiz-x" data-act="close" data-icon="x" aria-label="Zavřít" title="Zavřít"></button>' : '<button class="linkbtn" data-act="skip">Přeskočit průvodce</button>'}</div>
      <h3 id="wizTitle">${TITLES[id]}</h3>
      <div class="wiz-body">${body(id)}</div>
      <div class="wiz-nav">
        ${!single && step > 0 ? '<button class="btn" data-act="back">Zpět</button>' : ''}
        ${needLogin ? '' : `<button class="btn ${last && !single ? '' : 'primary'}" data-act="${single ? 'close' : last ? 'finish' : 'next'}">${next}</button>`}
      </div></div>`;
    el.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', onAct));
    const key = $('wizKey');
    if (key) {
      key.addEventListener('change', () => saveKey(key.value));
      key.addEventListener('input', () => { const nb = el.querySelector('[data-act="next"]'); if (nb) nb.textContent = key.value.trim() ? 'Pokračovat' : 'Doplním později'; });
    }
    const nt = $('wizNotify');
    if (nt) nt.addEventListener('change', () => { App.settings.notify = nt.checked; App.saveSettings(); if (nt.checked) App.askNotify(); else App.renderNotify(); });
    const focus = el.querySelector('.wiz-nav .primary') || el.querySelector('h3');
    if (focus) { if (focus.tagName === 'H3') focus.tabIndex = -1; focus.focus({ preventScroll: true }); }
  }

  function saveKey(v) {
    App.settings.apiKey = String(v || '').trim(); App.saveSettings();
    const sk = $('setKey'); if (sk) sk.value = App.settings.apiKey;
  }

  async function onAct(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'next') { if ($('wizKey')) saveKey($('wizKey').value); step = Math.min(STEPS.length - 1, step + 1); render(); }
    else if (act === 'back') { step = Math.max(0, step - 1); render(); }
    else if (act === 'skip') { mark('preskoceno'); close(); }
    else if (act === 'close') close();
    else if (act === 'finish') { mark('hotovo'); close(); }
    else if (act === 'shot') { mark('hotovo'); setTimeout(close, 0); }        // label otevře fotoaparát (inPhoto), průvodce se zavře
    else if (act === 'login') {                                              // průvodce se schová, pod ním je přihlašovací obrazovka
      waitLogin = true; shell().hidden = true;
      if (typeof App !== 'undefined') App.show('account');
      const n = $('loginName'); if (n) n.focus();
    } else if (act === 'testkey') {
      const info = $('wizKeyInfo'); saveKey($('wizKey').value);
      if (!App.settings.apiKey) { info.textContent = 'Nejdřív klíč vložte.'; info.className = 'small bad'; return; }
      info.textContent = 'Ověřuji…'; info.className = 'small';
      const r = await AI.testKey(App.settings).catch(x => ({ ok: false, text: x.message }));
      info.textContent = r.text; info.className = 'small ' + (r.ok ? 'ok' : 'bad');
      const ki = $('keyInfo'); if (ki) { ki.textContent = r.text; ki.className = info.className; }
    }
  }

  function onKey(e) {
    const el = $('pruvodce');
    if (!el || el.hidden) return;
    if (e.key === 'Escape') { if (!single && !seen()) mark('preskoceno'); close(); }
    else if (e.key === 'Tab') {                                   // fokus zůstává v průvodci
      const f = [...el.querySelectorAll('button, [href], input, label[tabindex], summary')].filter(x => !x.disabled && x.offsetParent !== null);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  }

  /** otevřít průvodce: bez parametru od začátku, 'klic' od kroku klíče, 'foto' = jen jak vyfotit A3 */
  function open(what) {
    single = what === 'foto';
    step = what && STEPS.includes(what) ? STEPS.indexOf(what) : 0;
    waitLogin = false;
    lastFocus = document.activeElement;
    const el = shell(); el.hidden = false;
    el.classList.add('anim'); setTimeout(() => el.classList.remove('anim'), 450);
    document.body.classList.add('wiz-open');
    render();
  }
  function close() {
    const el = shell(); el.hidden = true; el.innerHTML = '';
    document.body.classList.remove('wiz-open');
    waitLogin = false;
    if (lastFocus && lastFocus.focus && document.contains(lastFocus)) lastFocus.focus({ preventScroll: true });
  }
  const isOpen = () => { const el = $('pruvodce'); return !!el && !el.hidden; };

  function init() {
    document.addEventListener('keydown', onKey);
    if (cloudOk() && !unsub) unsub = Cloud.subscribe((st) => {
      if (waitLogin && st.user) { waitLogin = false; step = STEPS.indexOf('klic'); shell().hidden = false; document.body.classList.add('wiz-open'); render(); }
      else if (isOpen() && !single && STEPS[step] === 'ucet') render();       // stav přihlášení se změnil
    });
    if (!seen()) open();
  }

  return { init, open, close, get isOpen() { return isOpen(); }, get seen() { return seen(); }, reset: () => { try { localStorage.removeItem(KEY); } catch (e) { /* nic */ } } };
})();
