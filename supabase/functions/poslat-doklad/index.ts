// Edge Function „poslat-doklad“: pošle doklad (fakturu PDF) e-mailem na adresu PŘIHLÁŠENÉHO účtu.
//
// Volá ji appka (js/cloud.js → Cloud.poslatDoklad) s JWT uživatele; „Enforce JWT verification“ nechat zapnuté:
//   supabase functions deploy poslat-doklad
// Tělo: { doklad_id, pdf_base64 }  – PDF vyrobí appka (Python doklad.py) z řádku public.doklady.
// Příjemce je vždy jen e-mail účtu (nelze zadat jiný), doklad musí patřit volajícímu (čte se s jeho JWT → RLS).
// Odpověď: { odeslano: true, komu }
//
// Tajná nastavení (Edge Functions → Secrets) – NIKDY ne do repa ani do appky:
//   RESEND_API_KEY  klíč služby Resend (resend.com) pro odesílání e-mailů
//   MAIL_FROM       odesílatel na OVĚŘENÉ doméně v Resend, např. "Výkresy do CAD <faktury@vase-domena.cz>"
//   OWNER_EMAIL     (volitelné) kopie každého dokladu majiteli (skrytá kopie)
//   APP_ORIGIN      (volitelné) adresa appky pro CORS; bez něj „*“
// SUPABASE_URL a SUPABASE_ANON_KEY dodává Supabase sám.

const env = (k: string) => Deno.env.get(k) ?? "";
const MAX_PDF = 400_000;   // bajtů; doklad má ~30–60 kB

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

async function rest(path: string, key: string, auth: string) {
  const res = await fetch(`${env("SUPABASE_URL")}${path}`, { headers: { apikey: key, Authorization: `Bearer ${auth}` } });
  const text = await res.text();
  let data: unknown = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  return { ok: res.ok, status: res.status, data };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors() });
  if (req.method !== "POST") return json(405, { chyba: "method_not_allowed" });
  const key = env("RESEND_API_KEY"), from = env("MAIL_FROM"), anon = env("SUPABASE_ANON_KEY");
  if (!key || !from) return json(500, { chyba: "nenastaveno", zprava: "Posílání e-mailem není na serveru nastavené." });

  const jwt = (req.headers.get("Authorization") ?? "").replace(/^Bearer\s+/i, "");
  if (!jwt) return json(401, { chyba: "neprihlasen" });
  const who = await rest("/auth/v1/user", anon, jwt);
  const user = who.data as { id?: string; email?: string } | null;
  if (!who.ok || !user?.id || !user.email) return json(401, { chyba: "neprihlasen" });
  if (/@vykresy\.local$/i.test(user.email)) return json(400, { chyba: "bez_emailu", zprava: "Účet nemá skutečný e-mail – PDF si stáhněte." });

  let body: { doklad_id?: string; pdf_base64?: string };
  try { body = await req.json(); } catch { return json(400, { chyba: "spatny_pozadavek" }); }
  const id = String(body.doklad_id ?? "");
  if (!/^[0-9a-f-]{36}$/i.test(id)) return json(400, { chyba: "spatny_pozadavek" });

  // doklad čte s JWT volajícího → RLS pustí jen vlastní
  const d = await rest(`/rest/v1/doklady?id=eq.${id}&select=cislo,user_id&limit=1`, anon, jwt);
  const row = Array.isArray(d.data) ? (d.data[0] as { cislo: string; user_id: string } | undefined) : undefined;
  if (!d.ok || !row || row.user_id !== user.id) return json(404, { chyba: "doklad_nenalezen" });

  const b64 = String(body.pdf_base64 ?? "");
  let pdf: Uint8Array;
  try { pdf = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)); } catch { return json(400, { chyba: "spatne_pdf" }); }
  if (pdf.length < 200 || pdf.length > MAX_PDF || new TextDecoder().decode(pdf.subarray(0, 5)) !== "%PDF-")
    return json(400, { chyba: "spatne_pdf" });

  const owner = env("OWNER_EMAIL").trim();
  const r = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json", "Idempotency-Key": `doklad-${id}-${user.id}-${new Date().toISOString().slice(0, 13)}` },
    body: JSON.stringify({
      from, to: [user.email], ...(owner ? { bcc: [owner] } : {}),
      subject: `Faktura ${row.cislo} – Výkresy do CAD`,
      text: `Dobrý den,\n\nv příloze posíláme fakturu ${row.cislo} k přijaté platbě za registraci v aplikaci Výkresy do CAD.\nFaktura je uhrazená, nic dalšího neplaťte.\n\nDěkujeme.\n`,
      attachments: [{ filename: `faktura_${row.cislo}.pdf`, content: b64 }],
    }),
  });
  if (!r.ok) {
    console.error("resend", r.status, await r.text());
    return json(502, { chyba: "email_selhal", zprava: "E-mail se nepodařilo odeslat." });
  }
  return json(200, { odeslano: true, komu: user.email });
});
