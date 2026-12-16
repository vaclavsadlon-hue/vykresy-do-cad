# Vývojové zápisy

Průběžný deník vývoje appky **Digitalizace výkresů** (ruční stavební výkres → telefon → Claude → AutoCAD):
jak se pracovalo, jaká byla řešení a slepé uličky, a příprava pro budoucí práci.

## Pravidla
- Každá etapa nebo session má vlastní zápis `RRRR-MM-DD_NN_tema.md` (NN = pořadí). Píše se průběžně, ne až na konci.
- Obsah zápisu je věcný technický changelog: cíl, změněné soubory a funkce, výsledky testů, co nefungovalo (krátce, s naměřeným důvodem), otevřené problémy a jak navázat. Nepíše se o myšlenkovém postupu modelu.
- [`ROZHODNUTI.md`](ROZHODNUTI.md): záznam rozhodnutí (kdo a proč).
- [`DALSI_PRACE.md`](DALSI_PRACE.md): živý stav, otevřené problémy, co čekáme od uživatele, jak spustit testy.
- Vedlejší sessions píšou jen do svého zápisu. Index, rozhodnutí a další práci slučuje hlavní session.

## Zápisy
| # | Datum | Téma | Stav |
|---|---|---|---|
| [01](2026-12-07_01_prvni-verze-desktop.md) | 2026-12-07 | První verze – desktopová webová appka (čisté JS, DXF R12) | nahrazeno |
| [02](2026-12-07_02_mobilni-architektura-a-jadro.md) | 2026-12-07 | Mobilní architektura (PWA + Pyodide) a Python jádro: sken, čáry, rekonstrukce podle kót, DXF se šrafami | hotovo, ladí se |
| [03](2026-12-07_03_presnost-jadra.md) | 2026-12-07 | Přesnost a robustnost jádra (session *presnost-jadra*) | cíl splněn (6/6 PASS), σ 1,0 nedokončeno |
| [04](2026-12-07_04_mobilni-pwa.md) | 2026-12-07 | Mobilní PWA: kamera, průjezd, Pyodide, Claude, export (session *mobilni-pwa*) | hotovo, čeká na test na telefonu |
| [05](2026-12-07_05_nasazeni-github-pages.md) | 2026-12-07 | Git a nasazení na GitHub Pages | nasazeno |
| [06](2026-12-07_06_oprava-schematu-ai.md) | 2026-12-07 | Oprava čtení Claudem (schéma příliš velké → šablona + kontrola) | nasazeno, čeká na test |
| [07](2026-12-07_07_oprava-sdileni-exportu.md) | 2026-12-07 | Oprava sdílení exportu (e-mail bez příloh) | nasazeno, čeká na test |
| [08](2026-12-07_08_vektorizace-1-1.md) | 2026-12-07 | Vektorizace 1:1 – všechny čáry, šrafy, izolace (session *vektorizace-1-1*, větev `vektorizace-1-1`) | sloučeno 2026-12-08; zbývá bod 3 a 8 pro kresbu ze skenu |
| [09](2026-12-07_09_detailni-cteni-ai.md) | 2026-12-07 | Detailní čtení Claudem (session *detailni-cteni-ai*, větev `detailni-cteni-ai`) | sloučeno 2026-12-08; čeká na test se skutečným klíčem |
| [10](2026-12-07_10_skenovani-presnost.md) | 2026-12-07 | Přesné skenování a navádění (session *skenovani-presnost*, větev `skenovani-presnost`) | sloučeno 2026-12-08; čeká na test v telefonu |
| [11](2026-12-08_11_slouceni-a-nasazeni.md) | 2026-12-08 | Sloučení tří větví, testy, nasazení | nasazeno |
| [12](2026-12-08_12_osa-zdi-otvory-nasazeni.md) | 2026-12-08 | Osa zdi, zdi a otvory z kresby – sloučení a nasazení | nasazeno, zdi částečně |
| [13](2026-12-08_13_oprava-cteni.md) | 2026-12-08 | Oprava padajícího čtení v telefonu (průběžné ukládání, navázání, protokol chyb, odolnost) – sloučeno a nasazeno, test odolnosti 29/29 | nasazeno, čeká na test v telefonu |
| [14](2026-12-08_14_ucty-cloud.md) | 2026-12-09 | Účty a ukládání skenů a operací v cloudu (Supabase, EU, RLS), ostré testy 13/13 – sloučeno a nasazeno | nasazeno, čeká na registraci uživatele |
| [15](2026-12-09_15_vzhled-appky.md) | 2026-12-09 | Vzhled appky: design systém, světlý/tmavý režim, SVG ikony; oprava zkráceného názvu v liště – sloučeno a nasazeno | nasazeno |
| [16](2026-12-09_16_levnejsi-cteni.md) | 2026-12-09 | Levnější čtení při stejné přesnosti: vynechání prázdných výřezů, jeden zápis cache, kompaktní JSON, oprava JSON v kódu, volitelná dávka −50 % – sloučeno a nasazeno | nasazeno, ostré měření čeká na API klíč |
| [17](2026-12-09_17_spolehlivost-test.md) | 2026-12-10 | Spolehlivost čtení: uložení zaplacené odpovědi před zpracováním, předběžná kontrola zdarma, zámek karet, záchrana při plném úložišti; hluboký test (spolehlivost 33/33) – sloučeno | sloučeno, nasazení čeká na migraci historie |
| [18](2026-12-09_18_jeden-ucet.md) | 2026-12-10 | Povinné přihlášení jedním účtem `terkymamka`, registrace v Supabase vypnuta, „Požádat o přístup“ (tabulka jen pro vkládání s limity) – sloučeno a nasazeno | nasazeno; e-mail majiteli čeká na Resend |
| [19](2026-12-09_19_knowhow-druhy.md) | 2026-12-10 | Know-how: druhy stavebních výkresů (`docs/knowhow/druhy-vykresu/`), doplnění pravidel, nové hladiny DXF – sloučeno a nasazeno | nasazeno |
| [20](2026-12-09_20_knowhow-cteni.md) | 2026-12-10 | Znalostní báze pro čtení (`docs/knowhow/cteni/`), věcná kontrola v promptu (+829 tokenů), kontroly věrohodnosti v `kontrola.py` – sloučeno a nasazeno | nasazeno; změna schématu čtení zbývá |
| [21](2026-12-09_21_export-velke.md) | 2026-12-10 | Export velkých projektů e-mailem: ZIP (DXF na ~20 %), volba obrázku, hlídání limitu schránky, části, odkaz ke stažení – sloučeno a nasazeno | nasazeno, čeká na test v telefonu |
| [22](2026-12-09_22_sken-nejlepsi.md) | 2026-12-10 | Nejpřesnější sken: oprava zkreslení objektivu z okrajů listu (0,50 → 0,12 mm), kontrola kvality fotky s výzvou „Vyfotit znovu“, rešerše možností kamery – sloučeno a nasazeno | nasazeno |
| [23](2026-12-09_23_autocad-kontrola.md) | 2026-12-10 | Kontrola DXF pro AutoCAD: netisknuté pomocné hladiny, bez dvojí kresby, rozvržení A3 1:100, metrické typy čar, čisté styly, bloky oken a dveří – sloučeno a nasazeno | nasazeno; snímky přímo z AutoCADu chybí |
| [24](2026-12-09_24_historie-cteni.md) | 2026-12-10 | Historie čtení (verze, porovnání, obnova), sloučení více čtení, dočtení nejistých míst – sloučeno a nasazeno | nasazeno; ostré měření chybovosti čeká na klíč |
| [25](2026-12-10_25_ciste-prekresleni.md) | 2026-12-10 | Čisté překreslení podle porozumění místo obtažení: zdi z kót pravoúhle, bloky oken a dveří, skutečné kóty, šrafy podle materiálu, obtažené tahy jen ve vypnuté hladině PODKLAD; model výkresu jako JSON (`docs/model-vykresu.md`); DXF bez rastru a tříd ISM (AutoCAD bez hlášky proxy), sken zvlášť + skript `*_sken_pripojit.scr` – sloučeno a nasazeno | nasazeno; ověřeno otevření v AutoCADu 2027; připojení skenu skriptem neověřeno; ostré čtení chybí |
| [26](2026-12-10_26_autocad-mcp.md) | 2026-12-10 | AutoCAD kreslí výkres sám → nativní DWG: knihovna AutoLISP přes `accoreconsole` (bez okna, ~4 s), MCP server pro Claude, převod modelu z appky; asociativní kóty a šrafy, bloky, rozvržení A3 s razítkem; rešerše všech cest (COM, .NET, ODA, APS Design Automation) – sloučeno | sloučeno (běží jen na PC s AutoCADem); na modelu IMG_3255: AUDIT 0, kóty 45/53 asociativních, šrafy 4/4, tisk PDF ok |
| [27](2026-12-10_27_audit-vylepseni.md) | 2026-12-10 | Audit možností vylepšení: 19 návrhů, 10 drobných chyb, 13 balíků A–M (jeden balík = jedna session) s mapou souběhu | sloučeno; balíky D, E, H, J, F a přesnost kót zpracované (28–34) |
| [28](2026-12-10_28_presnost-kot.md) | 2026-12-12 | Kóty přesně na zapsané hodnoty (dorovnání geometrie po vyrovnání, rozpor = nejisté místo), rozmístění popisků bez kolizí (`popisky.py`) v DXF i DWG | nasazeno; IMG_3255 kóty 53/53 v DXF i DWG (předtím 1/53 a 10/53) |
| [29](2026-12-10_29_ci-testy.md) | 2026-12-12 | CI v GitHub Actions: testy jádra a headless testy appky (Playwright), `requirements.txt` | sloučeno; první běh Actions ověřit |
| [30](2026-12-10_30_prvni-pouziti.md) | 2026-12-12 | Průvodce prvním spuštěním, jeden doporučený vstup, Základní/Pokročilé nastavení (`?dev=1`), průběh čtení s časem a cenou, upozornění po dokončení, otevření projektu bez přepočtu | nasazeno; upozornění v telefonu neověřeno |
| [31](2026-12-10_31_vykon-offline.md) | 2026-12-12 | Přibalený wheel ezdxf, CDN cache podle verze Pyodide, výběr strany PDF, měření startu jádra, `nastroje/zvys_verze.py` | nasazeno; start −9 %, DXF −16 %; telefon neměřen |
| [32](2026-12-10_32_pdf-tisk.md) | 2026-12-12 | PDF k tisku a náhled z modelu výkresu (vlastní zápis PDF, písmo VykresySans), PDF v exportním balíku | nasazeno; 0,25 s v Pyodide |
| [33](2026-12-10_33_navod.md) | 2026-12-12 | `NAVOD.md` podle současné appky + slovníček, `autocad/NAVOD_AUTOCAD.md`, audit přístupnosti (jen zapsaný) | sloučeno |
| [34](2026-12-12_34_model-do-exportu.md) | 2026-12-12 | Export: stažení modelu výkresu (JSON) pro AutoCAD, model i v ZIPu | nasazeno |
| [35](2026-12-12_35_autocad-mcp-server.md) | 2026-12-12 | MCP server pro AutoCAD: 29 nástrojů (kreslení po krocích, úpravy zdí a otvorů, dotazy, rozvržení, tisk), bez okna (accoreconsole) i do běžícího AutoCADu (COM), povolené složky, bez libovolného LISPu; `.mcp.json` | sloučeno; testy 31/31 (v CI), scénář 17/17 v AutoCADu 2027, AUDIT 0 |
| [36](2026-12-12_36_uceni-z-projektu.md) | 2026-12-12 | Učení z nahraných projektů (Claude dotrénovat nejde): nástroje `nastroje/uceni/` – DWG→DXF přes accoreconsole, pravda z hotového CAD, porovnání se čtením a sledování přesnosti, styl kanceláře, slovník zkratek, few-shot ukázky (v `js/ai.js` za přepínačem `cfg.fewshot`, výchozí vypnuto); návod `docs/NAHRANI_PROJEKTU.md`; `projekty-uceni/` v .gitignore | nasazeno (bez změny chování); test_uceni 18/18, test_fewshot 21; jen syntetika – čeká na projekty uživatele |
| [37](2026-12-12_37_uloha1-pres-mcp.md) | 2026-12-12 | Úloha č. 1 z vektorového PDF → DWG; 2. kolo podle připomínek: kresba a kóty převzaté z PDF, generátor umí vlastní šrafu zdi, rám okna, zárubeň, hladiny PREKLADY/ZARIZENI/OBKLAD, pevné a vlevo zarovnané texty, výřez listu | hotovo; AUDIT 0, 67/67 kót sedí (66 asociativních), test_autocad_mcp 31/31 |
| [38](2026-12-12_38_uceni-prvni-projekty.md) | 2026-12-12 | Učení z prvních 11 projektů uživatele (DWG školních úloh, bez skenů): mapování hladin podle tloušťky čar, jednotky mm přes info.json, styl kanceláře a slovník; rozhodnutí agent × API (čtení zůstává na API) | styl: 49 hladin, kóty M50/M20 (OBLIQUE, 2,5 mm, ISOCPEUR); zdi nalezeny 11/11; měření a few-shot čekají na skeny |
| [39](2026-12-12_39_znalosti-appka-mcp.md) | 2026-12-12 | Znalosti z Úlohy 1 v appce a pro MCP na jiných PC: rozbor (vedlejší session) a provedení kroků 1–4 – znalosti s hlavičkou a místní vrstvou, MCP resources, výstup podle přečtených faktů (2. řádek kóty okna, zárubně, příčky bez šrafy podle stylu, zařízení ≠ prostup), blok `popis` v modelu + `<nazev>_README.md` v exportu | hotovo kroky 1–4; test_vystup_fakta 17/17, MCP testy vše prošlo; kroky 5–7 čekají (styl kanceláře, ostré čtení) |
| [40](2026-12-12_40_styl-kancelare.md) | 2026-12-12 | Styl kanceláře ve výstupech (balík M): `py/vykresy/kancelar.py` + `autocad/vykresy_acad/kancelar_acad.py`; DXF z appky (karta Nastavení → Styl kanceláře, uloženo jen v zařízení), `nakresli.py --styl`, MCP parametr `styl`; model pro AutoCAD nese `styl_kancelare`. Učení: autodetekce mm při chybných palcích, razítko jako rámeček, stop slova ve slovníku | sloučeno a vydáno (sw v26); test_styl_kancelare 6/6, run_all 6/6, MCP --autocad ok, DWG se skutečným stylem AUDIT 0, 20/20 kót |
| [41](2026-12-16_41_instalace-mcp-jinde.md) | 2026-12-16 | Instalační `NASTAVENI_AUTOCAD_MCP.md` (mimo git): Claude Code na jiném PC sám nastaví MCP `vykresy-autocad` – stažení z GitHubu, `.mcp.json`, místní znalosti se stylem kanceláře a deníkem učení, `CLAUDE.md` s pravidly učení, zkouška, doporučení Desktop Commander | ověřeno na čisté kopii: 30 nástrojů, místní témata, 2 DWG AUDIT 0, kóty 20/20, PDF |
| [42](2026-12-16_42_balik-claude-code.md) | 2026-12-16 | Balík pro Claude Code: Export → „Balík pro Claude Code (čtení na PC)“ hned po skenu (sken, výřezy jako appka, stejné zadání a šablona z `js/ai.js`, know-how, `CTENI.md`, `sloucit.py`); Kontrola → „Načíst čtení z Claude Code“ (stejná kontrola jako API, historie se zdrojem, varování při jiném otisku skenu); `nastroje/z_balicku.py` → DXF/PDF/model i se stylem; oprava `Historie.create` | sloučeno a vydáno (sw v27); test_balik_cc 25/25 (Python, v CI), 23/23 v appce (v CI); ukázkové čtení syntetiky: zdi max 18 mm, plochy max 1,14 %, audit 0 |

Pravidla pro čtení, kótování a výstup: [`../pravidla-vykresu.md`](../pravidla-vykresu.md).
Skutečné testovací výkresy (mimo git): `testovaci-vykresy/` – `IMG_3252–3255.jpeg` (iPhone, výkres s kótami v mm, osami, výškami, značkami F1/D1/ST1), `Prujezd_sken.png` (výsledek průjezdu – rozmazaný, zdvojené čáry).

> Poznámka 2026-12-07: obě sessions zastavil bezpečnostní filtr API (`reasoning_extraction`) hned poté, co dostaly pokyn psát „co zkoušely a proč“. Zápisy se proto zadávají jen jako věcný changelog (soubory, výsledky, otevřené problémy).
