# 2026-12-17 · 43 · Veřejná registrace s platbou 500 Kč a zámek appky

Vedlejší session „registrace-platba“ (větev `claude/registrace-platba-0ce15a`). Souběžně běží:
- „QR platba a ověření“: `js/platba_qr.js`, ověření plateb u ČS, Edge Function `overeni-platby`;
- „Soubor MCP v appce“: stažení instalačního souboru MCP jen pro uživatele, pro které platí `ma_pristup`.

## Cíl
- Kdokoli si založí účet e-mailem a heslem (s potvrzením e-mailu).
- Do zaplacení 500 Kč je appka zamčená, a to i v databázi (RLS), ne jen v UI.
- Po zaplacení se appka sama odemkne.
- Vlastní účet majitele `terkymamka` funguje dál a má přístup zdarma. Ostatní účty platí (upřesnění hlavní session, viz část 2).
- Platba je **jednorázová, přístup navždy**: bez vypršení a bez upomínek.
- Po zaplacení se vystaví faktura PDF s číslem popořadě. Jde stáhnout, poslat e-mailem a sdílet (část 2).

## Výsledné řešení

### Databáze: `supabase/migrace/20261217_04_registrace_platby.sql`
Migrace je idempotentní, navazuje na 01–03 a celá běží v **jedné transakci** (`begin; … commit;`).
- **`public.nastaveni`**: jeden řádek s otevřenými rozhodnutími, každé jde změnit jedním UPDATE.
  - `cena` 500 a `mena` 'CZK'.
  - `platnost_dni`: null (výchozí) znamená jednorázovou platbu navždy. Číslo je jen volitelné nastavení pro případ, že by se to někdy změnilo.
  - `doklad`: 'faktura' (výchozí, faktura po zaplacení) nebo 'potvrzeni' (jen řádek v appce).
  - `dph_platce` (výchozí false = „Nejsem plátce DPH.“), `sazba_dph` 21 (jen pro plátce, cena je včetně DPH), `predmet` (text položky).
  - `zprava`: zpráva pro příjemce v QR, výchozí 'Vykresy do CAD'.
  - Číst smí anon i authenticated, měnit jen SQL editor.
- **`public.profily`** má nové sloupce `trvaly_pristup` (přístup zdarma), `spravce` a `fakturacni` (jsonb, nepovinné údaje odběratele).
  - Přístup zdarma dostane **jen účet terkymamka** (`terkymamka@vykresy.local`), a to ještě **před** změnou politik RLS. Když profil chybí, založí se. V kódu appky jméno účtu není, rozhoduje jen příznak v DB.
  - Na konci migrace je pojistka: když by terkymamka po migraci neměl `ma_pristup`, migrace skončí výjimkou a díky transakci se nezmění nic.
  - Příznak i správce nastavuje jen SQL editor / service role. Uživatel profil jen čte, fakturační údaje mění jen funkcí `nastav_fakturacni_udaje`.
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

## Část 2: faktura, jednorázová platba, přístup zdarma jen pro terkymamka

Hlavní session po prvním commitu (5f7be5c) předala za uživatele tři upřesnění:
1. **Faktura po zaplacení:** čísla popořadě, údaje prodávajícího (jméno, adresa, IČO, plátce DPH) z nastavení v Supabase, **ne z repa**. PDF ke stažení v appce a poslání e-mailem.
2. **Jednorázová platba, přístup navždy** (krátce padl i roční návrh, hned opravený zpět). Uživatel **není plátce DPH**, proto doklad bez DPH s větou „Nejsem plátce DPH.“. Nadpis „Faktura – daňový doklad“ jen pro plátce (nastavení).
3. **Přístup zdarma jen pro účet terkymamka**, přes příznak v DB nastavený před zámkem ve stejné transakci. Ostatní účty, i staré, platí.

> **Náležitosti faktury musí uživatel ověřit s účetní** (povinné údaje, zápis v rejstříku, číslování řad, archivace,
> jestli stačí faktura bez DPH, případně evidence tržeb). Appka jen vyplní šablonu podle nastavení. Žádná kontrola
> v testech nenahrazuje posouzení účetní.

### Databáze (doplněno do migrace 04)
- **`public.prodavajici`** (jeden řádek): jmeno, adresa, ico (8 číslic), dic (jen plátce), rejstrik, email. RLS bez politik a bez práv klienta. Vyplní ho majitel v SQL editoru (NAVOD bod 10). V migraci ani v repu žádné údaje nejsou.
- **`public.doklady_rada`** (rok → poslední číslo) a **`public.doklady`**: `cislo` = RRRR + pořadí na 4 místa (`20260001`), `unique (rok, poradi)`, `platba_id unique … on delete set null`, `user_id … on delete set null`. Doklad tak zůstane i po smazání účtu, kvůli archivaci. Uloží se i kopie údajů prodávajícího a odběratele v okamžiku vystavení, pozdější změna doklad nezmění. Klient doklad jen čte (vlastní, správce všechny).
- **`vystavit_doklad(platba)`** (jen service role): číslo bere z `doklady_rada` přes `insert … on conflict do update … returning`. Řádek řady zůstane zamčený do konce transakce, takže čísla jdou bez mezer i při souběhu. Bez údajů prodávajícího (u plátce i bez DIČ) vrátí null **dřív**, než sáhne na řadu, a číslo se nespotřebuje. Datum je v pásmu Europe/Prague.
- **Triggery `platby_doklad_upd` / `platby_doklad_ins`** (AFTER, při přechodu na `zaplaceno`): fungují pro banku (`overeni-platby`) i ruční potvrzení. Chyba dokladu se zachytí (`exception when others` → warning), **platba ani odemčení kvůli faktuře nikdy neselže**.
- `vystavit_chybejici_doklady()` (správce / SQL editor) doplní doklady k dřívějším platbám, např. když se údaje prodávajícího vyplní až po první platbě.
- `stav_pristupu()` navíc vrací `doklady` [{id, cislo, vystaveno}], `dph_platce` a `fakturacni`.
- **`public.platby_kontrola`** podle zadání session „QR platba a ověření“. Jediná změna: `platba_id … on delete set null`, aby smazání účtu nespadlo na cizím klíči. RLS bez politik, číst ji smí jen správce přes `platby_ke_kontrole()`, vyřešit přes `kontrola_vyresit(id, poznamka)`.

### PDF: `py/vykresy/doklad.py` + příkaz jádra `doklad_pdf`
- A4 přes vlastní `pdfout.Sheet` s vloženým českým písmem, takže text v PDF jde vyhledat (ToUnicode). Funguje v Pyodide bez nových knihoven.
- `kontrola(d)` odmítne doklad bez jména, adresy a IČO prodávajícího (u plátce i bez DIČ), bez čísla, data nebo částky.
- Neplátce: „Faktura“, „Nejsem plátce DPH.“, bez DUZP a DPH. Plátce: „Faktura – daňový doklad“, DIČ, DUZP, základ a DPH podle sazby.
- Vstupem je přímo řádek `public.doklady`. Appka PDF vyrobí až na požádání (nic se neukládá do Storage).
- Snímek: `snimky/43_faktura_neplatce.png` (smyšlené údaje).

### Appka
- V Účtu je pod řádkem o platbě seznam faktur s tlačítky **Stáhnout PDF**, **Poslat e-mailem** a **Sdílet** (`navigator.share` se souborem, když to telefon umí). Snímek `snimky/43_faktura_v_uctu.jpg`.
- Na kartě platby jsou nepovinné **Fakturační údaje** (jméno/firma, adresa, IČO, DIČ). Ukládají se přes `nastav_fakturacni_udaje`, která kontroluje IČO (8 číslic) a tvar DIČ.
- Texty: „Přístup: trvalý, zdarma.“ a „platí natrvalo“. Placený účet nemá nikde upomínku ani konec platnosti.
- `Cloud.doklady()`, `Cloud.dokladPdf(id)` (File), `Cloud.poslatDoklad(id)`, `Cloud.nastavFakturacni(udaje)`.
- QR: dynamické načtení teď nejdřív `js/lib/qrcode-generator.js` a pak `js/platba_qr.js` (pořadí podle QR session).

### Edge Function `supabase/functions/poslat-doklad/index.ts`
- Ověří JWT u `/auth/v1/user` a doklad čte **s JWT volajícího** (RLS pustí jen vlastní, service role se nepoužívá).
- Příjemce je vždy e-mail účtu, jiný zadat nejde. Účty `@vykresy.local` dostanou `bez_emailu`.
- PDF posílá appka (base64). Funkce kontroluje hlavičku `%PDF-` a velikost do 400 kB.
- Odesílá přes Resend (`RESEND_API_KEY`, `MAIL_FROM` na ověřené doméně, volitelně skrytá kopie `OWNER_EMAIL`). Bez tajemství vrátí `nenastaveno` a appka nabídne stažení.
- Proč posílá PDF klient: PDF umí jen Python jádro v telefonu. Server by potřeboval druhou implementaci PDF v Deno. Riziko je malé, protože e-mail jde jen na adresu účtu a obsahem je jen doklad, který volající stejně vidí.

### Zvažované a zamítnuté
- Faktura z Edge Function hned po zaplacení (bez kliknutí): vyžadovala by PDF v Deno a volání z `overeni-platby` (cizí soubor). Doklad se proto vystaví v DB triggerem, PDF a e-mail jsou na klik.
- Čísla z `sequence`: po rollbacku nechávají mezery. Řada v tabulce mezery nemá.
- Jméno `terkymamka` v kódu appky: zamítnuto podle zadání, rozhoduje jen `profily.trvaly_pristup`. Jméno je jen v migraci (jednorázové nastavení příznaku a pojistka).

## Naměřené výsledky (2026-12-17)
| test | výsledek |
|---|---|
| `nastroje/test_registrace.js` (prohlížeč, `?cloud=fake&fakedb=registrace4`), po části 2 | **55/55** (dříve 41/41) |
| – nové: faktura RRRRNNNN po zaplacení, druhý účet +1 bez mezer, cizí doklad nečitelný, PDF z Pythonu (%PDF, > 2 kB), e-mail jen na účet, fakturační údaje (špatné IČO odmítnuto), účet zdarma ani na okamžik bez karty platby či zámku (MutationObserver) | OK |
| `tests/test_doklad.py` (nový) | **16/16** (PDF neplátce 24 075 B, plátce 25 201 B) |
| – automatické odemčení po `_zaplatit` (kontrola po 0,7 s v testu) | **628 ms**; v ostrém režimu nejvýš ~20 s po přepnutí stavu |
| `tests/test_registrace_sql.py` | **109/109** (dříve 67/67; nově transakce, terkymamka před zámkem + pojistka, doklady, prodavajici, platby_kontrola, poslat-doklad) |
| `tests/run_all.py` (čerstvé `tests/data` z `make_synthetic.py`) | **PASS 6/6** (zdi 10–18 mm, otvory 25–34 mm, plochy 0,25–0,36 %, pokrytí 98,91–99,31 %, audit DXF 0 chyb); se staršími daty taky 6/6 |
| `nastroje/test_spolehlivost.js` (`?cloud=fake&fakedb=spol4`), po části 2 | **33/33** |
| `nastroje/test_balik_cc.js` (`?cloud=fake&fakedb=balik5`), po části 2 | **23/23** (se starými daty 22/23, viz slepé uličky) |
| `tests/run_all.py` po části 2 | **PASS 6/6** (stejná čísla jako výše) |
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

## Rozhodnutí a nastavení (změna jedním UPDATE v `public.nastaveni`)
- **Rozhodnuto (uživatel přes hlavní session):** platba je jednorázová a přístup platí navždy (`platnost_dni = null`). Číslo dnů zůstává jen jako volitelné nastavení.
- **Rozhodnuto:** uživatel není plátce DPH (`dph_platce = false`), faktura bez DPH s větou „Nejsem plátce DPH.“. Plátce je jen přepínač.
- **Rozhodnuto:** přístup zdarma má jen účet terkymamka (příznak `trvaly_pristup` v DB).
- Doklad: výchozí `'faktura'`, `'potvrzeni'` fakturu vypne.
- Otevřené pro majitele: **obchodní podmínky a GDPR** (souhlas při registraci placené služby), **vrácení peněz** a **náležitosti faktury s účetní**.

## Navázání (pro hlavní session a majitele)
1. Sloučit s „QR platba a ověření“: `js/lib/qrcode-generator.js` a `js/platba_qr.js` jsou v `APP_FILES` na jejich větvi (zde se načítají dynamicky, v tomto pořadí). `platby_kontrola` je už v migraci 04 (s `on delete set null`). Ověřit, že `overeni-platby` přepíná `platby` podle schématu výše a vyplňuje `bankovni_id`.
2. Sloučit se „Soubor MCP v appce“: kontrola `ma_pristup` (parametr `uzivatel`).
3. Majitel podle NAVOD.md → „Nasazení registrace s platbou“:
   - spustí migraci (sama nastaví terkymamka přístup zdarma před zámkem), hned potom migraci 09 ze session MCP, a pak `supabase/testy/rls_registrace.sql`;
   - vyplní `public.prodavajici` (bod 10) a nechá náležitosti faktury zkontrolovat účetní;
   - volitelně Resend + `poslat-doklad` (bod 11);
   - nastaví sebe jako správce;
   - zadá tajemství `UCET_IBAN` a `UCET_CISLO`;
   - nasadí `zalozit-platbu`;
   - zapne Confirm email, Site URL a Redirect URL a ideálně vlastní SMTP;
   - nakonec zapne „Allow new users to sign up“ a nastaví `registrace: true`.
4. Po nasazení na telefonu ověřit: registraci, odkaz z e-mailu (přihlásí rovnou), platbu skutečným převodem a odemčení do ~20 s po ověření.
