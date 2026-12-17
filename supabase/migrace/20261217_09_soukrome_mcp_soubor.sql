-- Výkresy do CAD – soukromý bucket „soukrome“ pro plnou verzi instalačního souboru MCP (zápis 45)
--
-- ZÁVISÍ NA funkci public.ma_pristup(uzivatel uuid default auth.uid()) returns boolean z migrace
-- 20261217_04_registrace_platby.sql (tabulka platby + zámek přes RLS). Tuto migraci spusťte AŽ PO NÍ – jinak create policy skončí chybou
-- „function public.ma_pristup(uuid) does not exist“. Idempotentní, nic nemaže kromě vlastních politik.
--
-- Co dělá:
--   * bucket soukrome (soukromý, limit 5 MB) – soubory do něj nahrává jen správce service klíčem
--     (nastroje/nahraj_mcp_soubor.py), service role RLS obchází;
--   * čtení (a tím i podepsaný odkaz createSignedUrl) jen přihlášený uživatel, který má přístup;
--   * insert / update / delete pro klienty žádná politika → zakázáno.
-- Soubor: soukrome/NASTAVENI_AUTOCAD_MCP.md (plná verze se stylem kanceláře).

insert into storage.buckets (id, name, public, file_size_limit)
values ('soukrome', 'soukrome', false, 5242880)
on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit;

drop policy if exists soukrome_cteni_s_pristupem on storage.objects;
create policy soukrome_cteni_s_pristupem on storage.objects for select to authenticated
  using (bucket_id = 'soukrome' and public.ma_pristup((select auth.uid())));
