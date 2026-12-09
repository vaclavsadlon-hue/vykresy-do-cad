-- Výkresy do CAD – žádosti o přístup (registrace je v Supabase vypnutá, appka má jeden společný účet)
-- Spustit jednou v SQL editoru projektu. Idempotentní.
--
-- Kdo nemá účet, vyplní v appce „Požádat o přístup“ (jméno, kontakt, důvod). Anonymní uživatel smí do tabulky
-- jen VKLÁDAT – číst, měnit ani mazat nesmí nikdo kromě majitele (dashboard / service role).
-- Ochrana proti spamu: omezené délky, nejvýš 1 žádost z jednoho kontaktu za 24 h, nejvýš 10 žádostí za hodinu
-- celkem a nejvýš 50 nevyřízených; v appce navíc past na roboty (skryté pole) a minimální doba vyplnění.
-- Upozornění majiteli posílá Edge Function „zadost-o-pristup“ (Database Webhook na INSERT) – viz
-- supabase/functions/zadost-o-pristup/index.ts. Schválení: majitel založí účet v dashboardu (Authentication →
-- Users → Add user → Create new user, e-mail <jmeno>@vykresy.local, Auto Confirm) a nastaví stav = 'schvalena'.

create table if not exists public.zadosti_o_pristup (
  id               uuid primary key default gen_random_uuid(),
  vytvoreno        timestamptz not null default now(),
  jmeno            text not null check (char_length(btrim(jmeno)) between 2 and 80),
  kontakt          text not null check (char_length(btrim(kontakt)) between 5 and 120),
  duvod            text not null default '' check (char_length(duvod) <= 1000),
  pozadovane_jmeno text check (pozadovane_jmeno is null or pozadovane_jmeno ~ '^[a-z0-9][a-z0-9._-]{2,31}$'),
  zarizeni         text check (zarizeni is null or char_length(zarizeni) <= 120),
  stav             text not null default 'nova' check (stav in ('nova', 'schvalena', 'zamitnuta')),
  oznameno         timestamptz,                 -- kdy odešlo upozornění majiteli (vyplní Edge Function)
  poznamka         text                         -- poznámka majitele
);
create index if not exists zadosti_vytvoreno on public.zadosti_o_pristup (vytvoreno desc);
create index if not exists zadosti_kontakt on public.zadosti_o_pristup (lower(btrim(kontakt)), vytvoreno desc);

alter table public.zadosti_o_pristup enable row level security;

-- práva: anon i přihlášení smí jen vložit vybrané sloupce (stav, oznameno, poznámku nastavit nejde)
revoke all on table public.zadosti_o_pristup from anon, authenticated;
grant insert (jmeno, kontakt, duvod, pozadovane_jmeno, zarizeni) on table public.zadosti_o_pristup to anon, authenticated;

drop policy if exists zadost_vlozit on public.zadosti_o_pristup;
create policy zadost_vlozit on public.zadosti_o_pristup for insert to anon, authenticated
  with check (stav = 'nova' and oznameno is null and poznamka is null);
-- žádná politika pro select/update/delete → anon ani authenticated nic nepřečtou ani nezmění

-- limity proti spamu (security definer: anon nemá právo číst tabulku, trigger ano)
create or replace function public.zadost_limity() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  new.jmeno := btrim(new.jmeno);
  new.kontakt := btrim(new.kontakt);
  new.duvod := btrim(coalesce(new.duvod, ''));
  if exists (select 1 from public.zadosti_o_pristup
             where lower(kontakt) = lower(new.kontakt) and vytvoreno > now() - interval '24 hours') then
    raise exception 'zadost_duplicitni' using errcode = 'P0001', hint = 'Z tohoto kontaktu už žádost přišla.';
  end if;
  if (select count(*) from public.zadosti_o_pristup where vytvoreno > now() - interval '1 hour') >= 10 then
    raise exception 'zadost_limit' using errcode = 'P0001', hint = 'Příliš mnoho žádostí, zkuste to později.';
  end if;
  if (select count(*) from public.zadosti_o_pristup where stav = 'nova') >= 50 then
    raise exception 'zadost_limit' using errcode = 'P0001', hint = 'Příliš mnoho nevyřízených žádostí.';
  end if;
  return new;
end $$;
revoke all on function public.zadost_limity() from public, anon, authenticated;

drop trigger if exists zadost_pred_vlozenim on public.zadosti_o_pristup;
create trigger zadost_pred_vlozenim before insert on public.zadosti_o_pristup
  for each row execute function public.zadost_limity();
