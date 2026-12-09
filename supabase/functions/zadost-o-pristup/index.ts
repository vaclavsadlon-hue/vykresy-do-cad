// Edge Function „zadost-o-pristup“: po vložení žádosti o přístup pošle majiteli e-mail (přes Resend).
//
// Spouští ji Database Webhook (Database → Webhooks) na INSERT do public.zadosti_o_pristup.
// Webhook musí posílat hlavičku  x-webhook-secret: <WEBHOOK_SECRET>.
// Funkci nasadit s vypnutým ověřením JWT (volá ji databáze, ne uživatel): `supabase functions deploy
// zadost-o-pristup --no-verify-jwt`, nebo v dashboardu vypnout „Enforce JWT verification“.
//
// Tajná nastavení (Edge Functions → Secrets) – NIKDY ne do repa ani do appky:
//   OWNER_EMAIL     adresa majitele, kam chodí upozornění
//   RESEND_API_KEY  API klíč e-mailové služby Resend (resend.com)
//   WEBHOOK_SECRET  náhodný řetězec, stejný jako v hlavičce webhooku
//   MAIL_FROM       (volitelné) odesílatel; bez ověřené domény jen „Vykresy <onboarding@resend.dev>“,
//                   který smí posílat pouze na adresu účtu Resend – proto má být OWNER_EMAIL právě ta adresa
// SUPABASE_URL a SUPABASE_SERVICE_ROLE_KEY dodává Supabase sám (na zapsání času upozornění).

const env = (k: string) => Deno.env.get(k) ?? "";
const esc = (s: unknown) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("method not allowed", { status: 405 });
  const secret = env("WEBHOOK_SECRET");
  if (!secret || req.headers.get("x-webhook-secret") !== secret) return new Response("forbidden", { status: 403 });

  let body: { type?: string; table?: string; record?: Record<string, unknown> };
  try { body = await req.json(); } catch { return new Response("bad json", { status: 400 }); }
  if (body.type !== "INSERT" || body.table !== "zadosti_o_pristup" || !body.record) return new Response("ignored", { status: 200 });
  const r = body.record;

  const to = env("OWNER_EMAIL"), key = env("RESEND_API_KEY");
  if (!to || !key) return new Response("missing OWNER_EMAIL / RESEND_API_KEY", { status: 500 });

  const html = `<h2>Nová žádost o přístup – Výkresy do CAD</h2>
<table cellpadding="4">
<tr><td><b>Jméno</b></td><td>${esc(r.jmeno)}</td></tr>
<tr><td><b>Kontakt</b></td><td>${esc(r.kontakt)}</td></tr>
<tr><td><b>Chce jméno účtu</b></td><td>${esc(r.pozadovane_jmeno || "–")}</td></tr>
<tr><td><b>Důvod</b></td><td>${esc(r.duvod || "–").replace(/\n/g, "<br>")}</td></tr>
<tr><td><b>Zařízení</b></td><td>${esc(r.zarizeni || "–")}</td></tr>
<tr><td><b>Kdy</b></td><td>${esc(r.vytvoreno)}</td></tr>
</table>
<p><b>Schválení:</b> Supabase → Authentication → Users → Add user → Create new user,
e-mail <code>${esc(r.pozadovane_jmeno || "jmeno")}@vykresy.local</code>, zvolit heslo, zaškrtnout Auto Confirm User.
Pak v Table Editoru u žádosti nastavit stav = schvalena a heslo předat žadateli.</p>
<p>Zamítnutí: v Table Editoru nastavit stav = zamitnuta.</p>`;

  const res = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      from: env("MAIL_FROM") || "Vykresy <onboarding@resend.dev>",
      to: [to],
      subject: `Žádost o přístup: ${String(r.jmeno ?? "").slice(0, 60)}`,
      html,
    }),
  });
  if (!res.ok) return new Response(`resend ${res.status}: ${await res.text()}`, { status: 502 });

  // zapsat čas upozornění (service role obchází RLS)
  const url = env("SUPABASE_URL"), srk = env("SUPABASE_SERVICE_ROLE_KEY");
  if (url && srk && r.id) {
    await fetch(`${url}/rest/v1/zadosti_o_pristup?id=eq.${encodeURIComponent(String(r.id))}`, {
      method: "PATCH",
      headers: { apikey: srk, Authorization: `Bearer ${srk}`, "Content-Type": "application/json", Prefer: "return=minimal" },
      body: JSON.stringify({ oznameno: new Date().toISOString() }),
    }).catch(() => {});
  }
  return new Response("ok", { status: 200 });
});
