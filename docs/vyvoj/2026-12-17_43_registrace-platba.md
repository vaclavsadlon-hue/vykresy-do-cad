# 2026-12-17 · 43 · Veřejná registrace s platbou 500 Kč a zámek appky

Vedlejší session „registrace-platba“ (větev `claude/registrace-platba-0ce15a`). Souběžně běží:
- „QR platba a ověření“: `js/platba_qr.js`, ověření plateb u ČS, Edge Function `overeni-platby`;
- „Soubor MCP v appce“: stažení instalačního souboru MCP jen pro uživatele, pro které platí `ma_pristup`.

## Cíl
- Kdokoli si založí účet e-mailem a heslem (s potvrzením e-mailu).
- Do zaplacení 500 Kč je appka zamčená, a to i v databázi (RLS), ne jen v UI.
- Po zaplacení se appka sama odemkne.
- Stávající společný účet funguje dál a má trvalý přístup.

## Výsledné řešení

### Databáze: `supabase/migrace/20261217_04_registrace_platby.sql`
Migrace je idempotentní a navazuje na 01–03.
- **`public.nastaveni`**: jeden řádek s otevřenými rozhodnutími, každé jde změnit jedním UPDATE.
  - `cena` 500 a `mena` 'CZK'.
  - `platnost_dni`: null znamená jednorázovou platbu navždy, 365 roční.
  - `doklad`: 'potvrzeni' (výchozí, bez dokladu) nebo 'faktura'.
  - `zprava`: zpráva pro příjemce v QR, výchozí 'Vykresy do CAD'.
  - Číst smí anon i authenticated, měnit jen SQL editor.
- **`public.profily`** má nové sloupce `trvaly_pristup` a `spravce`.
  - Trvalý přístup dostanou stávající účty **jen při přidání sloupce**. Opakované spuštění migrace ho nikomu dalšímu nedá.
  - Uživatel profil jen čte.
- **`novy_uzivatel()`** (trigger po registraci) teď vždy vytvoří platné a jedinečné jméno profilu z e-mailu: odstraní diakritiku i nepovolené znaky a doplní příponu. Dřív by registrace s e-mailem typu `Jan.Novák@…` nebo s obsazeným jménem spadla na kontrole `jmeno` nebo na unikátnosti.
- **`public.platby`**: domluvené schéma, viz níže, plus jeden sloupec navíc.
  - Unikátní index povoluje nejvýš jednu čekající platbu na uživatele.
  - Trigger `platby_hlidac`: `user_id`, `vs`, `castka` a `vytvoreno` se po založení nemění. Při přepnutí na zaplaceno doplní `zaplaceno_at`.
  - Kontrola: stav `zaplaceno` vyžaduje vyplněné `zaplaceno_at` i `zdroj_overeni`.
  - RLS: klient má jen SELECT. Uživatel vidí své řádky, správce všechny.
- **Funkce:**
  - `je_spravce()`.
  - `ma_pristup(uzivatel uuid default auth.uid())`: trvalý přístup, správce, nebo zaplacená platba v rámci platnosti. Stav cizího uživatele vrátí jen service role, správci nebo přímému spojení (SQL editor), jinak vrací false.
  - `stav_pristupu()`: JSON pro appku jedním voláním.
  - `platba_zalozit(uzivatel)`: smí ji volat jen `service_role`. VS je náhodné 10místné číslo, první číslice nesmí být 0. Čekající platba se vrací znovu se stejným VS. Když už je zaplaceno, vrací chybu `pristup_uz_je`. U roční platnosti jde novou platbu založit 30 dní před koncem.
  - Pro správce: `platby_cekajici()`, `platba_potvrdit(platba)`, `platba_zrusit(platba)`.
- **RLS dat appky:** politiky `vlastni` na projekty, skeny, cteni, vysledky a operace a 4 politiky bucketu `vykresy` teď vyžadují `user_id = auth.uid() AND ma_pristup()` v USING i WITH CHECK. Nezaplacený účet nic nepřečte ani nezapíše.
- Žádosti o přístup (`zadosti_o_pristup`) a `smazat_muj_ucet` se nemění.

#### Domluvené schéma `platby` (pro session „QR platba a ověření“)
`id uuid pk` · `user_id → auth.users` · `vs text unique` (10 číslic) · `castka numeric(10,2)` · `mena 'CZK'` ·
`stav 'ceka'|'zaplaceno'|'zruseno'` · `vytvoreno` · `zaplaceno_at` · `zdroj_overeni 'banka'|'rucne'` · `bankovni_id text unique`.

Odchylky od zadání (zapsané i ve sdílených poznámkách `registrace-platba.md`):
- **Navíc** je sloupec `potvrdil uuid`: správce, který platbu potvrdil ručně.
- Parametr funkce se jmenuje **`uzivatel`**, protože `user` je v Postgresu vyhrazené slovo. Volání: `ma_pristup(uzivatel uuid default auth.uid())`.
- Ověření z banky se service role: `update platby set stav='zaplaceno', zdroj_overeni='banka', bankovni_id=…, zaplaceno_at=… where vs=… and stav='ceka'`. Duplicitní `bankovni_id` skončí chybou `unique_violation`.

### Edge Function `supabase/functions/zalozit-platbu/index.ts`
- Volá ji přihlášený uživatel s JWT. Funkce ověří uživatele přes `/auth/v1/user`, odmítne nepotvrzený e-mail (403) a zavolá `platba_zalozit` se service role.
- Vrací `{platba_id, vs, castka, mena, stav, iban, cislo_uctu, zprava}`.
- IBAN a číslo účtu bere jen z tajemství `UCET_IBAN` a `UCET_CISLO`. Bez nich vrátí 500 „nenastaveno“. CORS volitelně omezí `APP_ORIGIN`.
- Číslo VS ani částku z požadavku nebere (požadavek ani nečte).

### Appka
- **`js/cloud.js`:**
  - Registrace e-mailem (`register(email, heslo)` → `{needsConfirm}`). Nastaví `emailRedirectTo` na adresu appky a `detectSessionInUrl: true`, takže po kliknutí na odkaz v e-mailu je uživatel rovnou přihlášený. Heslo musí mít aspoň 8 znaků.
  - Přihlášení e-mailem i jménem: jméno se převede na `<jmeno>@vykresy.local` jako u starých účtů. Nově umí `resendConfirm()` a české hlášky pro „Email not confirmed“ a „Signups not allowed“.
  - Stav přístupu je ve `status()`: `pristup` (true/false/null), `platba`, `pristupInfo` a `spravce`. Načítá se z `rpc stav_pristupu`. Poslední známý stav je v `localStorage['vykresy.pristup.<id>']` kvůli offline startu.
  - Zamčený účet nic nezařadí do fronty a fronta neběží. RLS by zápis stejně odmítla a takhle se nic nezahazuje.
  - Když přístup skončí během práce (403 / RLS), fronta zápis nezahodí, ověří stav a počká.
  - Do zaplacení se stav kontroluje sám každých `kontrolaPlatbySekund` (20 s), navíc při návratu do appky a po připojení k internetu.
  - Nové funkce: `zalozitPlatbu()` (Edge Function), `cekajiciPlatby()`, `potvrditPlatbu()` a `zrusitPlatbu()`.
  - Na serveru ještě není migrace (funkce `stav_pristupu` neexistuje, PGRST202) → appka zámek nevynucuje, aby se nové appka a stará databáze navzájem nezamkly. Data stejně chrání RLS.
  - **Falešný backend** (`?cloud=fake`) se chová podle stejných pravidel:
    - účty s potvrzením e-mailu (mimo `@vykresy.local`), platby, nastavení, `ma_pristup` a RLS pro data i Storage;
    - tabulky platby, profily a nastaveni jsou jen ke čtení;
    - funkce `stav_pristupu`, `platby_cekajici`, `platba_potvrdit` a `platba_zrusit`;
    - testovací pomocníci `_potvrdit`, `_zaplatit` (= `overeni-platby`), `_odemknout`, `_spravce`, `_trvaly`, `_nastavit`, `_upravPlatbu` a `_zneplatnit`;
    - zápisy jdou za sebou (zámek), aby se souběžné zápisy do „tables“ nepřepisovaly;
    - `?fakedb=jmeno` vybere oddělenou testovací databázi i session.
- **`js/config.js`:** `registrace: false`. Zapnout až po migraci, viz NAVOD. Dál `kontrolaPlatbySekund: 20`. V `?cloud=fake` je registrace zapnutá vždy.
- **`index.html` / `js/app.js` / `css/style.css`:**
  - Přihlášení: pole „E-mail nebo jméno“, tlačítko **Nový účet** (jen když je registrace zapnutá) a **Poslat potvrzovací e-mail znovu**. Když je registrace zapnutá, „Požádat o přístup“ se skryje.
  - Karta **Platba za registraci** (`#acctPay`): přihlášený, ale nezaplacený účet je zamčený stejným překryvem jako nepřihlášený. Tlačítko **Zaplatit 500 Kč** ukáže údaje k platbě: QR, číslo účtu, IBAN, částku, VS s tlačítkem Kopírovat a zprávu. Dál jsou tu **Zkontrolovat platbu** a **Odhlásit**. Čekající platba z dřívějška se po přihlášení ukáže sama.
  - QR dodá `js/platba_qr.js`: appka ho načte dynamicky a zavolá `PlatbaQR.zobraz(el, {iban, castka, vs, zprava})`. Dokud soubor neexistuje, zobrazí se zástupný blok „QR kód tu zatím není – zadejte platbu ručně…“. Do `index.html` ani do `APP_FILES` v `sw.js` jsem ho schválně nepřidal, protože chybějící soubor by rozbil instalaci service workeru. **Při sloučení s QR session** ho přidat do `APP_FILES` (a klidně i jako `<script>`).
  - Po odemčení se ukáže hláška „Platba přijata – appka je odemčená. Děkujeme!“. V Účtu je řádek s potvrzením: datum, VS, částka a „platí natrvalo“, nebo „platí do“. U dokladu 'faktura' tam je „Fakturu posíláme e-mailem“.
  - Sekce **Správa plateb (správce)** v Účtu: seznam čekajících plateb (VS, částka, e-mail, čas) a tlačítko **Potvrdit platbu** s potvrzením.
  - „Smazat účet“ je vidět u registrovaných účtů, ale ne u společného účtu s trvalým přístupem.
- Verze: `python nastroje/zvys_verze.py --zaklad origin/main --nazev registrace` →
  `style.css?v=11`, `config.js?v=3`, `cloud.js?v=6`, `app.js?v=21` a `sw.js VERSION v28-2026-12-17-registrace`.

### Testy
- `nastroje/test_registrace.js`: nový test, v CI je pod názvem `registrace` (`index.html?cloud=fake&fakedb=registrace`).
- `tests/test_registrace_sql.py`: statická kontrola migrace (politiky, granty, funkce, tajemství, žádná čísla účtů v repu).
- `supabase/testy/rls_registrace.sql`: skutečný test RLS v Postgresu. Spouští se v SQL editoru Supabase v jedné transakci a na konci udělá rollback.
- `nastroje/test_spolehlivost.js` a `nastroje/test_balik_cc.js` po registraci testovacího účtu volají `Cloud._debug.odemknout()`, protože nový účet je teď zamčený. Spolehlivost zneplatňuje session přes `be._zneplatnit()` místo pevného klíče v localStorage.

## Naměřené výsledky (2026-12-17)
| test | výsledek |
|---|---|
| `nastroje/test_registrace.js` (prohlížeč, `?cloud=fake&fakedb=registrace`) | **41/41** |
| – automatické odemčení po `_zaplatit` (kontrola po 0,7 s v testu) | **628 ms**; v ostrém režimu nejvýš ~20 s po přepnutí stavu |
| `tests/test_registrace_sql.py` | **67/67** |
| `tests/run_all.py` (čerstvé `tests/data` z `make_synthetic.py`) | **PASS 6/6** (zdi 10–18 mm, otvory 25–34 mm, plochy 0,25–0,36 %, pokrytí 98,91–99,31 %, audit DXF 0 chyb); se staršími daty taky 6/6 |
| `nastroje/test_spolehlivost.js` (`?cloud=fake&fakedb=spol2`) | **33/33** |
| `nastroje/test_balik_cc.js` (`?cloud=fake&fakedb=balik3`) | **23/23** (se starými daty 22/23, viz slepé uličky) |
| `nastroje/test_historie.html` | VŠE PROŠLO (0 chyb) |
| `nastroje/test_odolnost.html` | **63/63** |
| `nastroje/test_uspora.html` | **28/28** |
| `nastroje/test_cteni.html` | **43/43** |
| `nastroje/test_fewshot.html` | VŠE PROŠLO |
| `supabase/testy/rls_registrace.sql` | **nespuštěno** (na PC není Postgres, na ostrý Supabase se nesahá); spustí majitel po migraci |

Snímky (mobil 375 px, tmavý režim): `snimky/43_registrace.jpg` a `snimky/43_platba_zamceno.jpg` (zástupný blok místo QR).

## Slepé uličky a poznámky
- **Sdílená testovací databáze:** první běhy testu selhávaly na ztracených platbách. V tabulkách falešného cloudu byly řádky `platby` s jiným tvarem (`{id, stav, castka, user_id}` bez VS). Do stejné IndexedDB `vykresy-fakecloud` na `localhost:8765` zřejmě v tu dobu psala jiná session a přepisovala celé „tables“. Pomohl parametr `?fakedb=` (oddělená DB a session) a zámek zápisů. V CI to nehrozí, protože každý test dostane čistý kontext.
- Ve `renderPay` jsem nejdřív přepsal `innerHTML` odstavce, který obsahoval `#payUser`. Při dalším vykreslení pak spadl TypeError a tlačítko „Zkontrolovat platbu“ se neukázalo. Opraveno.
- `kc()` už v app.js existoval (cena čtení v USD → Kč), proto se funkce pro platby jmenuje `czk()`.
- Ikona `lock` v `css/ikony.css` není, místo ní je `info`.
- **Python:** venv ze zadání je poškozený (chybí soubory PIL, `cv2.setNumThreads` a `ezdxf.version`) a systémový Python nemá numpy. Testy proto běžely na funkčním venvu jiné session (`…/s/179231783520/scratchpad/venv`, numpy 2.2.5, opencv 4.11.0, ezdxf 1.4.5). `tests/data` jsem zkopíroval z hlavní složky. Na Windows je potřeba `PYTHONUTF8=1`, jinak `run_all` spadne na dekódování výstupu.
- `test_balik_cc` se starým `tests/data/foto.jpg` z hlavní složky (7. 12. 17:44, starší než poslední změna `make_synthetic.py`) dvakrát selhal na kontrole „výřezy = planTiles + fitSide“: 2 výřezy bez strany. Po `make_synthetic.py` (funkčním venvem) prošel 23/23. Nesouvisí s registrací, šlo jen o zastaralá data.
- Dokud `js/platba_qr.js` neexistuje, dynamické načtení skončí v konzoli jednou chybou 404. Je to očekávané a appka pak ukáže zástupný blok.
- `nastroje/ci_appka.py` se lokálně spustit nedá, protože tu není nainstalovaný playwright (instalace jen se souhlasem). Stejné skripty proto běžely ručně v panelu prohlížeče. CI na GitHubu poběží po pushi.

## Bezpečnost a co zámek (ne)chrání
- Zámek drží databáze: data, Storage, platby a funkce. Klient z UI jen zobrazuje stav, zapsat stav nemůže (žádný grant) a nemůže si ani zavolat `platba_zalozit`.
- **Poctivě:** appka je veřejné statické PWA a Claude čte výkres přímo z telefonu s vlastním API klíčem uživatele. Kdo si stáhne repo, spustí appku i bez účtu. Platba tedy reálně chrání **cloudové účty a úložiště** a cokoli, co hlídá `ma_pristup` na serveru (např. soubor MCP z druhé session). Chránit by šlo i samotné čtení, jen by muselo jít přes Edge Function s klíčem majitele, a to je samostatné rozhodnutí.
- Žádné tajemství, číslo účtu ani e-mail majitele v repu nejsou. Ve falešném backendu je jen nulový testovací IBAN `CZ32 0000 0000 0000 0000 1234` a účet `1234/0000`. Hlídá to i `test_registrace_sql.py`.

## Otevřená rozhodnutí (výchozí hodnoty, změna jedním UPDATE v `public.nastaveni`)
- **Jednorázově, nebo ročně:** výchozí je jednorázově (`platnost_dni = null`), ročně je `365`.
- **Doklad:** výchozí je bez dokladu, jen potvrzení v appce (`doklad = 'potvrzeni'`). Varianta `'faktura'` změní jen text v appce, fakturu vystavuje majitel. Automatické faktury ani e-mail s potvrzením se nedělaly.
- Nově otevřené: **obchodní podmínky a GDPR** (souhlas při registraci placené služby), **vrácení peněz** a jestli z IČO / DIČ vzniká povinnost dokladu. To rozhoduje majitel.

## Navázání (pro hlavní session a majitele)
1. Sloučit s „QR platba a ověření“: `js/platba_qr.js` přidat do `APP_FILES` v `sw.js`. Ověřit, že `overeni-platby` přepíná `platby` podle schématu výše a vyplňuje `bankovni_id`.
2. Sloučit se „Soubor MCP v appce“: kontrola `ma_pristup` (parametr `uzivatel`).
3. Majitel podle NAVOD.md → „Nasazení registrace s platbou“:
   - spustí migraci a pak `supabase/testy/rls_registrace.sql`;
   - nastaví sebe jako správce;
   - zadá tajemství `UCET_IBAN` a `UCET_CISLO`;
   - nasadí `zalozit-platbu`;
   - zapne Confirm email, Site URL a Redirect URL a ideálně vlastní SMTP;
   - nakonec zapne „Allow new users to sign up“ a nastaví `registrace: true`.
4. Po nasazení na telefonu ověřit: registraci, odkaz z e-mailu (přihlásí rovnou), platbu skutečným převodem a odemčení do ~20 s po ověření.
