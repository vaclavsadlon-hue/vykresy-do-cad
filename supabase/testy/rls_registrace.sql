-- Test RLS registrace s platbou (zápis 43) – spustit v Supabase SQL editoru PO migraci 20261217_04.
-- Vše běží v jedné transakci a na konci se VRÁTÍ (rollback): testovací uživatelé, platby ani projekty nezůstanou.
-- Při chybě se skript zastaví na první nesplněné kontrole s hláškou „CHYBA: …“. Úspěch: poslední řádek „VŠE PROŠLO“.
-- Výsledky jednotlivých kontrol jsou ve výstupu jako NOTICE „OK …“ (v SQL editoru v záložce Messages / Results).

begin;

-- ---------------------------------------------------------------- přepínání „kdo jsem“ (jako PostgREST)
create or replace function pg_temp.jako(u uuid, r text default 'authenticated') returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims', json_build_object('sub', u, 'role', r)::text, true);
  perform set_config('role', r, true);
end $$;

-- ---------------------------------------------------------------- testovací uživatelé (A nezaplacený, B nezaplacený, C správce)
insert into auth.users (id, email, aud, role, raw_user_meta_data, email_confirmed_at, created_at, updated_at) values
  ('00000000-0000-4000-8000-0000000000a1', 'rls-test-a@example.test', 'authenticated', 'authenticated', '{}', now(), now(), now()),
  ('00000000-0000-4000-8000-0000000000b2', 'rls-test-b@example.test', 'authenticated', 'authenticated', '{}', now(), now(), now()),
  ('00000000-0000-4000-8000-0000000000c3', 'rls-test-c@example.test', 'authenticated', 'authenticated', '{}', now(), now(), now());
update public.profily set spravce = true where user_id = '00000000-0000-4000-8000-0000000000c3';
update public.nastaveni set platnost_dni = null where id;

do $$
begin
  if (select count(*) from public.profily where user_id::text like '00000000-0000-4000-8000-0000000000%' and not trvaly_pristup) <> 3 then
    raise exception 'CHYBA: trigger nezaložil profily (nebo dal noví uživatelům trvalý přístup)';
  end if;
  raise notice 'OK profily nových uživatelů bez trvalého přístupu';
end $$;

-- ---------------------------------------------------------------- A bez platby: zamčeno
select pg_temp.jako('00000000-0000-4000-8000-0000000000a1');
do $$
begin
  if public.ma_pristup() then raise exception 'CHYBA: nezaplacený A má přístup'; end if;
  raise notice 'OK A bez platby: ma_pristup() = false';
  begin
    insert into public.projekty (id, nazev) values ('rlstest1', 'zamceno');
    raise exception 'CHYBA: nezaplacený A vložil projekt';
  exception when insufficient_privilege then raise notice 'OK A bez platby: vložení projektu odmítnuto (RLS)';
  end;
  begin
    insert into public.operace (id, typ) values ('rlstest-op', 'test');
    raise exception 'CHYBA: nezaplacený A vložil operaci';
  exception when insufficient_privilege then raise notice 'OK A bez platby: vložení operace odmítnuto (RLS)';
  end;
  begin
    insert into storage.objects (bucket_id, name) values ('vykresy', '00000000-0000-4000-8000-0000000000a1/rlstest1/list.png');
    raise exception 'CHYBA: nezaplacený A nahrál soubor do Storage';
  exception when insufficient_privilege then raise notice 'OK A bez platby: zápis do Storage odmítnut (RLS)';
  end;
  begin
    insert into public.platby (user_id, vs, castka) values (auth.uid(), '1234567890', 1);
    raise exception 'CHYBA: A si sám vložil platbu';
  exception when insufficient_privilege then raise notice 'OK A nesmí vložit platbu';
  end;
  begin
    perform public.platba_zalozit(auth.uid());
    raise exception 'CHYBA: A smí volat platba_zalozit';
  exception when insufficient_privilege then raise notice 'OK A nesmí volat platba_zalozit (jen service role)';
  end;
  begin
    perform public.platby_cekajici();
    raise exception 'CHYBA: A vidí čekající platby';
  exception when insufficient_privilege then raise notice 'OK A není správce: platby_cekajici odmítnuto';
  end;
  begin
    update public.profily set trvaly_pristup = true where user_id = auth.uid();
    raise exception 'CHYBA: A si zapnul trvalý přístup';
  exception when insufficient_privilege then raise notice 'OK A si nemůže zapnout trvalý přístup';
  end;
end $$;
reset role;

-- ---------------------------------------------------------------- service role (Edge Function zalozit-platbu) založí platby
select pg_temp.jako(null, 'service_role');
create temp table t_vs as
  select (public.platba_zalozit('00000000-0000-4000-8000-0000000000a1')).vs as vs_a,
         (public.platba_zalozit('00000000-0000-4000-8000-0000000000b2')).vs as vs_b;
do $$
declare a text; b text; a2 text;
begin
  select vs_a, vs_b into a, b from t_vs;
  a2 := (public.platba_zalozit('00000000-0000-4000-8000-0000000000a1')).vs;
  if a !~ '^[1-9][0-9]{9}$' or b !~ '^[1-9][0-9]{9}$' or a = b then raise exception 'CHYBA: VS % / %', a, b; end if;
  if a2 <> a then raise exception 'CHYBA: druhé založení dalo jiný VS (% ≠ %)', a2, a; end if;
  raise notice 'OK VS 10 číslic, různé pro A a B, čekající platba se vrací se stejným VS';
end $$;
grant select on t_vs to authenticated;
reset role;

-- ---------------------------------------------------------------- A vidí jen svou platbu a nesmí ji přepnout
select pg_temp.jako('00000000-0000-4000-8000-0000000000a1');
do $$
begin
  if (select count(*) from public.platby) <> 1 then raise exception 'CHYBA: A vidí % plateb (má vidět jen svou)', (select count(*) from public.platby); end if;
  raise notice 'OK A vidí jen svou platbu';
  begin
    update public.platby set stav = 'zaplaceno', zaplaceno_at = now(), zdroj_overeni = 'rucne';
    raise exception 'CHYBA: A přepnul stav platby';
  exception when insufficient_privilege then raise notice 'OK A nesmí měnit stav platby';
  end;
  begin
    perform public.platba_potvrdit((select id from public.platby limit 1));
    raise exception 'CHYBA: A si potvrdil platbu';
  exception when insufficient_privilege then raise notice 'OK A si nemůže platbu potvrdit (jen správce)';
  end;
  if (public.stav_pristupu()->>'pristup')::boolean or public.stav_pristupu()->'platba'->>'stav' <> 'ceka' then
    raise exception 'CHYBA: stav_pristupu %', public.stav_pristupu();
  end if;
  raise notice 'OK stav_pristupu: zamčeno, platba čeká';
end $$;
reset role;

-- ---------------------------------------------------------------- banka: service role přepne A na zaplaceno
select pg_temp.jako(null, 'service_role');
update public.platby set stav = 'zaplaceno', zdroj_overeni = 'banka', bankovni_id = 'RLS-TEST-1'
  where vs = (select vs_a from t_vs) and stav = 'ceka';
do $$
declare prosla boolean;
begin
  if (select zaplaceno_at from public.platby where vs = (select vs_a from t_vs)) is null then raise exception 'CHYBA: trigger nedoplnil zaplaceno_at'; end if;
  raise notice 'OK service role přepnula platbu A na zaplaceno (zaplaceno_at doplněno)';
  begin
    update public.platby set stav = 'zaplaceno', zdroj_overeni = 'banka', bankovni_id = 'RLS-TEST-1' where vs = (select vs_b from t_vs);
    raise exception 'CHYBA: stejný bankovní pohyb započten dvakrát';
  exception when unique_violation then raise notice 'OK stejné bankovni_id nejde započíst podruhé';
  end;
  prosla := true;
  begin
    update public.platby set castka = 1 where vs = (select vs_a from t_vs);
  exception when raise_exception then prosla := false;
  end;
  if prosla then raise exception 'CHYBA: částka zaplacené platby změněna'; end if;
  raise notice 'OK částka/VS se po založení nemění';
  if not public.ma_pristup('00000000-0000-4000-8000-0000000000a1') then raise exception 'CHYBA: service role nevidí přístup A'; end if;
  raise notice 'OK ma_pristup(uzivatel) pro service role';
end $$;
reset role;

-- ---------------------------------------------------------------- A po zaplacení: data jdou, B dál zamčený
select pg_temp.jako('00000000-0000-4000-8000-0000000000a1');
do $$
begin
  if not public.ma_pristup() then raise exception 'CHYBA: zaplacený A nemá přístup'; end if;
  insert into public.projekty (id, nazev) values ('rlstest1', 'zaplaceno');
  insert into storage.objects (bucket_id, name) values ('vykresy', '00000000-0000-4000-8000-0000000000a1/rlstest1/list.png');
  if (select count(*) from public.projekty where id = 'rlstest1') <> 1 then raise exception 'CHYBA: A nepřečte svůj projekt'; end if;
  raise notice 'OK A po zaplacení: projekt i soubor ve Storage zapsán a přečten';
  begin
    insert into storage.objects (bucket_id, name) values ('vykresy', '00000000-0000-4000-8000-0000000000b2/cizi/list.png');
    raise exception 'CHYBA: A zapsal do cizí složky';
  exception when insufficient_privilege then raise notice 'OK A nesmí do složky jiného uživatele';
  end;
end $$;
reset role;
select pg_temp.jako('00000000-0000-4000-8000-0000000000b2');
do $$
begin
  if public.ma_pristup() then raise exception 'CHYBA: B má přístup bez platby'; end if;
  if (select count(*) from public.projekty) <> 0 then raise exception 'CHYBA: B vidí cizí projekty'; end if;
  if public.ma_pristup('00000000-0000-4000-8000-0000000000a1') then raise exception 'CHYBA: B zjistil stav přístupu A'; end if;
  raise notice 'OK B dál zamčený, cizí data ani cizí přístup nevidí';
end $$;
reset role;

-- ---------------------------------------------------------------- správce C ručně potvrdí B
select pg_temp.jako('00000000-0000-4000-8000-0000000000c3');
do $$
declare pid uuid;
begin
  select id into pid from public.platby_cekajici() where vs = (select vs_b from t_vs);
  if pid is null then raise exception 'CHYBA: správce nevidí čekající platbu B'; end if;
  perform public.platba_potvrdit(pid);
  if (select zdroj_overeni || '/' || potvrdil::text from public.platby where id = pid) <> 'rucne/00000000-0000-4000-8000-0000000000c3' then
    raise exception 'CHYBA: ruční potvrzení nezapsalo zdroj/správce';
  end if;
  raise notice 'OK správce vidí čekající platbu a ručně ji potvrdil';
end $$;
reset role;
select pg_temp.jako('00000000-0000-4000-8000-0000000000b2');
do $$ begin
  if not public.ma_pristup() then raise exception 'CHYBA: B po ručním potvrzení nemá přístup'; end if;
  raise notice 'OK B po ručním potvrzení odemčený';
end $$;
reset role;

-- ---------------------------------------------------------------- platnost ve dnech (roční varianta)
update public.nastaveni set platnost_dni = 365 where id;
update public.platby set zaplaceno_at = now() - interval '400 days' where vs = (select vs_a from t_vs);
select pg_temp.jako('00000000-0000-4000-8000-0000000000a1');
do $$ begin
  if public.ma_pristup() then raise exception 'CHYBA: platba starší než platnost dál odemyká'; end if;
  if (select count(*) from public.projekty) <> 0 then raise exception 'CHYBA: po vypršení platnosti jsou data vidět'; end if;
  raise notice 'OK platnost 365 dní: po 400 dnech zamčeno i na úrovni RLS';
end $$;
reset role;

select 'VŠE PROŠLO – změny se teď vrátí (rollback)' as vysledek;
rollback;
