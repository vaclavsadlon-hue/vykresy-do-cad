// Edge Function „overeni-platby“ (zápis 44): automatické ověření příchozí platby za registraci na účtu u České spořitelny.
//
// Zdroj dat: Premium Accounts API v3 České spořitelny (developers.erstegroup.com), které je pro účty fyzických
// osob zdarma (jinak 300 Kč/měsíc za účet). Dvě cesty, obě volají stejné párování (parovani.js):
//   1) WEBHOOK – ČS po každé nové transakci pošle POST na tuto funkci (notifikace založená přes
//      POST /my/accounts/{id}/notification). Hlavička `fingerprint` = JWT RS512, ověřuje se klíčem z JWKS banky.
//      Peníze jsou díky okamžitým platbám na účtu do pár sekund, notifikace přijde hned po zaúčtování.
//   2) KONTROLA (záloha) – pg_cron volá funkci s hlavičkou x-cron-secret; funkce načte transakce za poslední dny
//      přes GET /my/accounts/{id}/transactions (refresh token platí 180 dní) a dopáruje, co webhook nedoručil.
//
// Výsledek: `platby.stav='zaplaceno'`, `zaplaceno_at`, `zdroj_overeni='banka'`, `bankovni_id` (unikátní – proti
// dvojímu započtení). Přeplatek, nedoplatek, chybějící / neznámý VS, platba dvakrát, zrušená platba, jiná měna →
// řádek v `platby_kontrola` (tabulku zakládá registrační session, viz požadavek v zápisu 44) a e-mail správci.
//
// Nasazení s vypnutým ověřením JWT Supabase (volá ji banka a cron, ne uživatel):
//   supabase functions deploy overeni-platby --no-verify-jwt
//
// Tajná nastavení (Edge Functions → Secrets) – NIKDY ne do repa ani do appky:
//   CS_WEB_API_KEY      produkční API klíč aplikace z developers.erstegroup.com
//   CS_ACCOUNT_ID       id účtu z GET /my/accounts (hash, ne číslo účtu) – přijímají se jen notifikace k němu
//   CS_CLIENT_ID, CS_CLIENT_SECRET, CS_REFRESH_TOKEN   jen pro cestu 2 (kontrola); refresh token platí 180 dní
//   CRON_SECRET         náhodný řetězec, stejný jako v hlavičce x-cron-secret v pg_cron
//   CENA_KC             (volitelné) cena registrace, výchozí 500 – podle ní se pozná platba bez VS
//   OWNER_EMAIL, RESEND_API_KEY, MAIL_FROM   (volitelné) e-mail správci o platbách ke kontrole (jako zadost-o-pristup)
//   CS_API_BASE         (volitelné) výchozí https://www.csas.cz/webapi/api/v3/accounts
//   CS_TOKEN_URL        (volitelné) výchozí https://bezpecnost.csas.cz/api/psd2/fl/oidc/v1/token
// SUPABASE_URL a SUPABASE_SERVICE_ROLE_KEY dodává Supabase sám.

import { overFingerprint } from "./parovani.js";
import { zpracuj as zpracujTransakce } from "./zapis.js";

const env = (k: string) => Deno.env.get(k) ?? "";
const API = () => env("CS_API_BASE") || "https://www.csas.cz/webapi/api/v3/accounts";
const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });

/** porovnání tajemství bez úniku délky shody */
function stejne(a: string, b: string) {
  if (!a || !b || a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

// ---------------------------------------------------------------- Supabase REST (service role obchází RLS)
async function db(cesta: string, init: RequestInit = {}) {
  const url = env("SUPABASE_URL"), srk = env("SUPABASE_SERVICE_ROLE_KEY");
  const res = await fetch(`${url}/rest/v1/${cesta}`, {
    ...init,
    headers: { apikey: srk, Authorization: `Bearer ${srk}`, "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
  const text = await res.text();
  return { ok: res.ok, status: res.status, data: text ? JSON.parse(text) : null, text };
}

// ---------------------------------------------------------------- Česká spořitelna
let jwksCache: { at: number; jwks: { keys: unknown[] } } | null = null;
async function jwks(obnovit = false) {
  // obnovit: banka mohla vyměnit klíč – stáhnout znovu, ale nejvýš jednou za 5 min (ochrana před zahlcením)
  const stari = jwksCache ? Date.now() - jwksCache.at : Infinity;
  if (jwksCache && stari < 6 * 3600_000 && !(obnovit && stari > 300_000)) return jwksCache.jwks;
  const res = await fetch(`${API()}/.well-known/jwks`, { headers: { "WEB-API-key": env("CS_WEB_API_KEY") } });
  if (!res.ok) throw new Error(`jwks ${res.status}`);
  jwksCache = { at: Date.now(), jwks: await res.json() };
  return jwksCache.jwks;
}

async function accessToken() {
  const body = new URLSearchParams({
    grant_type: "refresh_token", refresh_token: env("CS_REFRESH_TOKEN"),
    client_id: env("CS_CLIENT_ID"), client_secret: env("CS_CLIENT_SECRET"),
  });
  const res = await fetch(env("CS_TOKEN_URL") || "https://bezpecnost.csas.cz/api/psd2/fl/oidc/v1/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body,
  });
  if (!res.ok) throw new Error(`token ${res.status}: ${(await res.text()).slice(0, 200)}`);
  return (await res.json()).access_token as string;
}

/** příchozí transakce za posledních `dni` dní (fromDate je v UTC, proto o den víc) */
async function transakceZaDny(dni = 3) {
  const token = await accessToken();
  const od = new Date(Date.now() - (dni + 1) * 86400_000).toISOString().slice(0, 10);
  const vse: unknown[] = [];
  for (let page = 0; page < 20; page++) {
    const url = `${API()}/my/accounts/${encodeURIComponent(env("CS_ACCOUNT_ID"))}/transactions?fromDate=${od}&size=100&page=${page}`;
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}`, "WEB-API-key": env("CS_WEB_API_KEY") } });
    if (!res.ok) throw new Error(`transactions ${res.status}: ${(await res.text()).slice(0, 200)}`);
    const d = await res.json();
    vse.push(...(d.transactions ?? []));
    if (d.nextPage == null || d.nextPage <= page) break;
  }
  return vse;
}

// ---------------------------------------------------------------- zpracování (zapis.js, testováno na simulované DB)
const zpracuj = (surove: unknown[], zCronu = false) =>
  zpracujTransakce(surove, { db, mail, cena: Number(env("CENA_KC") || 500), zCronu, log: console.error });

async function mail(r: Record<string, unknown>) {
  const to = env("OWNER_EMAIL"), key = env("RESEND_API_KEY");
  if (!to || !key) return;
  const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
  const d = (r.data ?? {}) as Record<string, unknown>;
  await fetch("https://api.resend.com/emails", {
    method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      from: env("MAIL_FROM") || "Vykresy <onboarding@resend.dev>", to: [to],
      subject: `Platba ke kontrole: ${r.duvod} (${r.castka} ${r.mena})`,
      html: `<h2>Platba ke kontrole – Výkresy do CAD</h2><table cellpadding="4">
<tr><td><b>Důvod</b></td><td>${esc(r.duvod)}</td></tr><tr><td><b>Částka</b></td><td>${esc(r.castka)} ${esc(r.mena)}</td></tr>
<tr><td><b>VS</b></td><td>${esc(r.vs || "–")}</td></tr><tr><td><b>Datum</b></td><td>${esc(r.datum)}</td></tr>
<tr><td><b>Plátce</b></td><td>${esc(d.platce)} ${esc(d.ucet_platce)}</td></tr><tr><td><b>Zpráva</b></td><td>${esc(d.zprava)}</td></tr>
<tr><td><b>Platba v appce</b></td><td>${esc(r.platba_id || "nespárováno")}</td></tr></table>
<p>Vyřešení: Supabase → Table Editor → platby (ruční potvrzení) a platby_kontrola (vyřešeno).</p>`,
    }),
  }).catch((e) => console.error("resend:", e));
}

// ---------------------------------------------------------------- vstup
Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("method not allowed", { status: 405 });
  try {
    // 2) kontrola z pg_cron
    const cron = req.headers.get("x-cron-secret");
    if (cron !== null) {
      if (!stejne(cron, env("CRON_SECRET"))) return new Response("forbidden", { status: 403 });
      if (!env("CS_REFRESH_TOKEN")) return json({ preskoceno: "chybí CS_REFRESH_TOKEN" });
      return json(await zpracuj(await transakceZaDny(3), true));
    }
    // 1) notifikace z ČS
    const fp = req.headers.get("fingerprint");
    if (!fp) return new Response("forbidden", { status: 403 });
    let over;
    try { over = await overFingerprint(fp, await jwks()); } catch (e1) {
      try { over = await overFingerprint(fp, await jwks(true)); } catch (e) {
        console.error("notifikace odmítnuta:", String(e));
        return new Response("forbidden", { status: 403 });
      }
    }
    if (env("CS_ACCOUNT_ID") && over.accountId && over.accountId !== env("CS_ACCOUNT_ID")) return new Response("ignored", { status: 200 });
    // zpracovává se jen podepsaný obsah z JWT, tělo požadavku se nepoužívá
    const v = await zpracuj([over.transakce]);
    console.log("notifikace:", JSON.stringify(v.vysledky.map((r) => [r.akce, r.duvod])));
    return json({ ok: true });                       // bance stačí 200, podrobnosti jen do logu
  } catch (e) {
    console.error("overeni-platby:", e);
    return new Response("error", { status: 500 });   // ČS notifikaci zopakuje; cron dopáruje
  }
});
