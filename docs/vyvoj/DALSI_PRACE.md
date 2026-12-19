# Příprava pro další práci

Živý dokument: co je rozpracované, co zbývá a jak navázat. Aktualizuje ho hlavní session po každé etapě.
*Naposledy aktualizováno: 2026-12-10.*

## Stav
| Část | Stav | Kde |
|---|---|---|
| Skenování (detekce listu, srovnání, průjezd, skládání) | funguje na simulaci | `py/vykresy/scan.py` |
| Čáry ze skenu | funguje | `py/vykresy/linework.py` |
| Rekonstrukce podle kót | 6/6 PASS do σ 0,6 % (zdi ≤ 13 mm, plochy ≤ 0,33 %) | `py/vykresy/reconstruct.py`, `tests/run_all.py` |
| DXF (šrafy, kóty, dveře, okna, kontrola) | funguje, audit bez chyb | `py/vykresy/dxfout.py` |
| Mobilní PWA + most k Pyodide + čtení Claudem | hotovo, ověřeno v prohlížeči na PC | `index.html`, `js/`, `py/vykresy/api.py` |
| Účty a cloud (Supabase, RLS, fronta zápisů) | sloučeno a nasazeno 2026-12-09, ostré testy 13/13; uživatel si založí účet `terkymamka` | `js/cloud.js`, `js/config.js`, `supabase/migrace/`, [14](2026-12-08_14_ucty-cloud.md) |
| Verzování | git, větev `main`, GitHub `vaclavsadlon-hue/vykresy-do-cad` | — |
| Nasazení | https://vaclavsadlon-hue.github.io/vykresy-do-cad/ (push = aktualizace) | [05](2026-12-07_05_nasazeni-github-pages.md) |
| Ověření na skutečném telefonu | čeká na uživatele (appka je nasazená) | — |
| Ověření v AutoCADu | čeká, na tomto PC AutoCAD není | — |
| Ověření skutečným voláním Claude | čeká na API klíč uživatele | — |

## Rozpracované sessions (2026-12-10)
Body uživatele, každý v samostatné session (zápisy 17–24): spolehlivost a hluboký test (17), jeden účet (18, sloučeno), know-how druhů výkresů (19, sloučeno), know-how čtení a prompt (20, sloučeno), export velkých souborů (21, sloučeno), nejlepší sken (22, sloučeno), kontrola v AutoCADu (23, sloučeno), historie a dvojité čtení (24, sloučeno). **Závěrečný test funkčnosti (bod 4) až po sloučení všech** – vše sloučeno 2026-12-10 (spolehlivost: konflikt s historií v `readDrawing` vyřešen ručně, testy historie 32/32, spolehlivost 33/33, odolnost, úspory, run_all 6/6).

## Zásadní zjištění 2026-12-10: výstup ze skutečného výkresu je nepoužitelný
Uživatel otevřel v AutoCADu DXF ze skutečné fotky (`IMG_3255`, `tests/test_real.py` = **bez čtení Claudem**): obtažené tahy tužky, nakřivo, rukopis jako tisíce čar, 14 zdí z ~4000 entit. Všechny „6/6“ byly na syntetickém výkresu. Hlavní koncept (porozumění → čisté překreslení z kót) na skutečném výkresu nikdy neproběhl (chybí ostré čtení). Rozhodnutí: předělat výstup na **čisté překreslení podle porozumění** (session *ciste-prekresleni*, zápis 25); obtažená kresba nesmí do tisku.
Migrace `20261210_03_historie_cteni.sql` aplikovaná na ostrém Supabase (RLS ověřeno), main nasazen (sw v19).
**Čisté překreslení sloučeno a nasazeno** (zápis 25, sw v21): na ručně přepsaném modelu `IMG_3255` čistý výkres, AutoCAD 2027 otevře bez hlášky „Proxy informace – ISM“ (rastr už v DXF není; ezdxf zapisuje třídu RASTERVARIABLES vždy – `dxfout` ji maže). Testy po sloučení: run_all 6/6, tile_content 16/16, export_velke 8/8 (testy přepsány na sken přes `.scr`), historie pass, spolehlivost 33/33. Zbývá: ověřit `*_sken_pripojit.scr` v AutoCADu, ostré čtení z telefonu.
**AutoCAD → DWG sloučeno** (zápis 26): `python autocad
akresli.py model.json výstup.dwg --kontrola`. Formát appky `docs/model-vykresu.md` (`vykresy-model`), formát pro AutoCAD `docs/model-acad.md` (`vykresy-acad`, při slučování přejmenováno – obě sessions psaly do stejného souboru), převod `autocad/vykresy_acad/z_appky.py`. Ověřeno hlavní session na ručním modelu IMG_3255: DWG AUDIT 0, 45/53 kót asociativních, šrafy 4/4, tisk do PDF z rozvržení A3 1:50 čistý. **Zjištění:** asociativní kóty ukazují změřenou geometrii (9631, 1703, 4793, 10947) místo zapsaných hodnot (9630, 1700, 4790, 10945) – geometrie po vyrovnání nesedí na kóty na milimetry; překrývají se výškové kóty a popisy. → session *presnost-kot*.
**Audit a plán** (zápis 27): pořadí balíků D ∥ A → E ∥ J ∥ H → C → I → B → L → K → M → G. Zpracováno a sloučeno 2026-12-12 (zápisy 28–34): přesnost kót, CI, první použití, výkon/offline, PDF k tisku, návod, model pro AutoCAD v exportu. Testy po sloučení: run_all 6/6, export_velke 8/8, tile_content 16/16, test_pdf 6/6, vecnost ok, spolehlivost 33/33, historie 32, odolnost 63, uspora 28. Verze: sw v23, `nastroje/zvys_verze.py` hlídá verze. Otevřené: po potvrzení nejistých míst se model nepřepočítá (zápis 34, ověřit); přepočet modelu při otevření projektu (zápis 31). **MCP server pro AutoCAD sloučen** (zápis 35, `.mcp.json`; snímek oříznut – na originálu bylo jméno účtu Autodesk). Otevřené z 35: Zpět jedním krokem neověřeno ručně, `x.vk.json` neví o ručních úpravách, šikmé zdi nejdou posouvat. **Učení z projektů sloučeno** (zápis 36, sw v24): uživatel nahraje 3–5 dvojic sken + hotový DWG/DXF podle `docs/NAHRANI_PROJEKTU.md` do `projekty-uceni/` (mimo git), pak `python nastroje/uceni/uceni.py vse`. Přepínač few-shot v UI přidat až po balíku A (ostré čtení) a změřit regresí. **První projekty nahrány** (zápis 38): 11 DWG školních úloh, bez skenů. Styl kanceláře je vytažený (hladiny podle tloušťky čar, kóty M50 OBLIQUE, ISOCPEUR). Přesnost a few-shot nejdou bez skenů ručních předloh. Drobnosti: autodetekce mm při chybném $INSUNITS, stop slova ve slovníku, razítko jako rámeček. Čtení zůstává na přímém API, agent jen na PC (ROZHODNUTI 2026-12-12). **Registrace s platbou vydána** (zápisy 43–45, 2026-12-19): migrace 04 a 09 na ostrém Supabase, `terkymamka` trvalý přístup, soubor MCP v bucketu `soukrome`. Čeká na uživatele: vyplnit `public.prodavajici` (údaje na doklad), secrets `UCET_IBAN`/`UCET_CISLO`, nasadit Edge Functions `zalozit-platbu` a `overeni-platby`, rozhodnout účet (osobní → Premium API ČS zdarma, podnikatelský → brána), registrace e-mailem zapnout v Supabase Auth až potom. **Balík pro Claude Code sloučen** (zápis 42, sw v27): čtení na PC bez API klíče a import `cteni.json` zpět. Ověřit naostro na skutečném výkresu (spotřeba kontextu u 12 výřezů ≈ 25 úloh, kvalita proti čtení přes API). Instalační soubor MCP pro jiné PC: `NASTAVENI_AUTOCAD_MCP.md` (zápis 41, mimo git). **Styl kanceláře sloučen** (zápis 40, sw v26): zapíná se v Nastavení appky, `nakresli.py --styl`, MCP `styl`. Otevřené z 40: příčky nemají v stylu mapování (zůstávají ZDIVO_PRICKY), kancelářské razítko generátor nekreslí, `styl_kancelare.json` v projekty-uceni přegenerovat (`uceni.py import` + `styl`), export DXF se stylem v prohlížeči ověřit při ostrém testu. Čeká na uživatele: A (API klíč + rozpočet ostrého čtení), C (rozhodnutí: vlastní klíč, nebo klíč majitele přes proxy). **Úloha 1 přes MCP + znalosti** (zápisy 37, 39, sw v25): zjištění jsou v `autocad/znalosti/` (nástroj `znalosti`, MCP resources `znalosti://…`, místní vrstva `VYKRESY_MCP_ZNALOSTI`), generátor umí `vzor/ram/zarubne/pevne/zarovnani/list.okno`; appka kreslí podle přečtených faktů (`below`, `frame_mm`, `popis.styl.pricky_srafa`) a export nese blok `popis` + `<nazev>_README.md`. MCP server po změnách restartovat (nová session). Zbývá ze zápisu 39: krok 5 (výstupní styl kanceláře + volba v UI – dnes jde `styl` jen parametrem `export_package`), krok 6 (rozšíření schématu čtení: šrafa zdi, rám okna, práh, dělená značka dveří, tvar výškové kóty, překlady, obklad, druhy zařízení – až s ostrým čtením a měřením), krok 7 (mapa „poznatek → kde je pokryt“). `pdfout.py` zatím druhý řádek kóty ani zárubně nekreslí.
Výstupy ze skutečných výkresů (IMG_*, *.dwg) jsou v `.gitignore` – repo je veřejné.
Při slučování 2026-12-10: `dxfout` nově maže prázdné pomocné hladiny (LEGACY_EMPTY) → `tests/test_pipeline.py` vypíná při vykreslení jen existující hladiny.
Navazující etapa z 19/20: rozšíření schématu čtení (nové `drawing.type`, `views[]` s vlastním měřítkem, `not_to_scale`, nové `lines.kind` a šrafy, údaje oken) v `js/ai.js` + `reconstruct.py` + `dxfout.py` – až po sloučení `historie-cteni`.
Čeká na uživatele: účet Resend + secrets `RESEND_API_KEY`, `OWNER_EMAIL`, `WEBHOOK_SECRET` a nasazení funkce `zadost-o-pristup` (postup v zápisu 18).

## Další plánované sessions (2026-12-09)
1. ~~Vzhled appky~~ – hotovo a nasazeno 2026-12-09 ([15](2026-12-09_15_vzhled-appky.md)). Levnější čtení sloučeno a nasazeno ([16](2026-12-09_16_levnejsi-cteni.md)); ostré měření tokenů čeká na čtení s API klíčem, kritérium `test_tile_content` „realistický list“ citlivé na skvrny.
2. **Spolehlivost čtení a hluboký test** – žádná chyba nesmí spálit tokeny (každý bod selhání: síť, 429, paměť, vadný JSON, zavření appky, výpadek cloudu; předběžná kontrola před placeným čtením), pak kompletní test celé appky v Chromu i automaticky, oprava a opakování do čistého výsledku.
3. Rozpoznání zdí ve vektorizaci (spojování, vnější zdi, rohy, tloušťka z kót).

## Zpětná vazba z prvního reálného testu (2026-12-07)
- Čtení vynechává čáry, izolace, druhy šraf a vnější kóty. Uživatel požaduje „výstup v AutoCADu 1:1 s fotkou“, se vším, co je na papíře.
- Průjezd telefonem nedává pokyny a nechytá se výkresu, výsledný sken je rozmazaný se zdvojenými čarami.
- Řeší sessions *vektorizace-1-1*, *detailni-cteni-ai* a *skenovani-presnost* podle [`../pravidla-vykresu.md`](../pravidla-vykresu.md).

## Otevřené problémy
1. Robustnost pro σ 1,0 % (dveře) nedokončena, viz [03](2026-12-07_03_presnost-jadra.md).
2. Skvrny jasu ve složeném skenu.
3. Git není v PATH pro už běžící sessions: použít `C:\Program Files\Git\cmd\git.exe` nebo restartovat appku.
4. Výkon v telefonu: skládání trvá na PC ~9 s, ve WASM bude 3–5× pomalejší. Možná zmenšit ECC.
5. Paměť Pyodide + OpenCV na starších iPhonech.
6. Kamera na iOS: `ImageCapture` chybí, detailní snímky se berou z videa (4K). Ověřit kvalitu.
7. HTTPS pro kameru na telefonu: dočasně tunel (cloudflared), trvale hosting (GitHub Pages, Netlify nebo Cloudflare Pages). Potřebuje souhlas uživatele (zveřejnění adresy).
8. Prompt pro Claude zatím není vyladěný na skutečných výkresech. Potřeba reálné skeny.

## Na co čekáme od uživatele
- **Skutečný výkres** (fotka telefonem nebo sken) do `testovaci-vykresy/`. Je to nejdůležitější vstup pro ladění.
- API klíč Anthropic, aby šlo vyzkoušet skutečné čtení výkresu.
- Kde je AutoCAD (jiné PC, AutoCAD Web?), aby šel ověřit výsledný DXF.
- Souhlas s dočasnou veřejnou HTTPS adresou pro test na telefonu.

## Jak spustit testy
```bash
python tests/make_synthetic.py
```
```bash
python tests/test_scan.py
```
```bash
python tests/test_pipeline.py foto 0.3
```
Výstupy: `tests/data/out/` (`vystup.dxf`, `vystup_render.png`, srovnaný a složený sken).
Python: 3.12 z `%LOCALAPPDATA%\Programs\Python\Python312`; balíčky `ezdxf==1.4.5 opencv-python-headless==4.11.0.86 numpy==2.2.5 matplotlib pillow` (stejné verze jako v Pyodide 0.28.3).

## Nápady do budoucna
- Zabalit PWA do App Store / Google Play (Capacitor), až bude potřeba.
- Malý server s klíčem, pokud appku bude používat víc lidí.
- Bloky dveří a oken jako skutečné bloky AutoCADu (INSERT) místo čar.
- Řezy a pohledy (zatím je laděný hlavně půdorys).
- Vícelistové projekty: propojení listů a společné razítko.
