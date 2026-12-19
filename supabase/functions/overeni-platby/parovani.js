// Párování příchozích plateb s tabulkou `platby` (zápis 44). Čistý modul bez Deno/Supabase API:
// stejný kód běží v Edge Function (Deno) i v testu v prohlížeči (nastroje/test_overeni_platby.html).
//
// Vstup: transakce z Premium Accounts API České spořitelny (GET /my/accounts/{id}/transactions nebo notifikace),
// viz https://developers.erstegroup.com/docs/apis/bank.csas/bank.csas.v3%2Faccounts (schema AccountTransaction).

/** VS bez úvodních nul (banky VS doplňují nulami zleva, '0000000501' = '501'); '' když chybí */
export const normVs = (vs) => {
  const t = String(vs ?? '').replace(/\s+/g, '');
  if (!/^\d{1,10}$/.test(t)) return '';
  return t.replace(/^0+(?=\d)/, '');
};

/** částka v haléřích (celé číslo) – porovnání bez chyb plovoucí čárky */
export const halere = (x) => Math.round(Number(x) * 100);

/** VS z různých míst transakce ČS: structured reference ["VS:501", …] (i vnořené pole), endToEndIdentification
    "VS0250117002/SS…/KS…", případně text "VS: 123" / "VS 123" v poznámkách */
export function vsZTransakce(tx) {
  const det = tx?.entryDetails?.transactionDetails ?? {};
  const ref = det?.remittanceInformation?.structured?.creditorReferenceInformation?.reference;
  const ploche = Array.isArray(ref) ? ref.flat(3) : [];
  for (const r of ploche) {
    const m = String(r).match(/^\s*VS\s*[:=]?\s*(\d{1,10})\s*$/i);
    if (m) return normVs(m[1]);
  }
  const e2e = String(det?.references?.endToEndIdentification ?? '');
  const m2 = e2e.match(/(?:^|\/)VS[:]?(\d{1,10})(?:\/|$)/i);
  if (m2) return normVs(m2[1]);
  return '';
}

/** 10místné číslo ve zprávě pro příjemce – plátce někdy napíše VS do zprávy místo do pole VS */
export function vsZeZpravy(text) {
  const m = String(text ?? '').match(/(?:^|\D)(\d{10})(?!\d)/);
  return m ? normVs(m[1]) : '';
}

/** transakce ČS → jednotný tvar; null když to není příchozí zaúčtovaná platba */
export function zTransakceCs(tx) {
  if (!tx || typeof tx !== 'object') return null;
  const det = tx?.entryDetails?.transactionDetails ?? {};
  const zprava = [det?.remittanceInformation?.unstructured, det?.additionalRemittanceInformation]
    .filter((s) => s && String(s).trim()).join(' | ');
  const ucetPlatce = det?.relatedParties?.debtorAccount?.identification;
  return {
    bankovni_id: tx.entryReference ? 'cs:' + String(tx.entryReference) : '',
    prichozi: tx.creditDebitIndicator === 'CRDT',
    zauctovano: tx.status === 'BOOK',
    castka: Math.abs(Number(tx?.amount?.value)),
    mena: String(tx?.amount?.currency ?? '').toUpperCase(),
    vs: vsZTransakce(tx),
    vs_ze_zpravy: vsZeZpravy(zprava),
    datum: tx?.bookingDate?.date ?? tx?.valueDate?.date ?? '',
    platce: det?.relatedParties?.debtor?.name ?? '',
    ucet_platce: ucetPlatce?.other?.identification ?? ucetPlatce?.iban ?? '',
    zprava,
  };
}

/**
 * Rozhodne, co s každou transakcí udělat. Nic nezapisuje.
 * @param {object[]} transakce  jednotný tvar ze zTransakceCs (nebo null – ignoruje se)
 * @param {object[]} platby     řádky z `platby` pro VS, které se v transakcích vyskytly: {id, vs, castka, mena, stav, zdroj_overeni, bankovni_id}
 * @param {Iterable<string>} zpracovane  bankovni_id, která už jsou v `platby` nebo v `platby_kontrola`
 * @param {{cena?: number, klicovaSlova?: RegExp}} nast  cena registrace (kvůli platbám bez VS) a slova ve zprávě,
 *        podle kterých se pozná platba pro appku; ostatní příchozí platby na osobní účet se ignorují
 * @returns {{akce: 'zaplaceno'|'kontrola'|'ignorovat'|'duplicitni', duvod: string, platba_id: string|null, t: object}[]}
 */
export function vyhodnot(transakce, platby, zpracovane = [], nast = {}) {
  const cena = halere(nast.cena ?? 500);
  const klic = nast.klicovaSlova ?? /v[yý]kres|registrac/i;
  const hotovo = new Set(zpracovane);
  const podleVs = new Map();
  for (const p of platby) podleVs.set(normVs(p.vs), { ...p });
  const vysl = [];
  for (const t of transakce) {
    if (!t || !t.prichozi || !t.zauctovano) { vysl.push({ akce: 'ignorovat', duvod: 'neni_prichozi', platba_id: null, t }); continue; }
    if (!t.bankovni_id) { vysl.push({ akce: 'kontrola', duvod: 'chybi_bankovni_id', platba_id: null, t }); continue; }
    if (hotovo.has(t.bankovni_id)) { vysl.push({ akce: 'duplicitni', duvod: 'uz_zpracovano', platba_id: null, t }); continue; }
    hotovo.add(t.bankovni_id);                 // stejná transakce dvakrát v jedné dávce se započte jen jednou

    let vs = t.vs, zdrojVs = 'vs';
    if (!podleVs.has(vs) && t.vs_ze_zpravy && podleVs.has(t.vs_ze_zpravy)) { vs = t.vs_ze_zpravy; zdrojVs = 'zprava'; }
    const p = podleVs.get(vs);
    if (!p) {
      // cizí příchozí platba na osobní účet (výplata, vrácení…) se nehlásí; ke kontrole jen to, co vypadá jako registrace
      const vypadaJakoNase = halere(t.castka) === cena || klic.test(t.zprava || '');
      if (!vypadaJakoNase) { vysl.push({ akce: 'ignorovat', duvod: t.vs ? 'cizi_vs' : 'bez_vs', platba_id: null, t }); continue; }
      vysl.push({ akce: 'kontrola', duvod: t.vs ? 'neznamy_vs' : 'chybi_vs', platba_id: null, t });
      continue;
    }
    if (t.mena !== String(p.mena || 'CZK').toUpperCase()) { vysl.push({ akce: 'kontrola', duvod: 'jina_mena', platba_id: p.id, t }); continue; }
    if (p.stav === 'zruseno') { vysl.push({ akce: 'kontrola', duvod: 'platba_zrusena', platba_id: p.id, t }); continue; }
    if (p.stav === 'zaplaceno') {
      // ručně potvrzená platba bez bankovního id = nejspíš tytéž peníze, jen dřív potvrzené správcem
      const duvod = p.zdroj_overeni === 'rucne' && !p.bankovni_id ? 'uz_potvrzeno_rucne' : 'zaplaceno_dvakrat';
      vysl.push({ akce: 'kontrola', duvod, platba_id: p.id, t }); continue;
    }
    if (p.stav !== 'ceka') { vysl.push({ akce: 'kontrola', duvod: 'neznamy_stav', platba_id: p.id, t }); continue; }

    const rozdil = halere(t.castka) - halere(p.castka);
    if (rozdil < 0) { vysl.push({ akce: 'kontrola', duvod: 'nedoplatek', platba_id: p.id, t }); continue; }
    // zaplaceno (i při přeplatku – přístup se dá, rozdíl se vrátí ručně); VS jen ze zprávy se taky nahlásí
    const duvod = rozdil > 0 ? 'preplatek' : (zdrojVs === 'zprava' ? 'vs_ve_zprave' : '');
    vysl.push({ akce: 'zaplaceno', duvod, platba_id: p.id, t });
    p.stav = 'zaplaceno';                      // další platba se stejným VS v téže dávce = dvakrát
    p.bankovni_id = t.bankovni_id;
  }
  return vysl;
}

/** VS, které je potřeba načíst z `platby` (z pole VS i z 10místných čísel ve zprávě) */
export function hledaneVs(transakce) {
  const s = new Set();
  for (const t of transakce) if (t && t.prichozi) { if (t.vs) s.add(t.vs); if (t.vs_ze_zpravy) s.add(t.vs_ze_zpravy); }
  return [...s];
}

/** všechny podoby VS, jak může být uložen v `platby.vs` (10 číslic s nulami zleva i bez nich) */
export function podobyVs(vs) {
  const n = normVs(vs);
  return n ? [...new Set([n, n.padStart(10, '0')])] : [];
}

/** dekódování části JWT (base64url → JSON) */
export function b64urlNaBajty(s) {
  const b = String(s).replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b + '='.repeat((4 - (b.length % 4)) % 4));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

/**
 * Ověří hlavičku `fingerprint` z notifikace ČS: JWT podepsaný RS512 klíčem z JWKS
 * (GET …/accounts/.well-known/jwks). Vrátí tělo notifikace (transakci) z podepsaného payloadu.
 * @param {string} jwt  hodnota hlavičky fingerprint
 * @param {{keys: object[]}} jwks
 * @param {{ted?: number, maxStariS?: number}} o  ČS posílá při výpadku notifikace zpětně až 4 h staré → výchozí okno 5 h
 */
export async function overFingerprint(jwt, jwks, o = {}) {
  const casti = String(jwt ?? '').split('.');
  if (casti.length !== 3) throw new Error('fingerprint: není JWT');
  const hlav = JSON.parse(new TextDecoder().decode(b64urlNaBajty(casti[0])));
  if (hlav.alg !== 'RS512') throw new Error('fingerprint: nečekaný algoritmus ' + hlav.alg);
  const klice = (jwks?.keys ?? []).filter((k) => k.kty === 'RSA' && k.n && k.e && (!k.use || k.use === 'sig') && (!hlav.kid || !k.kid || k.kid === hlav.kid));
  if (!klice.length) throw new Error('fingerprint: v JWKS chybí klíč RSA');
  const data = new TextEncoder().encode(casti[0] + '.' + casti[1]);
  const podpis = b64urlNaBajty(casti[2]);
  let platny = false;
  for (const k of klice) {
    const key = await crypto.subtle.importKey('jwk', { kty: 'RSA', n: k.n, e: k.e, alg: 'RS512', ext: true },
      { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-512' }, false, ['verify']);
    if (await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, podpis, data)) { platny = true; break; }
  }
  if (!platny) throw new Error('fingerprint: neplatný podpis');
  const payload = JSON.parse(new TextDecoder().decode(b64urlNaBajty(casti[1])));
  const ted = o.ted ?? Date.now() / 1000, max = o.maxStariS ?? 5 * 3600;
  const ts = Number(payload.timestamp);
  if (!Number.isFinite(ts) || ts > ted + 300 || ted - ts > max) throw new Error('fingerprint: starý nebo budoucí timestamp');
  const telo = payload.notificationBody ?? {};
  // dokumentace ukazuje dva tvary: {accountId, notificationId, transaction:{…}} i rovnou transakci
  const transakce = telo.transaction ?? (telo.entryReference ? telo : null);
  if (!transakce) throw new Error('fingerprint: payload bez transakce');
  return { transakce, accountId: telo.accountId ?? '', nonce: String(payload.nonce ?? ''), timestamp: ts };
}
