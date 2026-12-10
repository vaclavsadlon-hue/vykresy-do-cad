# 27 – Audit možností vylepšení a plán dalších sessions

Datum: 2026-12-10 · větev `claude/audit-vylepseni-b89b94` · vedlejší session, **jen audit a plán, žádná implementace**. Sdílené soubory (README, ROZHODNUTI, DALSI_PRACE) jsem neupravoval. Zápis sloučí hlavní session.

## Cíl
Projít appku v celé šíři: tok v telefonu, kvalitu čtení, výstup pro projektanty, druhy výkresů, techniku, bezpečnost, přístupnost a srovnání s jinými nástroji. Výsledkem je seřazený seznam návrhů a jejich rozdělení do balíků. Jeden balík odpovídá jedné budoucí session a u každého je vyznačeno, s čím se kříží v souborech.

**Probíhá jinde, tady se neřeší:**
- `ciste-prekresleni` (zápis 25): čisté překreslení do DXF, model výkresu jako JSON (`py/vykresy/model.py`, `docs/model-vykresu.md`), záložka „K potvrzení“, blokace exportu, `export_podklad`. Mění `reconstruct.py`, `dxfout.py`, `scan.py`, `api.py`, `index.html`, `js/app.js`, `css/style.css`, `sw.js`, `js/worker.js` a `js/pyrt.js`. Větev `claude/ciste-prekresleni-b320a7`, zatím nesloučená.
- `autocad-mcp` (zápis 26): AutoCAD kreslí výkres sám (AutoLISP přes `accoreconsole`, MCP server, COM) a ukládá DWG. Kód je ve složce `autocad/`, zatím necommitnutý.

## Postup
1. Prošel jsem zápisy 01–24, `DALSI_PRACE.md` a poznámky sesterských sessions. Zápis 25 jsem četl z větve `ciste-prekresleni` a zápis 26 z pracovní složky `autocad-mcp`.
2. Kód:
   - `js/ai.js`: schéma, prompt, průchody, ceny, chyby
   - `js/app.js`, `js/cloud.js`, `js/errlog.js`, `js/img.js`, `js/store.js`
   - `sw.js`, `js/worker.js`, `index.html`
   - `supabase/migrace/*.sql`, `supabase/functions/zadost-o-pristup/index.ts`
   - `docs/knowhow/druhy-vykresu/pro-dxf.md`, `NAVOD.md`
3. Appku jsem spustil přes dev server `app` (port 8765) s `?cloud=fake` a prošel ji v mobilním zobrazení 375×812: Projekty, otevření projektu, Kontrola, Kóty, Export a Nastavení. Změřil jsem úložiště a cache a prošel errlog.
4. Testy jádra (`tests/run_all.py`) **na tomto PC neproběhly**: Python 3.12 v `%LOCALAPPDATA%\Programs\Python\Python312` nemá `cv2`, `ezdxf` ani `numpy`, padá už `make_synthetic.py` (`ModuleNotFoundError: cv2`). Instalovat jsem nesměl. Čísla přesnosti proto přebírám ze zápisu 25 (run_all 6/6, zdi 10–18 mm, plochy ≤ 0,36 %). Testy appky v prohlížeči (`nastroje/test_spolehlivost.js` apod.) potřebují `tests/data/foto.jpg`, které vyrábí stejný skript, takže také neproběhly. Proto návrh **D (CI)**.
5. Web: Scan2CAD, Polycam Floor Plan Digitizer, Cadbull AI image-to-DWG, výzkum převodu skenovaného půdorysu na IFC/BIM (odkazy na konci).

## Co jsem naměřil a zjistil

### Tok v telefonu (`?cloud=fake`, 375×812)
- **Úvodní obrazovka** nabízí 4 způsoby vstupu (Vyfotit list, Detailní sken z více fotek, Průjezd zblízka, Z galerie / PDF / zálohy). Nový uživatel neví, který zvolit. Průvodce prvním použitím chybí a pojem „projekt“ (název, více listů) se zakládá až skenem.
- **Otevření uloženého projektu** spustí blokující okno „Převádím tahy na čáry a oblouky…“ (vektorizace), a to při každém otevření, bez odhadu času. Zápis 25 vektorizaci ve výchozím stavu vypíná (`settingsVer 3`), po sloučení se to zlepší. Pořád ale platí, že se při otevření něco přepočítává.
- **Kontrola:**
  - Náhled listu je na 375 px malý a značky (čísla upozornění, kóty, místnosti) se na sobě překrývají.
  - Záložky Upozornění / Kóty / Texty / Místnosti / Verze přetékají vpravo („Verze“ je mimo obrazovku) a nic nenaznačuje, že jdou posouvat.
  - Opravit jde jen čísla kót, texty a místnosti. **Geometrii nejde upravit vůbec**: zeď posunout ani smazat, otvor přidat, tloušťku změnit nejde.
- **Export:** volby obrázku a balení jsou srozumitelné, odkaz ke stažení i ZIP fungují. Pro projektanta tu chybí „PDF k tisku“ a náhled, jak bude výkres vypadat v AutoCADu.
- **Nastavení:**
  - Je tu 7 technických voleb (model, pečlivost, výřezy, způsob čtení, úspora, odeslání, vektorizace) a v produkci viditelná sekce „Testování“ a „Diagnostika skenování“. Pro projektanta je to příliš mnoho.
  - Odhad pro A3: **25 požadavků, 242 tis. vstupních a 243 tis. výstupních tokenů, 17–31 min, ≈ $5,3 (121 Kč)**. Skutečné čtení zatím nikdo nezměřil (zápis 16).
- **API klíč:** každý uživatel potřebuje vlastní klíč Anthropic (console.anthropic.com). Pro projektanta je to největší bariéra. Klíč leží v `localStorage` (`vykresy.settings.apiKey`).
- **Úložiště:**
  - Obsazeno 50,7 MB z 2 633 MB.
  - Cache aplikace má 66 souborů a 1,8 MB, cache CDN (Pyodide, opencv, ezdxf) 13 souborů a 30,1 MB.
  - `navigator.storage.persisted()` = false v prohlížeči na PC. Appka o trvalé úložiště žádá (`Store.persist`), na iOS to ale nelze vynutit, takže projekty bez cloudu může systém smazat.
- **Errlog:** 26 záznamů, všechny z testů spolehlivosti (simulované pády, plné úložiště, souběh karet, vypršení přihlášení). Žádné neočekávané chyby. Záznamy se posílají do cloudu (`errlog.js:57`), přehled pro správce ale není.
- **PDF:** načte se jen první strana (`img.js:84`), přestože se zjistí `numPages`. Vícestránková PDF (sada výkresů) se tedy ztratí.

### Kvalita čtení a geometrie
- Prompt v `js/ai.js` je kvalitní a podrobný (ČSN, jednotky, nečitelná místa „nehádej potichu“, věcná kontrola ze zápisu 20). Průchody jsou `overview`, `geom`, `dims`, `text`, `all` a `check`. Hloubka: rychlé, důkladné (výchozí) nebo nejdetailnější. Výřezy mají „auto“ ≈ 105 mm papíru na výřez a překryv ≥ 12 mm.
- **Hlavní riziko: celý koncept nikdy neproběhl se skutečným voláním Claude na skutečném výkresu.** IMG_3255 v zápisu 25 má ručně přepsané čtení. Cena, doba, chybovost dvojitého čtení a přesnost kót na reálném papíře jsou neznámé. Všechna čísla „6/6“ pocházejí ze syntetiky.
- Výstup tvoří 90 % ceny (zápis 16). Levnější cesty jsou dávka (−50 %, už existuje), Sonnet místo Opus (−50 %), nižší effort pro průchod `check` a nečíst znovu výřezy, které obě čtení přečetla shodně. Měřit to jde teprve s klíčem.
- Strukturovaný výstup (tool use / JSON schema) byl v zápisu 06 odmítnut kvůli velikosti schématu. Šablona a oprava JSON fungují, `salvageJson` zachrání i useknutou odpověď. Dokud se neměří chybovost, neměnit.
- Rozšíření schématu je dohodnuté (DALSI_PRACE, zápisy 19 a 20), ale zatím neudělané: `drawing.type`, `views[]` s vlastním měřítkem, `not_to_scale`, nové `lines.kind`, šrafy, údaje oken.

### Výstup pro projektanty
- Čistý DXF (zápis 25) a DWG kreslený AutoCADem (zápis 26) řeší jádro problému. Tady jen navazující věci:
  - **PDF k tisku** (A3 z rozvržení): projektant chce okamžitě vidět a vytisknout, i bez AutoCADu.
  - **Šablona kanceláře:** vlastní názvy hladin, barvy, tloušťky, styl kót a razítko (mapování na DWT). Bez toho projektant každý výkres předělává na svůj standard.
  - **Více listů a pater v projektu:** společné osy, výškový systém, razítko, jeden DWG s více rozvrženími. V DALSI_PRACE vedeno jako nápad.
  - **IFC/BIM:** komerční nástroj, který převádí sken půdorysu přímo na IFC, jsem nenašel, existují jen výzkumné pipeline. Z modelu výkresu (zdi s osou, tloušťkou a výškou, otvory) jde IFC zapsat přímo. Pro pasport a výměry je to užitečné, priorita je ale nízká, dokud není spolehlivý 2D výstup.
  - **SVG/PNG náhled:** levný vedlejší produkt PDF.

### Druhy výkresů
Know-how v `docs/knowhow/druhy-vykresu/` je hotové, implementováno je jen málo:
- **Hotovo:** hladiny TZB, stavů, krovu a výztuže a mapování několika `lines.kind` (zápis 19).
- **Chybí** (podle `pro-dxf.md` body 1–14 a `pro-cteni.md`):
  - čtení druhu výkresu a více obrazů na listu (`views`)
  - řezy a pohledy (výškové kóty jako hlavní osa, terén, skladby)
  - stavební úpravy (bourané / nové)
  - výztuž a výkres tvaru
  - krov
  - TZB podle profese
  - situace (kóty v m, desetinná čárka, `KOTY_M`)
  - podélné profily (dvě měřítka)
  - schémata bez měřítka (`not_to_scale`)

Pořadí podle četnosti u starých projektů: **řezy a pohledy → základy a výkres tvaru → stavební úpravy → krov → situace → TZB**.

### Spolehlivost, výkon a technika
- Spolehlivost čtení je důkladně ošetřená (zápisy 13 a 17): uložení zaplacené odpovědi, předběžná kontrola, zámek karet, záchrana při plném úložišti.
- **Žádné CI:** složka `.github/` neexistuje. Testy se pouštějí ručně a na tomto PC teď vůbec nejdou spustit (chybí balíčky). Při souběhu mnoha sessions je to největší technické riziko regresí.
- **`requirements.txt` chybí.** Verze jsou jen v `CLAUDE.md` a DALSI_PRACE.
- **Start Pyodide:**
  - Pyodide 0.28.3 s numpy a opencv-python se stahuje z jsdelivr. Ezdxf instaluje `micropip` z PyPI při každém startu, ze sítě, offline z cache (`sw.js` větev `pypi.org`).
  - První spuštění bez sítě nefunguje (pochopitelné).
  - Instalace ezdxf přes PyPI je při každém startu závislá na dostupnosti `pypi.org` (seznam verzí). Wheel ezdxf přibalený k appce by start zrychlil a zjednodušil.
- **CDN cache se nikdy nečistí:** `vykresy-cdn-v1` je pevná. Po změně verze Pyodide by zůstalo 30 MB staré cache.
- Zvyšování verzí (`PY_VERSION`, `?v=` u skriptů, `VERSION` v `sw.js`) je ruční a při slučování větví se opakovaně řeší (commit eab5435). Šlo by automatizovat skriptem nebo hashem v CI.

### Bezpečnost a soukromí
- **RLS:**
  - Všechny tabulky mají politiku `vlastni` (`user_id = auth.uid()`).
  - Storage je omezené na složku `auth.uid()`.
  - `anon` má odebraná práva.
  - `zadosti_o_pristup` je jen pro vkládání vybraných sloupců, s limity v triggeru (security definer).
  - `smazat_muj_ucet` je jen pro `authenticated`.
  - V migracích jsem díru nenašel. Supabase advisors (security / performance) jsem ze zákazu přístupu do ostrého projektu nespouštěl, patří do balíku I.
- **API klíč Anthropic v `localStorage`:** jakýkoli XSS nebo kompromitovaný skript z CDN by ho přečetl.
  - Supabase SDK má SRI (`integrity=`), dobře.
  - **Anthropic SDK** se ale načítá dynamickým `import()` z `cdn.jsdelivr.net/npm/@anthropic-ai/sdk@1.12.0/+esm` (`ai.js:17`). Ten se generuje na straně CDN a SRI na něj nejde.
  - **pdf.js** z cdnjs (`img.js:71`) je bez SRI.
  - **CSP** v `index.html` není.
  - Výpisy do `innerHTML` používají `esc()`, nebezpečné místo jsem nenašel.
- **Veřejné repo:** v `config.js` je jen publishable klíč (správně). Skutečné výkresy jsou v `.gitignore`. Testovací data reálných výkresů (`tests/data/real/`) jsou gitignorovaná.
- **Edge function `zadost-o-pristup`:**
  - Tajemství kontroluje porovnáním `!==`, ne v konstantním čase. Je to drobnost, webhook volá jen Supabase.
  - Funkce není nasazená (čeká na Resend), takže **žádost o přístup dnes majiteli nikdo nedoručí**. Zůstane jen v tabulce.
- **Soukromí:** výkres jde přímo do Anthropic (to je uvedené v Nastavení). Chybí krátké zásady zpracování (kam jdou data, jak dlouho se drží v Supabase, jak smazat). Pro projektanty pracující s cizími projekty je to potřeba.

### Přístupnost, vzhled, čeština, nápověda
- `<html lang="cs">`, `aria-live` u toastu a `prefers-reduced-motion` jsou v pořádku.
- **Zaškrtávátka „Vrstvy“** v Kontrole mají přístupný název „on“ (9×), čtečka nepřečte, o jakou vrstvu jde.
- Přetékající lišta záložek v Kontrole je bez naznačení posunu.
- `NAVOD.md` (132 řádků) nepopisuje nové věci ze zápisů 24 a 25: historii a verze, K potvrzení, podklad k překreslení, skript pro sken, DWG.
- Texty v appce jsou česky a srozumitelně. Technické pojmy („tokeny“, „výřezy“, „effort“) vidí koncový uživatel.

### Srovnání s existujícími nástroji
| nástroj | co dělá | co dělá lépe než my | převzít |
|---|---|---|---|
| **Scan2CAD** (desktop, placený) | raster → vektor, OCR do editovatelného textu, rozpoznání objektů, výstup DXF/DWG/PDF | čištění rastru (odšumění, srovnání, odstranění skvrn) jako samostatný krok s náhledem; trénovatelné OCR pro konkrétní písmo | krok „vyčistit sken“ s náhledem před čtením; ruční výběr oblasti „tohle čti / tohle ignoruj“ |
| **Polycam Floor Plan Digitizer**, **Cadbull AI**, FloorAI (web) | obrázek půdorysu → DWG/DXF s hladinami zdí, dveří, oken, místností | okamžitý výsledek a jednoduchost (1 tlačítko); editor výsledku v prohlížeči | **editor geometrie** v Kontrole (posun a smazání zdi, přidání otvoru); jeden doporučený způsob vstupu |
| **AutoCAD Raster Design** / WiseImage (hybridní úpravy) | práce se skenem přímo v CAD, rubber-sheeting (dorovnání podle bodů) | ruční dorovnání skenu podle známých bodů | dorovnání skenu podle 4+ bodů s kótou (doplněk ke `straighten`) |
| výzkum skenovaný půdorys → IFC (Gimenez 2016, novější práce) | 2D plán → 3D model IFC | 3D a BIM | export IFC z modelu výkresu (zdi a otvory), až bude 2D spolehlivý |

**Naše výhoda**, kterou žádný z nástrojů nemá:
- porozumění českému výkresu (ČSN, staré zvyklosti, kóty jako zdroj pravdy)
- vyrovnání geometrie podle kót, ne podle čar
- hlášení nejistých míst místo tichého hádání
- výstup kreslený nativně AutoCADem (zápis 26)

Žádný z nalezených nástrojů neslibuje kóty jako DIMENSION ani asociativní šrafy.

## Seřazená tabulka návrhů
Přínos je **pro projektanta** (V vysoký / S střední / N nízký). Pracnost: S do 1 session, M 1–2 sessions, L více sessions. Riziko je riziko regrese nebo slepé uličky. Pořadí: 1 = první.

| # | návrh | přínos | pracnost | riziko | závislosti | balík | pořadí |
|---|---|---|---|---|---|---|---|
| 1 | **Ostré čtení IMG_3252–3255 skutečným Claude** + měření ceny, doby, chybovosti a přesnosti kót proti ručně přepsané pravdě | V | M | S (placené) | API klíč od uživatele; 25 sloučeno | A | 1 |
| 2 | **CI v GitHub Actions** (`tests/run_all.py` + `requirements.txt` s verzemi Pyodide) + headless testy appky (Playwright, `test_spolehlivost`, `test_historie`, `test_odolnost`, `test_uspora`) | S (nepřímo V) | S–M | N | – | D | 1 (souběžně) |
| 3 | **Čtení bez vlastního API klíče:** Supabase Edge Function jako proxy ke Claude s klíčem majitele, limit spotřeby na účet a měsíc, klíč mimo prohlížeč | V | M | S | 1 (ověřené čtení) | C | 2 |
| 4 | **Editor geometrie v Kontrole:** posun a smazání zdi, změna tloušťky a materiálu, přidání a smazání otvoru, kreslení chybějící zdi | V | L | S | 25 sloučeno (model výkresu) | L | 3 |
| 5 | Schéma čtení v2: `drawing.type`, `views[]`, `not_to_scale`, nové `lines.kind`, údaje oken; věrohodnost v `kontrola.py` | V | M | S | 1 (kalibrace promptu), 25 | B | 3 |
| 6 | **První použití a zjednodušení:** průvodce (účet → klíč nebo proxy → první fotka), jeden doporučený vstup, pokročilé volby a Testování schované, stav čtení s krokem, odhadem zbývajícího času a upozorněním po dokončení | V | M | N | 25 sloučeno (stejné soubory UI) | E | 3 |
| 7 | PDF k tisku (A3 z rozvržení, černobíle podle tlouštěk) + SVG/PNG náhled přímo v appce | V | M | S (Pyodide matplotlib, paměť) | 25 (model); kreslit z modelu, ne z DXF | H | 4 |
| 8 | Řezy a pohledy (čtení i výstup), pak základy a výkres tvaru | V | L | S | 5, 25, 26 | K | 5 |
| 9 | Šablona kanceláře: mapování hladin, barev, tlouštěk, stylu kót a razítka; uložení v účtu | V | M | S | 25 + 26 (obě cesty výstupu) | M | 5 |
| 10 | Více listů a pater v projektu: společné osy a výšky, jeden DWG s více rozvrženími, navazování listů | V | L | V | 25, 26, 4 | G | 6 |
| 11 | Bezpečnost klientu: CSP, Anthropic SDK a pdf.js přibalit do repa (`js/vendor/`) se SRI, klíč jen v paměti nebo šifrovaně (do proxy); Supabase advisors; zásady zpracování dat | S | S | N | (C odstraní klíč úplně) | I | 2 |
| 12 | Výkon a offline: přibalený wheel ezdxf, čištění staré CDN cache, výběr strany vícestránkového PDF, měření startu Pyodide v telefonu, automatické zvýšení verzí skriptem | S | S | N | – | J | 2 |
| 13 | Levnější čtení podle měření: Sonnet pro `check`, nižší effort pro kontrolu, přeskočení shodných výřezů při dvojitém čtení | S | S | S | 1 | A (2. část) | 2 |
| 14 | Přístupnost a nápověda: popisky vrstev, posuvné záložky, aktualizace `NAVOD.md` (historie, K potvrzení, podklad, sken skriptem, DWG), slovník bez „tokenů“ | S | S | N | 25 a 26 sloučeny | F | 4 |
| 15 | Vyčištění skenu jako samostatný krok s náhledem a výběr oblastí „čti / ignoruj“ (inspirace Scan2CAD) | S | M | S | – (`scan.py` koliduje s 25 → po sloučení) | J2 | 6 |
| 16 | Stavební úpravy (bourané / nové), krov, situace (kóty v m), TZB podle profese, podélné profily | S | L | S | 8 | K2 | 7 |
| 17 | Export IFC (zdi, otvory, podlaží) z modelu výkresu | N–S | M | S | 25 (model), 10 | H2 | 8 |
| 18 | Přehled errlogu a spotřeby pro správce (stránka jen pro majitele z tabulky `operace`) | N | S | N | C | C (doplněk) | 4 |
| 19 | Nativní obal (Capacitor) pro App Store / Google Play | N | M | S | – | – | později |

### Drobné chyby k opravě (jen zapsané, neopraveno)
| # | chyba | kde | balík |
|---|---|---|---|
| a | Zaškrtávátka „Vrstvy“ mají přístupný název „on“ | Kontrola, `index.html` / `js/app.js` | F |
| b | Z PDF se načte jen 1. strana, přestože je známé `numPages` | `js/img.js:84` | J |
| c | Lišta záložek Kontroly přetéká („Verze“ mimo obrazovku na 375 px) bez naznačení posunu | `css/style.css` | F |
| d | Otevření uloženého projektu spustí pokaždé blokující vektorizaci („Převádím tahy…“) | `js/app.js` (25 mění výchozí na vypnuto) | E (ověřit po sloučení 25) |
| e | Sekce „Testování“ a „Diagnostika skenování“ jsou viditelné v produkci | Nastavení, `index.html` | E |
| f | CDN cache `vykresy-cdn-v1` se nikdy nečistí | `sw.js` | J |
| g | Webhook porovnává tajemství pomocí `!==` (ne v konstantním čase) | `supabase/functions/zadost-o-pristup/index.ts:23` | I |
| h | Žádost o přístup nikomu nedojde, dokud není Resend a funkce nasazená; appka to žadateli neříká | uživatel + `js/app.js` | I |
| i | Lokální Python 3.12 nemá `cv2`, `ezdxf`, `numpy`; `DALSI_PRACE` uvádí, že jsou nainstalované | prostředí PC | D |
| j | Anthropic SDK přes `+esm` bez SRI a pdf.js bez SRI | `js/ai.js:17`, `js/img.js:71` | I |

## Balíky = budoucí sessions
Kolize se počítají proti stavu **po sloučení `ciste-prekresleni` a `autocad-mcp`**. Dokud nejsou sloučené, nesmí se sahat na `index.html`, `js/app.js`, `css/style.css`, `py/vykresy/{reconstruct,dxfout,scan,api,model}.py` ani `autocad/`.

### A – Ostré čtení a kalibrace (nejvyšší priorita)
- **Soubory:**
  - `js/ai.js` (jen prompt, konstanty `OUT_TOK`, `PRICES` a výběr modelu pro průchody)
  - `nastroje/test_cteni*`
  - `tests/data/real/` (lokálně, necommitovat)
  - nový `tests/test_cteni_real.py` (porovnání přečtených kót s ručně přepsanou pravdou)
- **Hotovo:** prompt a know-how (20), simulace (`nastroje/test_cteni.html`), ruční čtení IMG_3255 (25), měření tokenů z dokončených čtení (`recordUsage`).
- **Zadání:**
  1. S klíčem uživatele přečíst IMG_3252–3255 v režimu důkladné i nejdetailnější, obojí dvakrát.
  2. Změřit cenu, dobu, počet kót správně / špatně / chybí proti ručnímu přepisu, shodu dvojího čtení a nejistá místa.
  3. Upravit prompt podle typických chyb.
  4. Vyzkoušet Sonnet a nižší effort pro `check`.
  5. Výsledky zapsat čísly, zálohu čtení uložit jako `tests/data/real/IMG_*_cteni.json` pro `tests/test_real.py`.
- **Podmínka:** API klíč a souhlas s útratou (≈ 4 výkresy × 2 režimy × 2 čtení ≈ 16 čtení × ~120 Kč, s dávkou polovina).

### B – Schéma čtení v2
- **Soubory:** `js/ai.js` (SCHEMA, PASSES, normalizace), `py/vykresy/kontrola.py`, `tests/fake_ai.py`. Výstup do DXF až po 25 v `reconstruct.py` a `dxfout.py`, nejlépe jako druhá část nebo v balíku K.
- **Hotovo:** návrh v `docs/knowhow/druhy-vykresu/pro-cteni.md` a `pro-dxf.md`.
- **Zadání:** rozšířit schéma podle know-how a zachovat zpětnou kompatibilitu uložených čtení (historie verzí, 24). Doplnit kontroly věrohodnosti a test.
- **Kolize:** `js/ai.js` s A a C → **po A**.

### C – Čtení bez vlastního klíče (proxy) + spotřeba
- **Soubory:**
  - nová `supabase/functions/cteni-claude/`
  - nová migrace `supabase/migrace/2026xxxx_04_spotreba.sql` (limity, záznam tokenů)
  - `js/ai.js` (jen vytvoření klienta: `baseURL` na proxy a hlavička s JWT místo klíče)
  - část Nastavení v `index.html` a `js/app.js` (volba „klíč majitele / vlastní klíč“)
- **Hotovo:** účty, RLS, tabulka `operace`, jeden schválený účet (18).
- **Zadání:**
  - Proxy ověří JWT a zkontroluje měsíční limit, pak přepošle požadavek na Anthropic (včetně streamu a Message Batches) a zapíše spotřebu.
  - Klíč je v secrets funkce.
  - Ostré nasazení a secrets dělá uživatel.
  - Testovat proti lokálnímu Supabase nebo s `?cloud=fake`, ne proti ostrému.
- **Kolize:** `js/ai.js` s A a B (pořadí A → C → B, nebo C hned po A), UI s E.

### D – CI a testovací prostředí (může začít hned)
- **Soubory:** nové `.github/workflows/testy.yml`, `requirements.txt`, případně `nastroje/ci_appka.py` (Playwright spouští `nastroje/test_*.js` proti lokálnímu serveru s `?cloud=fake`). **Žádný existující soubor appky.**
- **Zadání:**
  1. Na `push` a PR spustit `make_synthetic`, `make_scan_data`, `run_all` (Python 3.12, verze podle Pyodide) a uložit PNG jako artefakty.
  2. Headless Chrome s testy appky (Pyodide z CDN, cache v Actions).
  3. Do `DALSI_PRACE` (přes hlavní session) doplnit, jak připravit lokální prostředí.
- **Pozor:** repo je veřejné, CI nesmí potřebovat žádná tajemství ani skutečné výkresy.
- **Kolize:** žádná. **Souběžně s čímkoli.**

### E – První použití a zjednodušení toku
- **Soubory:** `index.html`, `js/app.js`, `css/style.css`, případně nový `js/pruvodce.js`.
- **Zadání:**
  - Průvodce při prvním spuštění: účet, klíč nebo proxy, ukázka „jak vyfotit A3“, první fotka.
  - Na úvodu jeden doporučený vstup a ostatní pod „Další způsoby“.
  - Nastavení rozdělit na „Základní“ a „Pokročilé“, Testování a Diagnostiku schovat (např. `?dev=1`).
  - Během čtení ukazovat krok, hotové a zbývající části, odhad zbývajícího času a cenu do teď. U dávky přidat upozornění nebo e-mail po dokončení.
  - Otevření projektu bez přepočtu, pokud se nic nezměnilo (drobnost d).
- **Kolize:** UI soubory s F, C (Nastavení) a L → **po sloučení 25**, souběžně jen s A, D, J a I-serverovou částí.

### F – Přístupnost, čeština, nápověda
- **Soubory:** `NAVOD.md` (hlavně), drobně `index.html` a `css/style.css` (drobnosti a, c).
- **Zadání:** aktualizovat návod podle 24, 25 a 26. Přidat slovníček bez technických pojmů, popisky vrstev a posuvné záložky. Provést krátký audit WCAG AA (kontrast tmavého režimu, velikost dotykových cílů ≥ 44 px).
- **Kolize:** `NAVOD.md` s nikým. `index.html` a CSS s E → buď **jako poslední krok E**, nebo souběžně jen s `NAVOD.md`.

### G – Více listů a pater v projektu
- **Soubory:** `js/store.js`, `js/cloud.js` (struktura projektu → listy), `py/vykresy/model.py` (projekt s více modely), `autocad/` (více rozvržení).
- **Zadání:** projekt obsahuje listy (patra, řezy) se společným systémem os a výšek. Export do jednoho DWG/DXF s rozvržením na list a společné razítko.
- **Kolize:** model a `autocad/` (25, 26) a cloud schéma → **až po 25, 26 a C**. Velký balík, nejdřív návrh (brainstorming) a teprve potom implementace.

### H – PDF k tisku, náhled, (IFC)
- **Soubory:** nový `py/vykresy/pdfout.py` (kreslí z modelu výkresu, ne z DXF), řádek v `api.py` (příkaz `export_pdf`), tlačítko v Exportu (`js/app.js`).
- **Zadání:** A3 v měřítku, tloušťky podle hladin, černobíle, razítko. Náhled v appce jako PNG. Ověřit paměť v Pyodide (matplotlib je v Pyodide dostupný, případně vlastní zápis PDF). IFC (H2) až později z téhož modelu.
- **Kolize:** `api.py` a `js/app.js` s 25 → **po 25**. Souběžně s A, B, D, I a J.

### I – Bezpečnost klientu a soukromí
- **Soubory:** `index.html` (CSP meta), nové `js/vendor/` (přibalené Anthropic SDK a pdf.js), jeden řádek v `js/ai.js:17` a `js/img.js:71`, `supabase/functions/zadost-o-pristup/index.ts`, nový `docs/soukromi.md` + odkaz v appce.
- **Zadání:**
  - Přibalit SDK a pdf.js (se zdrojovou verzí a licencí) a přidat CSP.
  - Opravit porovnání tajemství a doplnit hlášku „žádost uložena, majitel se ozve“.
  - Spustit Supabase advisors jen pro čtení. Přístup a případné úpravy ostrého projektu dělá uživatel.
- **Kolize:** malé řádky v `ai.js` a `index.html` → **mezi A a C**, nebo začlenit do C.

### J – Výkon a offline
- **Soubory:** `sw.js`, `js/worker.js`, `js/img.js` (výběr strany PDF), nový `nastroje/zvys_verze.py`.
- **Zadání:**
  - Přibalit wheel `ezdxf-1.4.5-py3-none-any.whl` do `py/wheels/`, aby odpadla závislost na PyPI.
  - Čistit staré CDN cache podle verze Pyodide.
  - Při vícestránkovém PDF ukázat výběr strany (drobnost b).
  - Změřit start jádra (studený a teplý) v telefonu přes diagnostiku.
  - Napsat skript, který zvýší `PY_VERSION`, `?v=` a `VERSION`.
- **Kolize:** `sw.js` a `worker.js` mění i 25 (jen čísla verzí) → **po 25**, pak souběžně s A, B, D, H.
- **J2:** čištění skenu a oblasti čti / ignoruj (`scan.py`, UI), později.

### K – Druhy výkresů: řezy a pohledy (K2: ostatní)
- **Soubory:** `js/ai.js` (průchody pro řez), `reconstruct.py` (svislá osa z výškových kót), `dxfout.py` / `autocad/` (hladiny řezu, terén, skladby).
- **Zadání:** podle `pro-cteni.md` a `pro-dxf.md`. Syntetický řez do `tests/` s vlastní ground truth.
- **Kolize:** jádro výstupu (25, 26) a `ai.js` (B) → **po B, 25 a 26**.

### L – Editor geometrie v Kontrole
- **Soubory:** `js/review.js`, `js/app.js`, `css/style.css`. Model výkresu (25) jako jediný zdroj pravdy, příkaz jádra pro přepočet z upraveného modelu.
- **Zadání:** dotykové úpravy (vybrat zeď, posunout líc, změnit tloušťku a materiál, smazat; přidat a smazat otvor), zpět a znovu, uložit jako novou verzi v historii (24).
- **Kolize:** UI s E a F → **po E**, nebo E a L sloučit do jedné delší session.

### M – Šablona kanceláře
- **Soubory:** nový `py/vykresy/sablona.py` (mapování hladin, stylu a razítka), čtený z `dxfout.py` i z `autocad/vykresy_acad/generator.py`. Uložení v účtu (tabulka nastavení).
- **Kolize:** obě cesty výstupu → **po 25 a 26**.

### Co může běžet souběžně
| teď hned (nic se neslučuje) | po sloučení 25 a 26 | později |
|---|---|---|
| **D** (CI), **A** (s klíčem), **F** jen `NAVOD.md` (část o 24) | **E**, **J**, **H**, **I** souběžně (E: UI; J: sw/worker/img; H: pdfout + 1 řádek api; I: vendor + CSP. I a E se kříží v `index.html` → I dělá jen `<meta>` a `<script>` v hlavičce, nebo jde až po E) | **C** (po A), **B** (po A, C), **L** (po E), **K** (po B), **M**, **G** |

Doporučené pořadí: **D ∥ A → (sloučit 25, 26) → E ∥ J ∥ H → C → I → B → L → K → M → G**.

## Příprava pro budoucí práci
- Testy jádra na tomto PC: nejdřív obnovit prostředí (`pip install ezdxf==1.4.5 opencv-python-headless==4.11.0.86 numpy==2.2.5 matplotlib pillow`, se souhlasem uživatele), jinak `run_all` neběží. Trvalé řešení přinese balík D.
- Klíčová otázka pro uživatele: kdy bude API klíč a jaký rozpočet na ostré čtení (balík A). Bez toho nemá smysl ladit prompt ani schéma.
- Druhá otázka: mají projektanti používat vlastní klíč, nebo klíč majitele přes proxy (balík C)? Rozhoduje to o tom, zda je potřeba počítání spotřeby a limity.

## Zdroje (srovnání)
- [Scan2CAD – rozpoznání objektů](https://www.scan2cad.com/blog/cad/object-recognition-in-cad/), [Scan2CAD – OCR](https://www.scan2cad.com/blog/tips/how-does-ocr-work/), [Scan2CAD (Wikipedie)](https://en.wikipedia.org/wiki/Scan2CAD)
- [Polycam Floor Plan Digitizer](https://poly.cam/tools/floor-plan-digitizer), [Cadbull AI image-to-DWG](https://ai.cadbull.com/tools/image-to-dwg)
- [Gimenez a kol.: Automatic reconstruction of 3D building models from scanned 2D floor plans](https://hal.archives-ouvertes.fr/hal-01868637), [AEC Magazine: From 2D to 3D and back](https://aecmag.com/bim/from-2d-to-3d-and-back/)
