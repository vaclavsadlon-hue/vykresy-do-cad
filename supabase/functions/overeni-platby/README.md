# overeni-platby – automatické ověření platby za registraci (Česká spořitelna)

Zápis s rešerší a rozhodnutím: [`docs/vyvoj/2026-12-17_44_qr-platba-overeni.md`](../../../docs/vyvoj/2026-12-17_44_qr-platba-overeni.md).

| soubor | co dělá |
|---|---|
| `index.ts` | Edge Function (Deno): webhook z ČS (hlavička `fingerprint`) a záložní kontrola z pg_cron (`x-cron-secret`) |
| `parovani.js` | čisté párování transakce ↔ `platby` podle VS a částky, ověření podpisu notifikace (JWT RS512) |
| `zapis.js` | zápis do `platby` a `platby_kontrola` přes PostgREST (podmíněný PATCH proti dvojímu započtení) |

Test bez banky a bez Supabase: `nastroje/test_overeni_platby.html` (v CI `python nastroje/ci_appka.py overeni_platby`).

## Co musí uživatel založit sám (jednou)

1. **Developer portál ČS:** registrace na <https://developers.erstegroup.com>, nová aplikace s **Premium – Accounts API v3**
   a scope `siblings.accounts`, redirect URI (např. stránka appky). Otestovat na sandboxu, pak v portálu **požádat o produkci**.
   Banka třetí stranu ověřuje při onboardingu a teprve potom přidělí produkční API klíč.
2. **Cena:** pro účet **fyzické osoby zdarma**, pro podnikatelský účet 300 Kč/měsíc za napojený účet (FAQ portálu, sekce Ceny).
3. **Souhlas s přístupem k účtu:** otevřít autorizační odkaz (`https://bezpecnost.csas.cz/api/psd2/fl/oidc/v1/auth?…&response_type=code&access_type=offline&prompt=consent&scope=siblings.accounts`),
   přihlásit se do George, vybrat účet pro platby. Kód vyměnit za refresh token (platí **180 dní**).
4. **Id účtu:** `GET https://www.csas.cz/webapi/api/v3/accounts/my/accounts` → `id` účtu (hash, ne číslo účtu).
5. **Notifikace:** `POST …/my/accounts/{id}/notification` s `{"notificationUrl": "https://<projekt>.supabase.co/functions/v1/overeni-platby"}`.
   Notifikace chodí i po vypršení refresh tokenu (dokumentace Accounts API). Nejvýš 10 notifikací na účet, uživatele a aplikaci.
6. **Secrets** (Supabase → Edge Functions → Secrets): `CS_WEB_API_KEY`, `CS_ACCOUNT_ID`, `CS_CLIENT_ID`, `CS_CLIENT_SECRET`,
   `CS_REFRESH_TOKEN`, `CRON_SECRET`, volitelně `CENA_KC`, `OWNER_EMAIL`, `RESEND_API_KEY`, `MAIL_FROM`. Nic z toho do repa.
7. **Nasazení:** `supabase functions deploy overeni-platby --no-verify-jwt` (volá ji banka a cron, ne přihlášený uživatel).

## Záložní kontrola (pg_cron)

ČS doporučuje notifikace jednou za čas porovnat s historií transakcí. API má hodinovou kvótu volání (chyba 429
`REQUEST_QUOTA_EXCEEDED`), proto **každých 10 minut**, ne každou minutu. Webhook je okamžitý, cron je jen záchrana.
Spustit v SQL editoru (rozšíření `pg_cron` a `pg_net` zapnout v Database → Extensions; tajemství do Vaultu):

```sql
select vault.create_secret('<stejná hodnota jako CRON_SECRET>', 'overeni_platby_cron');

select cron.schedule('overeni-platby', '*/10 * * * *', $$
  select net.http_post(
    url := 'https://<projekt>.supabase.co/functions/v1/overeni-platby',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-cron-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'overeni_platby_cron')),
    body := '{}'::jsonb)
$$);
```

## Schéma `platby_kontrola` (založila registrační session)

Hotovo v migraci `supabase/migrace/20261217_04_registrace_platby.sql` (větev `claude/registrace-platba-0ce15a`, commit e61eef0):
sloupce podle návrhu níže, jen `platba_id … on delete set null`. RLS je zapnutá bez politik a zapisuje se service role.
Správce tabulku čte přes `rpc platby_ke_kontrole()` a řeší přes `kontrola_vyresit(kontrola uuid, poznamka text)`.
Po přepnutí platby na `zaplaceno` vystaví AFTER trigger fakturu (`public.doklady`); chyba faktury PATCH nezastaví.

Původní návrh:

Tabulka pro platby ke ruční kontrole – funkce do ní zapisuje; když chybí, posílá jen e-mail správci (z webhooku):

```sql
create table public.platby_kontrola (
  id uuid primary key default gen_random_uuid(),
  bankovni_id text,                         -- 'cs:' + entryReference
  platba_id uuid references public.platby(id),
  duvod text not null,                      -- preplatek | nedoplatek | chybi_vs | neznamy_vs | vs_ve_zprave | zaplaceno_dvakrat
                                            -- | uz_potvrzeno_rucne | platba_zrusena | jina_mena | platba_mezitim_zmenena | zapis_selhal
  castka numeric, mena text, vs text, datum date,
  data jsonb,                               -- plátce, účet plátce, zpráva (osobní údaje – jen pro správce)
  vytvoreno timestamptz not null default now(),
  vyreseno_at timestamptz, poznamka text,
  unique (bankovni_id, duvod)
);
alter table public.platby_kontrola enable row level security;   -- bez politik: čte jen správce / service role
```

Funkce dále předpokládá, že `ma_pristup` se odvodí ze `platby.stav = 'zaplaceno'` (trigger nebo pohled registrační session).
