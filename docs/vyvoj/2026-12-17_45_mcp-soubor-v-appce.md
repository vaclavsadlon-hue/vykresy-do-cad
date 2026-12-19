# 45 – Instalační soubor MCP ke stažení v appce

Datum: 2026-12-17 · větev `claude/mcp-soubor-appka-463bb2` · vedlejší session (sdílené soubory slučuje hlavní)

## Cíl
V appce jde stáhnout instalační soubor `NASTAVENI_AUTOCAD_MCP.md` (zápis 41). Soubor se vloží do libovolného Claude Code
a ten sám nastaví MCP server `vykresy-autocad`: místní znalosti, učení, doporučení Desktop Commanderu a styl kanceláře.

Styl kanceláře je naučený z projektů uživatele, proto nesmí do veřejného repa ani na GitHub Pages.
**Rozhodnutí (uživatel potvrdil 2026-12-17): plná verze se stylem jen pro zaplacené účty, ostatní dostanou obecnou verzi.**

## Návrh
| část | kde leží | kdo ji dostane |
|---|---|---|
| obecná verze `autocad/NASTAVENI_AUTOCAD_MCP_obecne.md` | repo, GitHub Pages, cache service workeru (offline) | každý |
| plná verze `NASTAVENI_AUTOCAD_MCP.md` (obecná + styl v kroku 6) | soukromý bucket Supabase Storage `soukrome/NASTAVENI_AUTOCAD_MCP.md` | účet s `ma_pristup(auth.uid())` |

## Postup
1. **Rozdělení souboru.** Původní soubor (18 638 B, hlavní složka projektu, v `.gitignore`) má styl jen v kroku 6:
   blok a) `styl_kancelare.json` (hladiny, kótovací styly, písma z 11 DWG kanceláře) a blok b) `styl-kancelare.md`.
   Zbytek (kroky 0–5, 7–9) je obecný. V obecné verzi:
   - krok 6 má jen a) `zkusenosti.md` a c) `CLAUDE.md` s pravidly učení; b) říká, že styl tu není, a jak ho doplnit
     (plná verze z appky, nebo `nastroje/uceni/uceni.py styl` jen na výslovné přání);
   - pravidla v `CLAUDE.md` čtou `styl-kancelare` jen „pokud existuje“ a při první zvyklosti kanceláře ho založí;
   - krok 7.5 (zkouška se stylem) se dělá jen, když `styl_kancelare.json` ve znalostech je;
   - pryč jsou konkrétní hladiny, kóty a „11 DWG kanceláře“. Osobní údaje ani cesty k PC uživatele v souboru nejsou
     (zůstává adresa veřejného repa, ta je pro instalaci potřeba).
2. **Soukromý bucket a politika.** `supabase/migrace/20261217_09_soukrome_mcp_soubor.sql` (číslo 09, aby šla po
   migracích souběžných sessions):
   ```sql
   insert into storage.buckets (id, name, public, file_size_limit)
   values ('soukrome', 'soukrome', false, 5242880)
   on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit;

   drop policy if exists soukrome_cteni_s_pristupem on storage.objects;
   create policy soukrome_cteni_s_pristupem on storage.objects for select to authenticated
     using (bucket_id = 'soukrome' and public.ma_pristup((select auth.uid())));
   ```
   **Závisí na `public.ma_pristup(uzivatel uuid default auth.uid()) returns boolean`** ze souběžné session
   „Registrace s platbou 500 Kč“ (migrace `20261217_04_registrace_platby.sql`, signaturu potvrdila ta session).
   Politika volá funkci pozičně, název parametru `uzivatel` proto nevadí. Spustit až po migraci 04, jinak `create policy` skončí chybou „function does not exist“.
   Insert/update/delete pro klienty politika nemá, takže nahrávat jde jen service klíčem. `createSignedUrl` potřebuje
   právo select, takže bez přístupu Storage vrátí „Object not found“ (400) a odkaz nevydá.
3. **cloud.js – jen malé samostatné doplňky (pozor při slučování se session „Registrace s platbou“):**
   - `supabaseBackend().signedUrlSoukrome(path, s, name)`: `sb.storage.from('soukrome').createSignedUrl`;
   - `fakeBackend().signedUrlSoukrome(path)`: **zástupné `ma_pristup`**. Rozhoduje `F.maPristup` (true/false),
     jinak řádek v testovací tabulce `platby` s `user_id` = já a `zaplaceno === true` nebo `stav` `zaplaceno`/`potvrzeno`.
     Bez přístupu hází 400 „Object not found“ jako Storage. Plus `_putSoukrome(path, blob)` pro testy.
     Až session „Registrace“ přidá vlastní zástupné `ma_pristup` do falešného backendu, sloučit do jedné funkce;
   - nový blok `mcpSouborUrl()` na konci (export ve `return`): vrací `{url}`, nebo `{url: null, duvod}`
     s důvodem `ucet` / `offline` / `pristup` / `sit`.
   Do zámku appky ani do migrací tabulky `platby` jsem nesahal.
4. **Appka:** karta „AutoCAD přes Claude Code“ v Nastavení pod Stylem kanceláře (`index.html` `#mcpCard`,
   obsluha v `js/app.js`, blok „[zápis 45]“). Karta je v Nastavení, ne v Exportu, protože nezávisí na otevřeném projektu.
   - Tlačítko „Stáhnout nastavení MCP pro Claude Code“. Přihlášený účet s přístupem stáhne plnou verzi
     (signed URL na 600 s → `fetch` → `Img.download`). Ostatní stáhnou obecnou verzi `autocad/NASTAVENI_AUTOCAD_MCP_obecne.md`
     a dostanou vysvětlení podle důvodu (styl je pro zaplacené / účet ho nemá / bez internetu / chyba spojení).
     Obě verze se ukládají jako `NASTAVENI_AUTOCAD_MCP.md`, protože soubor se tak sám v textu jmenuje.
   - Pod tlačítkem je krátký návod ve 3 bodech: otevřít Claude Code, přetáhnout soubor a napsat „postupuj podle tohoto souboru“.
   - Každé stažení zapíše operaci `mcp_soubor` (verze, důvod, velikost), bez projektu.
   - Kartu jsem kontroloval ve vestavěném prohlížeči (snímek do repa nepřikládám).
5. **Offline:** `sw.js` APP_FILES má `autocad/NASTAVENI_AUTOCAD_MCP_obecne.md`. Ověřeno: cache `vykresy-app-v28-…`
   obsahuje soubor (14 414 znaků). `.nojekyll` v repu je, takže GitHub Pages pošle .md tak, jak je.
6. **Nahrání plné verze dělá uživatel:** `nastroje/nahraj_mcp_soubor.py` (jen stdlib). Klíč čte jen z proměnné
   `SUPABASE_SERVICE_KEY`, nikam ho neukládá ani nevypisuje, odmítne publishable klíč. Před nahráním kontroluje soubor:
   UTF-8, je to instalační soubor, není to obecná verze z repa, obsahuje styl, do 5 MB. Bucket založí jako soukromý.
   Když existuje a je veřejný, nic nenahraje. Po nahrání stáhne soubor přes podepsaný odkaz a porovná bajty.
   Slepá ulička: výpis s „→“ padal na konzoli cp1250, proto `reconfigure(errors="replace")`.
7. **Verze:** `python nastroje/zvys_verze.py --zaklad origin/main --nazev mcp-soubor` → `sw.js` `v28-2026-12-17-mcp-soubor`,
   `style.css?v=11`, `cloud.js?v=6`, `app.js?v=21`.

## Postup pro uživatele (nahrání plné verze)
1. V Supabase → SQL Editor spustit migraci „Registrace s platbou“ (zakládá `ma_pristup`) a pak
   `supabase/migrace/20261217_09_soukrome_mcp_soubor.sql`.
2. Supabase → Project Settings → API Keys → zkopírovat **secret** (service_role) klíč. Nikam ho neukládat.
3. V PowerShellu v kořeni projektu:
   ```powershell
   $env:SUPABASE_SERVICE_KEY = "<secret klíč>"
   python nastroje/nahraj_mcp_soubor.py "C:\Users\<jméno>\Desktop\Terky mamka appka\NASTAVENI_AUTOCAD_MCP.md"
   Remove-Item Env:SUPABASE_SERVICE_KEY
   ```
   Skript vypíše „Ověřeno: podepsaný odkaz vrací stejný soubor“. Napřed jde zkusit `--zkouska` (nic nenahraje).
4. Po každé změně plné verze (třeba nový styl kanceláře) krok 3 zopakovat, přepíše starší verzi.

## Výsledky
- **Test v appce `nastroje/test_mcp_soubor.js`** (`?cloud=fake`, přidán do `nastroje/ci_appka.py` jako `mcp_soubor`):
  **18/18 OK**. Ověřuje tlačítko a návod, obsah obecné verze (kroky 0–9, bez stylu, bez cest k PC), APP_FILES,
  nepřihlášený → obecná, účet bez přístupu → odkaz se nevydá a stáhne se obecná, zaplacený řádek v `platby` → plná,
  `F.maPristup` false/true, výpadek spojení → obecná s vysvětlením. Zkušební plná verze v testu je vymyšlený text,
  ne skutečný styl.
- **Stávající testy:** historie, odolnost, úspora OK. `test_autocad_mcp.py` OK. `balik_cc` 22/23: padá kontrola
  „3 výřezy = AI.planTiles + AI.fitSide“ (některé výřezy bez strany). **Stejně padá i na kódu z origin/main**
  (ověřeno vrácením souborů appky), takže nesouvisí s touto prací. Nejspíš jde o jinou `tests/data/foto.jpg`
  (zkopírovaná z hlavní složky, `make_synthetic.py` tu nejde spustit bez cv2). Spolehlivost (20 min) jsem nespouštěl.
  Playwright tu nainstalovaný není, testy běžely ve vestavěném prohlížeči.
- **Obecná verze jako instalace** (scratchpad, skript vytáhne bloky ze souboru): klon repa jako `VykresyMCP`,
  složka `Vykresy\znalosti`, `.mcp.json` z kroku 5A, `zkusenosti.md` a `CLAUDE.md` z kroku 6. Server spuštěný přesně
  podle `.mcp.json`: **30 nástrojů**, `znalosti` ukazuje základ (`chyby`, `konvence-pudorysu`, `postup`, `vektorove-pdf`)
  i místní `zkusenosti`. `nakresli_dwg` se syntetickým modelem bez okna (AutoCAD 2027): **AUDIT 0 chyb, opraveno 0**,
  20/20 kót asociativních, 2/2 šrafy, asi 10 s. `tisk_pdf` → PDF 107 kB.

## Pro další práci
- Rozhodnutí potvrzené 2026-12-17: plná verze jen pro zaplacené (zapsat do ROZHODNUTI.md při sloučení).
- Sloučit s „Registrací s platbou“: zástupné `ma_pristup` ve falešném backendu sjednotit (moje kontroluje
  `stav = 'zaplaceno'` v `platby`, odpovídá jejich schématu). Text na kartě může po sloučení použít
  `Cloud.status().pristup` (true/false/null) a přímo říct, jestli se stáhne plná verze. Pořadí migrací: 04 → 09.
- Plná verze se teď udržuje ručně. Když se obecná verze změní, plnou je potřeba upravit stejně a nahrát znovu.
  Šlo by ji skládat skriptem z obecné verze a místního `styl_kancelare.json`.
- `balik_cc` kontrola výřezů: prověřit na čisté `tests/data/foto.jpg` z `make_synthetic.py` (v CI).

## Nasazení (dělá hlavní session po sloučení všech tří větví)
Na ostrém Supabase jsem nic nespustil. Udělal jsem jen čtecí kontrolu v SQL Editoru (2026-12-17):
`ma_pristup` 0, tabulka `platby` 0, bucket `soukrome` 0. Dashboard ten dotaz uložil jako „Untitled query“
mezi soukromé dotazy, jde smazat. Pořadí podle hlavní session:
1. migrace 04 (registrace, zámek přes RLS),
2. trvalý přístup pro stávající účet,
3. nasazení appky,
4. migrace 09 (bucket `soukrome`),
5. nahrání plné verze (`nastroje/nahraj_mcp_soubor.py`, nebo Storage v dashboardu).
