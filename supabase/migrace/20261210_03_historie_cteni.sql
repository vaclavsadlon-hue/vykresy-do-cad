-- Výkresy do CAD – historie čtení (verze) k projektu a účtu
-- Navazuje na 20261209_01_ucty_cloud.sql a 20261209_02_zadosti_o_pristup.sql. Jen přidává sloupce (nic nemaže, nic nepřepisuje), idempotentní.
--
-- Každé čtení je řádek v public.cteni (id = id čtení z klienta). Historie k němu přidává:
--   cislo        pořadí verze v projektu (#1, #2, …)
--   zdroj        cteni | test | docteni (jen vybrané výřezy) | slouceni (konsenzus více čtení) | import (čtení z doby před historií) | obnova
--   opravy       data výkresu po ručních opravách (vysledek zůstává tak, jak to Claude přečetl)
--   opravy_pocet počet ručních změn proti přečtenému
--   upozorneni   {cteni, nejista, rekonstrukce} – počty upozornění a nejistých míst
--   sken         {cesta, sha256, w, h, dpi, zdroj, velikost} – srovnaný list, ze kterého čtení vzniklo
--   slouceno_z   id verzí, ze kterých vznikla sloučená verze
--   pokryti      oblasti listu, které dočtení pokrylo ([{x0,y0,x1,y1}] v px listu); null = celý list
--   shoda        souhrn sloučení: N, agree, majority, conflict, single, kinds, uncertain (místa ke kontrole)
--   exporty      [{kdy, soubory, entit, chyb, opravy_pocet}] – exporty z této verze
-- Aktivní verze projektu = projekty.cteni_id (už existuje).
-- RLS: tabulka cteni už má politiku „vlastni“ (user_id = auth.uid()) – platí i pro nové sloupce.

alter table public.cteni add column if not exists cislo        int;
alter table public.cteni add column if not exists zdroj        text;
alter table public.cteni add column if not exists opravy       jsonb;
alter table public.cteni add column if not exists opravy_pocet int not null default 0;
alter table public.cteni add column if not exists upozorneni   jsonb;
alter table public.cteni add column if not exists sken         jsonb;
alter table public.cteni add column if not exists slouceno_z   jsonb;
alter table public.cteni add column if not exists pokryti      jsonb;
alter table public.cteni add column if not exists shoda        jsonb;
alter table public.cteni add column if not exists exporty      jsonb not null default '[]'::jsonb;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'cteni_zdroj_check' and conrelid = 'public.cteni'::regclass) then
    alter table public.cteni add constraint cteni_zdroj_check
      check (zdroj is null or zdroj in ('cteni', 'test', 'docteni', 'slouceni', 'import', 'obnova'));
  end if;
end $$;

-- přehled verzí projektu v pořadí
create index if not exists cteni_projekt_cislo on public.cteni (user_id, projekt_id, cislo);

-- jistota, že RLS je zapnuté i po případném ručním zásahu (no-op, pokud už je)
alter table public.cteni enable row level security;
