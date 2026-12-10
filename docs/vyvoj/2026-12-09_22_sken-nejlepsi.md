# 2026-12-09 / 22 – Nejlepší podklad ze skenu: rešerše, oprava zkreslení objektivu, kontrola kvality fotky

Větev `claude/sken-nejlepsi-fffe15`. Úkol: ověřit, jestli tři stávající režimy (jedna fotka, detailní sken z více fotek, průjezd zblízka) jsou to nejlepší, co dnes webová appka v telefonu umí, a doplnit to, co přesnost prokazatelně zlepší. Stávající režimy zůstaly beze změny chování, jen dostaly kontrolu kvality.

## 1. Výchozí stav (analýza kódu a zápisu 10)
- **Jedna fotka**: `<input capture="environment">` → nativní fotoaparát (iPhone: plné rozlišení 12–48 Mpx, Smart HDR/Deep Fusion, převod HEIC→JPEG při nahrání) → `Img.toGray` (strop 16,7 Mpx kvůli canvasu v iOS) → `detect_page` (Otsu + Canny, subpixelové okraje `refine_edges_fullres`) → ruční doladění rohů s lupou → `rectify` jednou homografií. Na syntetice 0,10 / 0,16 / 0,21 mm (medián / p90 / max posunu kresby), ~172–217 DPI.
- **Více fotek**: přehled + 6 částí nativním fotoaparátem, SIFT/ORB + ECC + lokální dorovnání po dlaždicích (`_local_align`), 400–600 DPI. 0,09–0,11 mm medián.
- **Průjezd**: `getUserMedia` 4K ideal, `ImageCapture.takePhoto` (jen Android Chrome), JS optický tok + gyroskop, automatické ukládání ostrých a klidných snímků (`should_capture`). Přehled z videa (1080p ≈ 75–90 DPI) je slabé místo; přehled fotkou je výrazně lepší.
- **Chybělo**: (a) korekce zkreslení objektivu – geometrie stála na jedné homografii ze 4 rohů, takže soudkovitost/poduškovitost se propsala do celého listu; (b) jakákoli kontrola kvality fotky před srovnáním (rozmazání, rozlišení, světlo, odlesk, šikmý pohled); u částí z více fotek se hodnotila jen shoda lícování (`ncc`), ne ostrost.

## 2. Rešerše (stav 2026)
| Možnost | iOS Safari | Android Chrome | Závěr pro appku |
|---|---|---|---|
| `<input capture>` → nativní fotoaparát | plné rozlišení, HDR, Deep Fusion, vícesnímkové skládání v ISP, oprava zkreslení hlavního objektivu v ISP | spustí fotoaparátovou appku, plné rozlišení | **nejkvalitnější fotka, kterou web dostane** – zůstává hlavní cestou (jedna fotka, přehled, části) |
| `getUserMedia` | video max. ~1080p–4K podle zařízení, bez HDR fotky; dříve strop 1280×720 | až 4K | jen pro živé navádění (průjezd), na přehled ne |
| `ImageCapture.takePhoto` | podpora nejasná/částečná (caniuse si protiřečí) | ano, plné rozlišení foto senzoru, ale bez pipeline fotoaparátové appky | stávající fallback stačí |
| ostření/expozice/svítilna (`focusMode`, `torch`) | omezené | `torch` ano, `focusMode` dle zařízení | svítilna už je v průjezdu; blesk/svítilna u tužky spíš škodí (odlesk grafitu) |
| WebCodecs / vlastní stacking snímků videa | ano | ano | **nemá smysl**: 4K video (8 Mpx, komprese, bez HDR) proti 12–48 Mpx nativní fotce s vícesnímkovým skládáním v ISP; super-resolution z videa by jen dohánělo, co nativní foto už dělá |
| VisionKit (dokumentový skener iOS) | jen nativní appka | – | ve webu nedostupné |

Profesionální postupy (Microsoft Lens, Adobe Scan, Genius Scan, CamScanner, Scanbot): detekce okraje → homografie → vyrovnání světla/odstranění stínu → (Adobe, Scanbot) dewarping zvlněných stran neuronovou sítí, (Genius Scan) vícesnímkové zachycení. Měřítko 1:1 nehlídá žádná z nich – jsou to OCR skenery, ne měřicí. Naše appka má navíc dorovnání podle kót a lokální dorovnání detailů na přehled, což je pro 1:1 víc než dewarping „od oka“.

Alternativy mimo telefon: plochý skener A3 (300–600 DPI, geometrická chyba ~0,1–0,3 mm na A3, bez perspektivy) nebo velkoformátový skener v copy centru (stejné, plus formáty A2+) jsou pořád přesnější a rychlejší než jakýkoli telefon; appka je načte přes Import PDF/obrázku. Kopírka s „Scan to PDF“ 300 DPI stačí.

## 3. Tabulka postupů
| Postup | Přínos pro přesnost (A3) | Náročnost | V PWA | Stav |
|---|---|---|---|---|
| Oprava zkreslení objektivu z okrajů listu | při 1–2 % soudkovitosti v rohu 0,29–0,50 → 0,12–0,13 mm medián, max 0,41–0,85 → 0,21–0,51 mm; bez zkreslení beze změny | střední | ano (Python) | **hotovo** |
| Kontrola ostrosti / rozlišení / světla / odlesku / šikmosti s výzvou „Vyfotit znovu“ | zabrání vstupu fotek, které zhoršují přesnost (σ 2,5 px: p90 0,28 mm, ostrost 12 %; pohyb 9 px: p90 0,27 mm; σ 4 px / pohyb 17 px: max 20–24 mm) | nízká | ano | **hotovo** |
| Kontrola ostrosti každé části ve více fotkách | totéž pro detaily 550 DPI | nízká | ano | **hotovo** |
| Kalibrace šachovnicí | stejná oprava jako z okrajů listu, ale vyžaduje tisk vzoru a kalibraci každého telefonu | vysoká pro uživatele | šlo by | nedělá se – okraje listu dávají k1 s chybou < 0,001 zadarmo |
| Lepší odstranění stínu | **žádný měřitelný přínos**: stín 30 % i 65 % → stejný posun 0,10 / 0,15 mm (`normalize_contrast` + `_flatfield` už vyrovnávají) | – | – | ponecháno |
| Stacking / super-resolution snímků videa | horší než jedna nativní fotka (viz rešerše) | vysoká | ano | nedělá se |
| Dewarping zvlněného papíru | lokálně už řeší `_local_align` (více fotek); u jedné fotky by chtěl model zvlnění z kresby – zbytek ~0,2 mm max | vysoká | ano | otevřené |
| Automatické cvaknutí při ostrosti a klidu | u nativního fotoaparátu web neovládá spoušť; v průjezdu už je (`should_capture`) | – | jen video | beze změny |
| Navádění (světlo, kolmost) | po vyfocení hlášení s čísly (DPI, šikmost, stín, odlesk); během focení nativní appka navádění neumožňuje | nízká | ano | **hotovo** jako kontrola po vyfocení |
| Plochý / velkoformátový skener | nejlepší (bez perspektivy a zvlnění) | mimo appku | import | doporučení v návodu (viz níže) |

## 4. Změny
### `py/vykresy/scan.py`
- `refine_edges_fullres(..., return_points=True)` vrací i subpixelové body 4 okrajů listu.
- **Zkreslení objektivu**: model s jedním koeficientem `x_d = c + (x_u − c)(1 + k1·r²)`, střed = střed fotky, r normované polovinou úhlopříčky; `lens_distort`, `lens_undistort` (pevný bod), `estimate_lens_k1` (mřížka 33 hodnot + zlatý řez, minimalizuje kolmé odchylky bodů každé strany od přímky). Použije se jen když okraje narovná výrazně a konzistentně: RMS > 0,5 px, po opravě < 60 %, zlepšení na ≥ 3 stranách ze 4, |k1| < 0,078. Zvlněný papír (prohnutá jen 1–2 strany, ve stejném směru) tak k1 nepředstírá – na syntetice se zvlněním 0,6 mm k1_fit 0,0003, nepoužito.
- `detect_page(..., lens_correction=True)`: s opravou počítá rohy jako průsečíky přímek v prostoru bez zkreslení a vrací je zpět na fotku (zelená kolečka sedí na skutečných rozích), plus `"lens"`.
- `rectify(..., lens=)`: s k1 ≠ 0 převzorkuje výstup → homografie → model objektivu → fotka jedním `remap`, po pásech ~2 Mpx (paměť v Pyodide). Bez k1 beze změny (`warpPerspective`).
- **Kontrola kvality**: `line_blur` (rozmazání podle šířky čar v prostoru měřítek: σ²-normovaná druhá derivace ve 4 směrech, maximum při σ = s·√2, odečte se vlastní šířka tenké čáry 0,25 mm; výřez zmenšen na ~10 px/mm; poměr směrů → rozmazání pohybem), `photo_quality` (DPI v nejhorším místě listu z Jakobiánu homografie, rozmazání v 5 místech ~40 mm, jas papíru p5/p95, přepálené pixely, poměr DPI blízké/vzdálené strany = šikmost; seznam problémů česky s úrovní `bad`/`warn`), `part_quality` (ostrost fotky části). Hranice `Q_*` nastaveny podle měření níže. Při uříznutém listu (`partial`) se hlásí jen to, protože měřítko je nespolehlivé (na skutečné detailní fotce iPhonu by jinak vyšlo falešné „rozmazané 0,37 mm“).
- Předchozí pokus s metodou dvojího rozostření (poměr gradientů po σa/σb) **nefungoval**: slabá tužka má gradient jen 2–6 úrovní jasu a čáry jsou tenké (2–3 px), odhad se nasytil kolem 1–2 px a pro σ ≥ 2,5 px vracel nic.

### `py/vykresy/api.py`
- `load_photo(paper=)` uloží odhad objektivu do stavu a vrací `quality`; `rectify` ho použije (role sheet i reference → zlepší i přehled pro průjezd a více fotek) a vrací `lens_k1`; `add_photo` vrací `quality` části. Kontrola je v `try`, skenování nikdy nezablokuje.

### JS / HTML / CSS
- `js/corners.js`: rámeček kvality na obrazovce rohů (zelený/oranžový/červený, čísla DPI, rozmazání, „opraveno zkreslení objektivu x %“, seznam problémů) + tlačítko **Vyfotit znovu** (`opts.quality`, `opts.onRetake`), záznam do diagnostiky.
- `js/app.js` (jen 2 řádky v `fromPhotoFile`): `paper` do `load_photo`, `quality` a `onRetake` do `Corners.open`.
- `js/multishot.js`: kvalita přehledu v rohách; rozmazaná část zůstane napasovaná, ale dostane ⚠ a toast, u `bad` zůstane jako další krok „Vyfotit část N znovu“.
- `js/sweep.js`: kvalita přehledu v rohách (u přehledu z videa ukáže nízké DPI → motivuje k tlačítku Fotoaparát).
- `index.html` (`#cornerQuality`, `?v=`), `css/style.css` (`.qbox`), `sw.js` VERSION v13, `js/worker.js` PY_VERSION.
- `tests/test_sken_kvalita.py` (nový), `tests/test_scan.py` předává `lens` do `rectify`.

## 5. Výsledky (`python tests/test_sken_kvalita.py`, syntetická fotka A3 4032×3024, slabá tužka, zvlnění 0,6 mm, stín)
### Zkreslení objektivu (posun kresby medián / p90 / max, mm papíru, 48 míst listu)
| k1 (zkreslení v rohu fotky) | rohy px bez / s opravou | bez opravy | s opravou | odhad k1 |
|---|---|---|---|---|
| 0 | 2,5 / 2,5 | 0,10 / 0,16 / 0,21 | 0,10 / 0,16 / 0,21 | 0,0003, nepoužito |
| −0,003 (0,3 % soudk.) | 2,7 / 2,7 | 0,12 / 0,19 / 0,26 | 0,12 / 0,19 / 0,26 | −0,0029, nepoužito (pod prahem) |
| −0,01 (1 % soudk.) | 6,0 / 2,1 | 0,29 / 0,38 / 0,41 | **0,13 / 0,16 / 0,21** | −0,0094 |
| −0,02 (2 % soudk.) | 11,8 / 2,1 | 0,50 / 0,81 / 0,85 | **0,12 / 0,18 / 0,51** | −0,0200 |
| +0,01 (1 % podušk.) | 8,1 / 2,1 | 0,29 / 0,37 / 0,39 | **0,13 / 0,16 / 0,21** | +0,0107 |
Čas `detect_page` + `rectify` 0,6 s → 1,2 s (CPython, s opravou). Čísla se mezi běhy liší o ±0,02 mm (náhodný šum renderu).

### Rozmazání (fotka ≈ 172 DPI) – odhad proti skutečnosti a dopad na přesnost
| případ | skutečné σ mm | odhad (medián míst) | posun kresby mm | ostrost* | kontrola |
|---|---|---|---|---|---|
| ostré σ 0,8 px | 0,12 | 0,00 | 0,10 / 0,16 / 0,23 | 44 % | OK |
| σ 1,5 px | 0,22 | 0,19 | 0,13 / 0,17 / 0,23 | 34 % | mírně rozmazané |
| σ 2,5 px | 0,37 | 0,40 | 0,17 / 0,28 / 0,72 | 12 % | rozmazané → vyfotit znovu |
| σ 4 px | 0,59 | 0,62 | 0,33 / 0,75 / 20,1 | 4 % | rozmazané |
| pohyb 9 px | 0,38 | 0,35 (směrové 1,7×) | 0,15 / 0,27 / 0,30 | 19 % | rozmazané, „telefon se pohnul“ |
| pohyb 17 px | 0,73 | 0,46 (2,1×) | 0,82 / 1,40 / 24,3 | 1 % | rozmazané |
*ostrost = Laplacián proti ideálnímu listu (jako v zápisu 10). Odhad sleduje skutečné σ od ~0,2 mm výš (pod tím ho schová vlastní šířka čáry).

### Světlo, odlesk, rozlišení
| případ | čísla | posun kresby | kontrola |
|---|---|---|---|
| stín 30 % | světlo 0,52 | 0,08 / 0,14 / 0,23 | OK |
| hluboký stín 65 % | světlo 0,33 | 0,10 / 0,16 / 0,22 | OK (vyrovnání stačí) |
| tma, expozice 35 % | papír 59 | 0,15 / 0,22 / 0,30 | málo světla |
| odlesk | 1,2 % přepáleno | 0,09 / 0,15 / 0,22 | odlesk |
| list malý v záběru | 81–98 DPI | 0,09 / 0,22 / 0,25 (v 1. běhu max 21,9) | nízké rozlišení (bad) |
| hodně šikmo | 128–235 DPI | 0,08 / 0,15 / 0,28 | nízké rozlišení + šikmo |

### Ostatní
- `tests/run_all.py`: **PASS 6/6** (dokonalý / foto / průjezd × σ 0,3/0,6), stejné hodnoty jako před změnou – na datech bez zkreslení se k1 nepoužije (foto.jpg 0,0004, overview_photo 0,0005, overview_video 0,00004, multi overview 0,0001).
- Skutečné fotky iPhonu (`testovaci-vykresy/`, jen lokálně): všechny 4 mají list uříznutý okrajem → kontrola hlásí jen „List není celý v záběru“; zkreslení se z nich odhadnout nedá (chybí celé okraje). Výřezy jsou ostré.
- Prohlížeč (Pyodide, lokální server): jedna fotka s k1 −0,02 a rozmazáním → rámeček „Fotka není dost dobrá (175 DPI, rozmazání 0,33 mm, opraveno zkreslení objektivu 2,0 %)“ + Vyfotit znovu; Srovnat → list 420×297 mm 223 DPI bez chyb v konzoli. Více fotek (simulace): přehled „Kvalita fotky v pořádku: 195 DPI“, část 1 napasována 553 DPI, rozmazání 0 mm. Průjezd s kamerou neověřen (není kamera).

## 6. Doporučení k focení (pro NAVOD.md – sloučí hlavní session)
- Nejpřesnější je plochý skener A3 / copy centrum (300 DPI, PDF) → Import.
- Telefonem: hlavní fotoaparát (ne ultraširoký 0,5×, ten má velké zkreslení), list celý v záběru se všemi 4 rohy a s okrajem stolu kolem, telefon kolmo nad středem (opřený o stoh knih / stativ), rovnoměrné denní světlo bez blesku a bez svítilny (lesklá tužka v odlesku mizí), list zatížit na rozích, aby ležel rovně. Pro výstup 1:1 použít Detailní sken z více fotek.

## Otevřené / příprava
- Oprava zkreslení potřebuje celé 4 okraje listu; u uříznutého listu se nepoužije. Malé zkreslení (< ~0,5 % v rohu) je pod prahem (vliv ~0,02 mm).
- Ověřit na skutečném iPhonu: hodnota k1 hlavního fotoaparátu (očekávám < 0,005 po ISP) a falešné poplachy kontroly ostrosti na tlustých/měkkých čarách (hranice `Q_WARN_BLUR_MM` 0,18, `LINE_S0_MM` 0,25).
- Rychlost v Pyodide na telefonu: `photo_quality` ~0,3–0,6 s, `rectify` s opravou +1–1,5 s (CPython).
- Dewarping jedné fotky (zvlnění bez detailních fotek) zůstává otevřený.
