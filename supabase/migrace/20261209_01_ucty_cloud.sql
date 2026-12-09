-- Výkresy do CAD – účty a cloudové ukládání (Supabase: Postgres + Auth + Storage)
-- Spustit jednou v SQL editoru projektu (nebo `supabase db push`). Migrace je idempotentní tam, kde to jde.
--
-- Model: každý řádek patří přihlášenému uživateli (user_id = auth.uid()). Klíče projektů, skenů, čtení,
-- výsledků a operací generuje klient (text), aby šly zápisy z offline fronty opakovat bez duplikátů (upsert).
-- Soubory jsou v soukromém bucketu „vykresy“ pod cestou <user_id>/<projekt_id>/…

-- ============================================================ profily (uživatelské jméno)
create table if not exists public.profily (
  user_id    uuid primary key references auth.users(id) on delete cascade,
  jmeno      text not null unique check (jmeno ~ '^[a-z0-9][a-z0-9._-]{2,31}$'),
  vytvoreno  timestamptz not null default now()
);

-- profil se založí sám při registraci (jméno z metadat signUp, jinak z e-mailu před @)
create or replace function public.novy_uzivatel() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.profily (user_id, jmeno)
  values (new.id, lower(coalesce(new.raw_user_meta_data->>'jmeno', split_part(new.email, '@', 1))))
  on conflict (user_id) do nothing;
  return new;
end $$;

drop trigger if exists po_registraci on auth.users;
create trigger po_registraci after insert on auth.users
  for each row execute function public.novy_uzivatel();

-- ============================================================ projekty
create table if not exists public.projekty (
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  id         text not null check (length(id) between 4 and 64),
  nazev      text not null default '',
  vytvoreno  timestamptz not null default now(),
  upraveno   timestamptz not null default now(),
  sheet      jsonb,                 -- rozměry, DPI, papír, zdroj srovnaného listu
  thumb      text,                  -- malý náhled (data URL JPEG, ~10 kB)
  ai         jsonb,                 -- aktuální (opravená) data výkresu
  usage      jsonb,                 -- souhrn posledního čtení (tokeny, cena, čas)
  low_mem    boolean not null default false,
  stav       jsonb not null default '{}'::jsonb,   -- hasAi, warnings, reading – pro seznam projektů
  list_cesta text,                  -- srovnaný list (PNG) ve Storage
  cteni_id   text,                  -- poslední čtení
  primary key (user_id, id)
);
create index if not exists projekty_upraveno on public.projekty (user_id, upraveno desc);

-- ============================================================ skeny (soubory ve Storage)
create table if not exists public.skeny (
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  id         text not null,
  projekt_id text not null,
  druh       text not null check (druh in ('original', 'prehled', 'cast', 'snimek', 'list', 'pdf', 'zaloha')),
  cesta      text not null,         -- cesta v bucketu vykresy
  mime       text,
  velikost   bigint,
  sirka      int,
  vyska      int,
  dpi        real,
  meta       jsonb not null default '{}'::jsonb,
  vytvoreno  timestamptz not null default now(),
  primary key (user_id, id),
  foreign key (user_id, projekt_id) references public.projekty (user_id, id) on delete cascade
);
create index if not exists skeny_projekt on public.skeny (user_id, projekt_id);

-- ============================================================ čtení Claudem
create table if not exists public.cteni (
  user_id        uuid not null default auth.uid() references auth.users(id) on delete cascade,
  id             text not null,
  projekt_id     text not null,
  model          text,
  rezim          text,              -- check / max / fast / test
  cfg            jsonb,             -- nastavení čtení (model, effort, tiles, depth, maxImage)
  sig            text,              -- podpis plánu – navázání rozpracovaného čtení
  casti          jsonb not null default '{}'::jsonb,   -- hotové části (rozpracované čtení)
  selhane        jsonb not null default '{}'::jsonb,
  vysledek       jsonb,             -- výstup Claude tak, jak ho přečetl (před ručními opravami)
  usage          jsonb,
  tokeny_vstup   bigint,
  tokeny_vystup  bigint,
  cena_usd       numeric(10, 4),
  stav           text not null default 'bezi' check (stav in ('bezi', 'hotovo', 'neuplne', 'chyba', 'zruseno')),
  zahajeno       timestamptz not null default now(),
  upraveno       timestamptz not null default now(),
  dokonceno      timestamptz,
  primary key (user_id, id),
  foreign key (user_id, projekt_id) references public.projekty (user_id, id) on delete cascade
);
create index if not exists cteni_projekt on public.cteni (user_id, projekt_id, zahajeno desc);

-- ============================================================ výsledky (rekonstrukce, exporty)
create table if not exists public.vysledky (
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  id         text not null,
  projekt_id text not null,
  druh       text not null check (druh in ('rekonstrukce', 'dxf', 'png', 'protokol')),
  data       jsonb,                 -- rekonstrukce: měřítko, statistiky, upozornění; export: zpráva kontroly DXF
  cesta      text,                  -- soubor ve Storage (exporty)
  velikost   bigint,
  vytvoreno  timestamptz not null default now(),
  primary key (user_id, id),
  foreign key (user_id, projekt_id) references public.projekty (user_id, id) on delete cascade
);
create index if not exists vysledky_projekt on public.vysledky (user_id, projekt_id, vytvoreno desc);

-- ============================================================ operace (časová osa každé akce)
-- Bez cizího klíče na projekt: záznam o operaci (např. smazání projektu) zůstává i po smazání projektu.
create table if not exists public.operace (
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  id         text not null,
  projekt_id text,
  kdy        timestamptz not null default now(),
  typ        text not null,         -- sken, srovnani, cteni, cteni_cast, oprava_koty, oprava_textu, prepocet, export, chyba…
  popis      text,
  parametry  jsonb not null default '{}'::jsonb,
  zarizeni   text,
  primary key (user_id, id)
);
create index if not exists operace_kdy on public.operace (user_id, kdy desc);
create index if not exists operace_projekt on public.operace (user_id, projekt_id, kdy desc);

-- ============================================================ RLS: každý jen svá data
do $$
declare t text;
begin
  foreach t in array array['projekty', 'skeny', 'cteni', 'vysledky', 'operace'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists vlastni on public.%I', t);
    execute format('create policy vlastni on public.%I for all to authenticated
                      using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))', t);
  end loop;
end $$;

alter table public.profily enable row level security;
drop policy if exists vlastni_cteni on public.profily;
create policy vlastni_cteni on public.profily for select to authenticated using (user_id = (select auth.uid()));
-- profil zakládá jen trigger, uživatel ho nemění

revoke all on public.profily, public.projekty, public.skeny, public.cteni, public.vysledky, public.operace from anon;
grant select on public.profily to authenticated;
grant select, insert, update, delete on public.projekty, public.skeny, public.cteni, public.vysledky, public.operace to authenticated;

-- ============================================================ Storage: soukromý bucket, složka = user_id
insert into storage.buckets (id, name, public, file_size_limit)
values ('vykresy', 'vykresy', false, 52428800)
on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit;

drop policy if exists vykresy_vlastni_select on storage.objects;
drop policy if exists vykresy_vlastni_insert on storage.objects;
drop policy if exists vykresy_vlastni_update on storage.objects;
drop policy if exists vykresy_vlastni_delete on storage.objects;
create policy vykresy_vlastni_select on storage.objects for select to authenticated
  using (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy vykresy_vlastni_insert on storage.objects for insert to authenticated
  with check (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy vykresy_vlastni_update on storage.objects for update to authenticated
  using (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy vykresy_vlastni_delete on storage.objects for delete to authenticated
  using (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text);

-- ============================================================ smazání vlastního účtu
-- Soubory ve Storage smaže klient předem (Storage API); tady se smaže uživatel a kaskádou všechny řádky.
create or replace function public.smazat_muj_ucet() returns void
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'nepřihlášen'; end if;
  delete from auth.users where id = auth.uid();
end $$;
revoke all on function public.smazat_muj_ucet() from public, anon;
grant execute on function public.smazat_muj_ucet() to authenticated;
