// Edge Function „zalozit-platbu“: přihlášenému uživateli založí (nebo vrátí čekající) platbu za registraci.
//
// Volá ji appka (js/cloud.js → Cloud.zalozitPlatbu) s JWT přihlášeného uživatele – nechat zapnuté
// „Enforce JWT verification“ (výchozí): `supabase functions deploy zalozit-platbu`.
// Odpověď: { platba_id, vs, castka, mena, stav, iban, cislo_uctu, zprava }
//   VS přiděluje databáze (public.platba_zalozit, jen service role); čekající platba se vrací znovu se stejným VS.
//
// Tajná nastavení (Edge Functions → Secrets) – NIKDY ne do repa ani do appky:
//   UCET_IBAN   IBAN účtu pro platby (např. CZ…; mezery nevadí)
//   UCET_CISLO  číslo účtu v domácím tvaru pro ruční zadání (číslo/kód banky)
//   APP_ORIGIN  (volitelné) adresa appky pro CORS, např. https://<uzivatel>.github.io; bez něj „*“
// SUPABASE_URL, SUPABASE_ANON_KEY a SUPABASE_SERVICE_ROLE_KEY dodává Supabase sám.

const env = (k: string) => Deno.env.get(k) ?? "";

function cors(): Record<string, string> {
  return {
    "Access-Control-Allow-Origin": env("APP_ORIGIN") || "*",
    "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Vary": "Origin",
  };
}
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors(), "Content-Type": "application/json; charset=utf-8" } });

async function rest(path: string, key: string, auth: string, init: RequestInit = {}) {
  const res = await fetch(`${env("SUPABASE_URL")}${path}`, {
    ...init,
    headers: { apikey: key, Authorization: `Bearer ${auth}`, "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
  const text = await res.text();
  let data: unknown = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  return { ok: res.ok, status: res.status, data };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors() });
  if (req.method !== "POST") return json(405, { chyba: "method_not_allowed" });

  const iban = env("UCET_IBAN").replace(/\s+/g, "").toUpperCase();
  const cislo = env("UCET_CISLO").trim();
  const srk = env("SUPABASE_SERVICE_ROLE_KEY"), anon = env("SUPABASE_ANON_KEY");
  if (!iban || !srk) return json(500, { chyba: "nenastaveno", zprava: "Platby nejsou na serveru nastavené (UCET_IBAN)." });

  // kdo volá: ověřit JWT u Auth (ne jen dekódovat)
  const jwt = (req.headers.get("Authorization") ?? "").replace(/^Bearer\s+/i, "");
  if (!jwt) return json(401, { chyba: "neprihlasen" });
  const who = await rest("/auth/v1/user", anon || srk, jwt);
  const user = who.data as { id?: string; email_confirmed_at?: string | null; confirmed_at?: string | null } | null;
  if (!who.ok || !user?.id) return json(401, { chyba: "neprihlasen" });
  if (!user.email_confirmed_at && !user.confirmed_at) return json(403, { chyba: "email_nepotvrzen", zprava: "Nejdřív potvrďte e-mail." });

  // založit / vrátit čekající platbu (service role; funkce je jen pro service role)
  const r = await rest("/rest/v1/rpc/platba_zalozit", srk, srk, { method: "POST", body: JSON.stringify({ uzivatel: user.id }) });
  if (!r.ok) {
    const m = JSON.stringify(r.data ?? "");
    if (/pristup_uz_je/.test(m)) return json(409, { chyba: "pristup_uz_je", zprava: "Účet už má zaplacený přístup." });
    console.error("platba_zalozit", r.status, m);
    return json(500, { chyba: "db", zprava: "Platbu se nepodařilo založit." });
  }
  const p = r.data as { id: string; vs: string; castka: number; mena: string; stav: string };

  const n = await rest("/rest/v1/nastaveni?select=zprava&limit=1", srk, srk);
  const zprava = (Array.isArray(n.data) && (n.data[0] as { zprava?: string })?.zprava) || "Vykresy do CAD";

  return json(200, {
    platba_id: p.id, vs: p.vs, castka: Number(p.castka), mena: p.mena, stav: p.stav,
    iban, cislo_uctu: cislo, zprava,
  });
});
