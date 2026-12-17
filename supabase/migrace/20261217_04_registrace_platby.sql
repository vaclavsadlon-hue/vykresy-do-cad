-- Výkresy do CAD – veřejná registrace s platbou (zápis 43)
-- Navazuje na 20261209_01 … 20261210_03. Spustit jednou v SQL editoru projektu. Idempotentní.
-- POZOR: kdyby se znovu spustila 20261209_01_ucty_cloud.sql, přepíše politiky „vlastni“ bez zámku –
-- pak je nutné hned znovu spustit i tuto migraci.
--
-- Model:
--   * Registrace e-mailem a heslem (Supabase Auth, potvrzení e-mailu). Profil zakládá trigger novy_uzivatel.
--   * Přístup k datům appky má jen uživatel, pro kterého platí ma_pristup():
--       profily.trvaly_pristup (účty, které existovaly před touto migrací), profily.spravce,
--       nebo zaplacená platba v public.platby (a pokud je nastavená platnost ve dnech, ještě neprošla).
--   * Všechna data appky (projekty, skeny, cteni, vysledky, operace a bucket „vykresy“) vyžadují přes RLS
--     ma_pristup(), ne jen přihlášení. Nezaplacený účet nic nepřečte ani nezapíše.
--   * Platbu zakládá jen Edge Function „zalozit-platbu“ (service role) přes platba_zalozit(); VS přiděluje server.
--     Na „zaplaceno“ ji přepne jen service role (Edge Function „overeni-platby“) nebo správce (platba_potvrdit()).
--     Uživatel smí své platby jen číst.
--   * Nastavení (cena, platnost, doklad) je v jednom řádku public.nastaveni – změna = jeden UPDATE.

-- ============================================================ nastavení (jeden řádek)
create table if not exists public.nastaveni (
  id           boolean primary key default true check (id),            -- vždy jen jeden řádek
  cena         numeric(10, 2) not null default 500 check (cena > 0),    -- cena registrace v Kč
  mena         text not null default 'CZK' check (mena = 'CZK'),
  platnost_dni int check (platnost_dni is null or platnost_dni > 0),     -- null = jednorázově navždy; 365 = ročně
  doklad       text not null default 'potvrzeni' check (doklad in ('potvrzeni', 'faktura')),   -- potvrzeni = jen v appce/e-mailem
  zprava       text not null default 'Vykresy do CAD' check (char_length(zprava) <= 60),       -- zpráva pro příjemce v QR
  upraveno     timestamptz not null default now()
);
insert into public.nastaveni (id) values (true) on conflict (id) do nothing;
alter table public.nastaveni enable row level security;
drop policy if exists nastaveni_cteni on public.nastaveni;
create policy nastaveni_cteni on public.nastaveni for select to anon, authenticated using (true);
revoke all on public.nastaveni from anon, authenticated;
grant select on public.nastaveni to anon, authenticated;       -- cenu vidí i nepřihlášený; měnit jen SQL editor

-- ============================================================ profily: trvalý přístup a správce
-- Stávajícím účtům (před registrací s platbou) se trvalý přístup zapne jen při PRVNÍM spuštění
-- (při přidání sloupce) – opakované spuštění migrace ho nedá nikomu dalšímu.
do $$
begin
  if not exists (select 1 from information_schema.columns
                 where table_schema = 'public' and table_name = 'profily' and column_name = 'trvaly_pristup') then
    alter table public.profily add column trvaly_pristup boolean not null default false;
    update public.profily set trvaly_pristup = true;
  end if;
end $$;
alter table public.profily add column if not exists spravce boolean not null default false;
-- uživatel profil jen čte (grant select z migrace 01); trvaly_pristup ani spravce si sám nastavit nemůže

-- profil při registraci: jméno z metadat, jinak z e-mailu; vždy platné a jedinečné (jinak by registrace spadla)
create or replace function public.novy_uzivatel() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  zaklad text;
  jm text;
  i int := 0;
begin
  zaklad := lower(coalesce(nullif(new.raw_user_meta_data->>'jmeno', ''), split_part(coalesce(new.email, ''), '@', 1)));
  zaklad := translate(zaklad, 'áčďéěíňóřšťúůýžäöüľĺŕ', 'acdeeinorstuuyzaoullr');
  zaklad := regexp_replace(zaklad, '[^a-z0-9._-]+', '', 'g');
  zaklad := regexp_replace(zaklad, '^[._-]+', '');
  if char_length(zaklad) < 3 then zaklad := zaklad || 'ucet'; end if;
  zaklad := left(zaklad, 24);
  jm := zaklad;
  while exists (select 1 from public.profily where jmeno = jm) loop
    i := i + 1;
    jm := zaklad || '-' || substr(md5(new.id::text || i::text), 1, 6);
  end loop;
  insert into public.profily (user_id, jmeno) values (new.id, jm) on conflict (user_id) do nothing;
  return new;
end $$;
revoke all on function public.novy_uzivatel() from public, anon, authenticated;

-- ============================================================ platby
create table if not exists public.platby (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null references auth.users(id) on delete cascade,
  vs            text not null unique check (vs ~ '^[1-9][0-9]{9}$'),     -- variabilní symbol, 10 číslic, přiděluje server
  castka        numeric(10, 2) not null check (castka > 0),
  mena          text not null default 'CZK' check (mena = 'CZK'),
  stav          text not null default 'ceka' check (stav in ('ceka', 'zaplaceno', 'zruseno')),
  vytvoreno     timestamptz not null default now(),
  zaplaceno_at  timestamptz,
  zdroj_overeni text check (zdroj_overeni is null or zdroj_overeni in ('banka', 'rucne')),
  bankovni_id   text unique,                                             -- id pohybu z banky (proti dvojímu započtení)
  potvrdil      uuid references auth.users(id) on delete set null,      -- správce, který platbu potvrdil ručně
  constraint platby_zaplaceno_uplne check (stav <> 'zaplaceno' or (zaplaceno_at is not null and zdroj_overeni is not null))
);
create unique index if not exists platby_jedna_cekajici on public.platby (user_id) where stav = 'ceka';
create index if not exists platby_uzivatel on public.platby (user_id, vytvoreno desc);
create index if not exists platby_cekajici on public.platby (vytvoreno) where stav = 'ceka';

-- při přepnutí na zaplaceno doplnit čas; user_id, vs a částka se po založení nemění (ani service role omylem)
create or replace function public.platby_hlidac() returns trigger
language plpgsql set search_path = public as $$
begin
  if new.user_id <> old.user_id or new.vs <> old.vs or new.castka <> old.castka or new.vytvoreno <> old.vytvoreno then
    raise exception 'platba_nemenna' using errcode = 'P0001', hint = 'user_id, vs, castka a vytvoreno se nemění.';
  end if;
  if new.stav = 'zaplaceno' and old.stav <> 'zaplaceno' then
    new.zaplaceno_at := coalesce(new.zaplaceno_at, now());
  end if;
  return new;
end $$;
revoke all on function public.platby_hlidac() from public, anon, authenticated;
drop trigger if exists platby_pred_zmenou on public.platby;
create trigger platby_pred_zmenou before update on public.platby
  for each row execute function public.platby_hlidac();

alter table public.platby enable row level security;
revoke all on public.platby from anon, authenticated;
grant select on public.platby to authenticated;                -- vkládat ani měnit nesmí nikdo kromě service role
-- politika platby_vlastni je níže (potřebuje funkci je_spravce)

-- ============================================================ funkce přístupu
create or replace function public.je_spravce() returns boolean
language sql stable security definer set search_path = public as $$
  select coalesce((select spravce from public.profily where user_id = auth.uid()), false)
$$;
revoke all on function public.je_spravce() from public, anon;
grant execute on function public.je_spravce() to authenticated, service_role;

-- uživatel vidí jen své platby, správce všechny
drop policy if exists platby_vlastni on public.platby;
create policy platby_vlastni on public.platby for select to authenticated
  using (user_id = (select auth.uid()) or (select public.je_spravce()));

-- Má uživatel přístup k appce? Bez argumentu = přihlášený uživatel (tak ji volají politiky RLS).
-- Cizího uživatele smí zjišťovat jen service role (Edge Functions), správce nebo přímé spojení (SQL editor).
create or replace function public.ma_pristup(uzivatel uuid default auth.uid()) returns boolean
language plpgsql stable security definer set search_path = public as $$
begin
  if uzivatel is null then return false; end if;
  if uzivatel is distinct from auth.uid()
     and coalesce(auth.role(), '') <> 'service_role'
     and session_user = 'authenticator'
     and not public.je_spravce() then
    return false;
  end if;
  return exists (select 1 from public.profily pr where pr.user_id = uzivatel and (pr.trvaly_pristup or pr.spravce))
      or exists (select 1 from public.platby p cross join public.nastaveni n
                 where p.user_id = uzivatel and p.stav = 'zaplaceno'
                   and (n.platnost_dni is null or p.zaplaceno_at + make_interval(days => n.platnost_dni) > now()));
end $$;
revoke all on function public.ma_pristup(uuid) from public, anon;
grant execute on function public.ma_pristup(uuid) to authenticated, service_role;

-- Stav přístupu pro appku (jedno volání): přístup, poslední platba, cena a nastavení.
create or replace function public.stav_pristupu() returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare
  me uuid := auth.uid();
  n public.nastaveni;
  pr public.profily;
  p public.platby;
  posledni timestamptz;
begin
  if me is null then raise exception 'neprihlasen' using errcode = '28000'; end if;
  select * into n from public.nastaveni where id;
  select * into pr from public.profily where user_id = me;
  select * into p from public.platby where user_id = me and stav <> 'zruseno'
    order by (stav = 'ceka') desc, vytvoreno desc limit 1;
  select max(zaplaceno_at) into posledni from public.platby where user_id = me and stav = 'zaplaceno';
  return jsonb_build_object(
    'pristup', public.ma_pristup(me),
    'trvaly', coalesce(pr.trvaly_pristup, false),
    'spravce', coalesce(pr.spravce, false),
    'jmeno', pr.jmeno,
    'zaplaceno_at', posledni,
    'platnost_do', case when n.platnost_dni is null or posledni is null then null
                        else posledni + make_interval(days => n.platnost_dni) end,
    'cena', n.cena, 'mena', n.mena, 'platnost_dni', n.platnost_dni, 'doklad', n.doklad,
    'platba', case when p.id is null then null else jsonb_build_object(
      'id', p.id, 'vs', p.vs, 'castka', p.castka, 'mena', p.mena, 'stav', p.stav,
      'vytvoreno', p.vytvoreno, 'zaplaceno_at', p.zaplaceno_at, 'zdroj_overeni', p.zdroj_overeni) end
  );
end $$;
revoke all on function public.stav_pristupu() from public, anon;
grant execute on function public.stav_pristupu() to authenticated;

-- Založení (nebo vrácení čekající) platby – volá jen Edge Function „zalozit-platbu“ se service role.
-- VS: náhodné 10místné číslo (1. číslice ≠ 0), jedinečné; čekající platba se znovu použije (stejný VS).
create or replace function public.platba_zalozit(uzivatel uuid) returns public.platby
language plpgsql security definer set search_path = public as $$
declare
  n public.nastaveni;
  p public.platby;
  pokus int := 0;
begin
  if uzivatel is null then raise exception 'neprihlasen' using errcode = 'P0001'; end if;
  select * into n from public.nastaveni where id;
  select * into p from public.platby where user_id = uzivatel and stav = 'ceka';
  if found then return p; end if;
  if public.ma_pristup(uzivatel) and (n.platnost_dni is null
       or exists (select 1 from public.platby where user_id = uzivatel and stav = 'zaplaceno'
                  and zaplaceno_at + make_interval(days => n.platnost_dni) > now() + interval '30 days')) then
    raise exception 'pristup_uz_je' using errcode = 'P0001', hint = 'Účet už má zaplacený přístup.';
  end if;
  loop
    pokus := pokus + 1;
    begin
      insert into public.platby (user_id, vs, castka, mena)
      values (uzivatel, (1000000000 + floor(random() * 9000000000))::bigint::text, n.cena, n.mena)
      returning * into p;
      return p;
    exception when unique_violation then
      select * into p from public.platby where user_id = uzivatel and stav = 'ceka';   -- souběžné založení
      if found then return p; end if;
      if pokus >= 8 then raise; end if;                                               -- kolize VS → nový pokus
    end;
  end loop;
end $$;
revoke all on function public.platba_zalozit(uuid) from public, anon, authenticated;
grant execute on function public.platba_zalozit(uuid) to service_role;

-- ============================================================ správce: ruční potvrzení (záloha za automatické ověření)
create or replace function public.platby_cekajici() returns table (
  id uuid, vs text, castka numeric, mena text, vytvoreno timestamptz, jmeno text, email text)
language plpgsql stable security definer set search_path = public as $$
begin
  if not public.je_spravce() then raise exception 'jen_spravce' using errcode = '42501'; end if;
  return query
    select p.id, p.vs, p.castka, p.mena, p.vytvoreno, pr.jmeno, u.email::text
    from public.platby p
    left join public.profily pr on pr.user_id = p.user_id
    left join auth.users u on u.id = p.user_id
    where p.stav = 'ceka'
    order by p.vytvoreno;
end $$;
revoke all on function public.platby_cekajici() from public, anon;
grant execute on function public.platby_cekajici() to authenticated;

create or replace function public.platba_potvrdit(platba uuid) returns public.platby
language plpgsql security definer set search_path = public as $$
declare p public.platby;
begin
  if not public.je_spravce() then raise exception 'jen_spravce' using errcode = '42501'; end if;
  update public.platby set stav = 'zaplaceno', zaplaceno_at = now(), zdroj_overeni = 'rucne', potvrdil = auth.uid()
    where id = platba and stav = 'ceka' returning * into p;
  if not found then raise exception 'platba_neceka' using errcode = 'P0001', hint = 'Platba neexistuje nebo už nečeká.'; end if;
  return p;
end $$;
revoke all on function public.platba_potvrdit(uuid) from public, anon;
grant execute on function public.platba_potvrdit(uuid) to authenticated;

create or replace function public.platba_zrusit(platba uuid) returns public.platby
language plpgsql security definer set search_path = public as $$
declare p public.platby;
begin
  if not public.je_spravce() then raise exception 'jen_spravce' using errcode = '42501'; end if;
  update public.platby set stav = 'zruseno' where id = platba and stav = 'ceka' returning * into p;
  if not found then raise exception 'platba_neceka' using errcode = 'P0001'; end if;
  return p;
end $$;
revoke all on function public.platba_zrusit(uuid) from public, anon;
grant execute on function public.platba_zrusit(uuid) to authenticated;

-- ============================================================ RLS dat appky: vlastní řádky A zaplacený přístup
do $$
declare t text;
begin
  foreach t in array array['projekty', 'skeny', 'cteni', 'vysledky', 'operace'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists vlastni on public.%I', t);
    execute format('create policy vlastni on public.%I for all to authenticated
                      using (user_id = (select auth.uid()) and (select public.ma_pristup()))
                      with check (user_id = (select auth.uid()) and (select public.ma_pristup()))', t);
  end loop;
end $$;

-- Storage: bucket „vykresy“, složka = user_id, a zaplacený přístup
drop policy if exists vykresy_vlastni_select on storage.objects;
drop policy if exists vykresy_vlastni_insert on storage.objects;
drop policy if exists vykresy_vlastni_update on storage.objects;
drop policy if exists vykresy_vlastni_delete on storage.objects;
create policy vykresy_vlastni_select on storage.objects for select to authenticated
  using (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text and (select public.ma_pristup()));
create policy vykresy_vlastni_insert on storage.objects for insert to authenticated
  with check (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text and (select public.ma_pristup()));
create policy vykresy_vlastni_update on storage.objects for update to authenticated
  using (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text and (select public.ma_pristup()))
  with check (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text and (select public.ma_pristup()));
create policy vykresy_vlastni_delete on storage.objects for delete to authenticated
  using (bucket_id = 'vykresy' and (storage.foldername(name))[1] = (select auth.uid())::text and (select public.ma_pristup()));
