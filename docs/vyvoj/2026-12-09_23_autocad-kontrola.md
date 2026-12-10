# 23 – Kontrola výstupu v AutoCADu a profesionální úpravy DXF

Session `autocad-kontrola` (větev `claude/autocad-kontrola-5704cc`). Zápis se doplňuje průběžně.

## Cíl
Posoudit, jestli DXF z appky odpovídá tomu, jak se dnes v Česku profesionálně projektuje, a opravit, co je nesmyslné nebo nepoužitelné. Na hladinách a šrafách souběžně pracuje `knowhow-druhy`, proto jsou změny rozdělené po funkcích.

## Postup
1. **Čím otevřít.** AutoCAD 2027 je nainstalovaný mimo `C:/Program Files` (`C:\terezka\AutoCAD 2027\acad.exe`, verze pro vzdělávání, nalezeno přes zástupce v nabídce Start). Starší zápis „AutoCAD na PC není“ už neplatí.
   - Slepá ulička: `accoreconsole.exe` umí jen DWG. `DXFIN` ve skriptu se zasekne (3× „Příkaz:“ a pak nic), dávková kontrola AUDIT tudy nejde.
   - Ovládání GUI: dialog *Otevřít* mi nástroj pro ovládání počítače nepovolil (neumí ověřit cílovou složku). Soubory proto otevírá uživatel, snímky jsou v závěru.
2. **Výstupy z testů.** `tests/make_synthetic.py` a `tests/make_scan_data.py`, potom `tests/run_all.py`: výchozí stav PASS 6/6. Skutečná fotka `IMG_3255.jpeg` přes `tests/test_real.py`: audit 0, pokrytí 99,17 %, falešná kresba 1,22 %.
3. **Rozbor DXF** skriptem v ezdxf (hlavička, hladiny, styly, kóty, šrafy, duplicity) a vykreslením jen tisknutých hladin, jako by šlo o tisk.

## Nálezy (stav před opravou)
| # | Nález | Proč vadí profesionálovi |
|---|---|---|
| N1 | Hladiny `KONTROLA`, `KOTY_DOPLNENE`, `SKEN`, `RAM_LISTU`, `PODKLAD_*` se **tisknou** | Na tisku jsou červené kroužky „!10“ a kóty s otazníkem „1517?“ přes výkres (viz snímek *real_pred*). |
| N2 | **Dvojí kresba**: chytrý prvek (TEXT, DIMENSION, HATCH, obrys zdi, osa) leží přes tahy ze skenu | Na tisku je text dvakrát (Arial přes rukopis), šrafa dvakrát, osa dvakrát. OSNAP chytá dvě čáry přes sebe a výběr bere obojí. U syntetiky jde o 1 790 tahů, u skutečné fotky o 1 176. |
| N3 | Žádné **rozvržení** (prázdný `Layout1`) | Nejde rovnou tisknout v měřítku, chybí formát, výřez a CTB. |
| N4 | **Typy čar** z `ezdxf setup` jsou palcové (DASHED 1,5 + 1,3 jednotky), `LTSCALE = S·0,5`, `PSLTSCALE = 0` | Na tisku 1:100 vychází čárka 0,6 mm, čára vypadá jako plná. Ve výřezu rozvržení by měřítko nesedělo. |
| N5 | Smetí v souboru: 27 textových stylů (OpenSans, Liberation…), 13 kótovacích stylů `EZ_*` a `EZDXF`, `$DIMSTYLE = EZDXF`, `$TEXTSTYLE = OpenSans` | Nový text a kóta v AutoCADu nevzniknou stylem KOTY a písmem CZ. Uživatel musí čistit PURGE. |
| N6 | Proměnné kót v hlavičce (`$DIMSCALE = 1` …) nesouhlasí se stylem KOTY | AutoCAD ukáže „přepsání stylu“ a nová kóta má text 2,5 mm v modelu, tedy neviditelný. |
| N7 | Zdi od AI v hladinách `ZDIVO` (0,50) a `ZDIVO_SRAFA` | Neodpovídá pravidlům bod 9 (`ZDIVO_NOSNE` 0,70 / `ZDIVO_PRICKY` 0,35, `SRAFA_<materiál>`). |
| N8 | Okna a dveře jen jako volné čáry a oblouky | Nejde vybrat okno jako celek, spočítat okna, udělat výpis (DATAEXTRACTION). |
| N9 | Okna a dveře 0,25 mm | Pravidla bod 5: okna a dveře tenkou čarou 0,18. |
| N10 | „LEGENDA MATERIÁLŮ“ se vypíše i bez materiálů, ve hladinách `TEXT`, `ZDIVO`, `ZDIVO_SRAFA` | Prázdný nadpis navíc. Hladina `LEGENDA` z pravidel neexistovala. |
| N11 | `$LUPREC = 4`, `$LWDISPLAY = 0` | DIST ukazuje 4 desetiny mm. Tloušťky čar nejsou na obrazovce vidět. |
| N12 | Prázdné staré hladiny (`ZDIVO`, `CARY_OSTATNI`, `SKRYTE`, `PODKLAD_CARY`…) vedle nových | Dvě hladiny pro totéž mátnou. |

## Řešení (`py/vykresy/dxfout.py`, rozdělené po funkcích)
Seznam `LAYERS` je změněný jen u `OKNA` a `DVERE` (tloušťka 25 → 18). Nové hladiny jsou v `LAYERS_EXTRA`. Zkušební sloučení s `knowhow-druhy` (OSY → CENTER, nové hladiny, `lay_of`) proběhlo bez konfliktu.

| Funkce / konstanta | Co dělá | Nález |
|---|---|---|
| `ezdxf.new(setup=False)` v `export()` | nevznikají zbytečné styly, kótovací styly ani palcové typy čar | N5 |
| `LINETYPES_MM`, `_linetypes()` | DASHED 4/1,5, HIDDEN 2,5/1, CENTER 12/1,5/tečka/1,5, DASHDOT, DIVIDE, PHANTOM v **mm papíru** | N4 |
| `_header()` | `$INSUNITS 4`, `$MEASUREMENT 1`, `$LUPREC 0`, `$LTSCALE = S`, `$PSLTSCALE 1`, `$LWDISPLAY 1`, `$TEXTSTYLE CZ`, `$DIMSTYLE KOTY` a proměnné `$DIM*` zkopírované ze stylu KOTY | N4, N5, N6, N11 |
| `LAYERS_EXTRA`, `NOPLOT`, `LAYER_DESC`, `_layer_props()` | nové hladiny `LEGENDA`, `KRESBA_NAHRAZENA` (vypnutá, netiskne se), `VYREZY`. Netisknou se `KONTROLA`, `SKEN`, `RAM_LISTU`, `PODKLAD_*`, `MISTNOSTI_OBRYS`, `KOTY_DOPLNENE`, `KRESBA_NAHRAZENA`, `VYREZY`. Popisy hladin jsou česky. | N1 |
| `_replace_duplicates()` | Tahy ze skenu (XDATA `VYKRESY_SKEN`), které z ≥ 90 % leží do 0,6 mm papíru od chytrého prvku stejného druhu, přesune do `KRESBA_NAHRAZENA`. Druhy: text a kóta → `TEXT_KRESBA`, `KOTY_KRESBA`, `KOTY_VYSKOVE`; HATCH → `SRAFA_KRESBA`; obrys zdi → `KRESBA_ZDI`; osa → `OSY_KRESBA`. Používá rastrovou masku 0,25 mm papíru (cv2). Původní hladina zůstává v XDATA. `KOTY_DOPLNENE` (jen návrh) tahy nenahrazuje. | N2 |
| `_layout()` | Rozvržení `A3 1-100` (formát ISO podle velikosti listu), jeden zamčený výřez přes celý list v měřítku přesně 1:S, `DWG To PDF.pc3`, `monochrome.ctb`. Razítko se nepřidává, je na papíře, a tedy v kresbě (pravidlo „nic nepřidávat“). | N3 |
| `_wall_layer_of()` + úsek „zdivo“ v `export()` | obrysy zdí → `ZDIVO_NOSNE` / `ZDIVO_PRICKY` (podle toho, jestli obrys leží jen na příčkách), šrafy → `SRAFA_<materiál>` (`WALL_HATCH_LAYER`) | N7 |
| `_blocks()`, `_window()`, `_door()`, `_attribs()` | jednotkové bloky `OKNO` a `DVERE` s neviditelnými atributy `OZNACENI` a `SIRKA`. Použité v `export()` i ve `_vector()` (otvory ze skenu). | N8 |
| `LAYERS` `OKNA`, `DVERE` | 0,18 mm | N9 |
| úsek „legenda“ v `export()` | jen když jsou materiály, vše v hladině `LEGENDA` | N10 |
| `LEGACY_EMPTY`, `_purge_layers()` | smaže staré hladiny, jen když jsou prázdné | N12 |
| zpráva z `export()` | nové klíče `kresba_nahrazena`, `layout` | – |

Test: `tests/vector_metrics.py` počítá do pokrytí i hladinu `KRESBA_NAHRAZENA`. Kresba je v souboru dál, jen se netiskne.

## Výsledky
| | před | po |
|---|---|---|
| `tests/run_all.py` | PASS 6/6 | **PASS 6/6** (zdi 10–18 mm, plochy ≤ 0,36 %, pokrytí 98,91–99,31 %, falešná 0,75–0,80 %; čísla beze změny) |
| skutečná fotka: audit / pokrytí / falešná | 0 / 99,17 % / 1,22 % | **0 / 99,17 % / 1,22 %** |
| skutečná fotka: tisknuté entity | 4 110 | **2 777** (1 176 tahů pod chytrým prvkem, KONTROLA a otazníkové kóty se netisknou) |
| syntetika: tisknuté entity | 3 232 | **1 362** (1 790 tahů nahrazeno) |
| textové styly / kótovací styly | 27 / 14 | **2 / 2** (Standard + CZ, Standard + KOTY) |
| velikost DXF (fotka) | 1 638 kB | 1 434 kB |
| rozvržení | prázdný Layout1 | `A3 1-100`, výřez 1:100,00, zamčený, monochrome.ctb |

Snímky (vykreslení tisknutých hladin přes ezdxf) leží mimo repozitář ve scratchpadu session: `real_pred_detail.png` / `real_po_detail.png`, `synt_pred_detail.png` / `synt_po_detail.png`, `real_po_layout.png`. Snímky přímo z AutoCADu pořídí uživatel (viz Postup 1).

## Kontrolní seznam
| Bod | Stav |
|---|---|
| Jednotky mm, 1:1 (`INSUNITS 4`, `MEASUREMENT 1`) | vyhovuje |
| Hladiny: názvy podle pravidel bod 9 | opraveno (zdi od AI, legenda, staré prázdné hladiny) |
| Hladiny: barvy | vyhovuje (tisk přes monochrome.ctb, tloušťka je na hladině) |
| Hladiny: tloušťky | opraveno (OKNA, DVERE 0,18); ostatní odpovídají pravidlům bod 5 |
| Hladiny: typy čar | opraveno (metrické, LTSCALE = S, PSLTSCALE 1) |
| Hladiny: tisk | opraveno (NOPLOT) |
| ČSN EN ISO 13567 | zbývá: české kanceláře běžně používají popisné české názvy, kódy ISO 13567 (např. `A-221-M-`) by šly přidat jako alias nebo popis hladiny, rozhodne hlavní session |
| Šrafy: vzory a měřítko | vyhovuje (úhel a rozteč změřené ze skenu; ANSI31 1,43 mm na papíře) |
| Šrafy: asociativita | zbývá: HATCH nemá hraniční entitu (obrys zdi je z úseček). Chtělo by to uzavřené LWPOLYLINE obrysu a `hatch.associate()`. |
| Šrafy: dvojí šrafa (kresba + HATCH) | opraveno (`_replace_duplicates`) |
| Kóty: styl KOTY, ARCHTICK 1,5, text 2,5 mm × S, DIMDEC 0, desetinná čárka | vyhovuje; opraveno: hlavička `$DIM*` a `$DIMSTYLE` |
| Kóty: asociativita (DIMASSOC) | zbývá: kóty nejsou vázané na geometrii (chybí objekty DIMASSOC). Hodnota je správná a kóta se dá přesunout, ale při úpravě zdi se nepřepočítá. |
| Kóty doplněné z kresby (`KOTY_DOPLNENE`, „1517?“) | opraveno: netisknou se, jsou jen návrh ke kontrole |
| Texty: písmo CZ (arial.ttf), diakritika, výška v mm × S | vyhovuje (R2013 = UTF-8). Žádný text není v pixelech. |
| Texty AI vs. rukopis na jiném místě | zbývá: když AI umístí text o 2–4 mm vedle rukopisu (čísla místností, svislé kóty), zůstanou oba. Řešením je poloha textu z kresby (classify/reconstruct). |
| Osy | vyhovuje (OSY čára + kresba kroužků); opraveno: tahy čárkované osy pod čarou OSY se netisknou dvakrát |
| Bloky dveří a oken s atributy | opraveno (`OKNO`, `DVERE`, atributy OZNACENI, SIRKA) |
| Rozvržení s výřezem a razítkem | opraveno (A3 1:S, výřez přes celý list; razítko je z papíru v kresbě, nic se nepřidává) |
| PURGE / AUDIT | opraveno (styly, staré hladiny); `doc.audit()` 0 chyb ve všech 7 exportech |
| Použitelnost: měřit, kótovat, upravovat | lépe: nová kóta a text mají správný styl, OSNAP nechytá dvojí čáry. Zbývá asociativita kót a šraf. |
| Duplicitní čáry (stejné úsečky) | vyhovuje: 0 přesných duplicit LINE |
| Nespojené zdi | zbývá: u skutečné fotky jen 14 zdí, 0 kótovaných (zdi.py, mimo rozsah) |
| Černé skvrny v rozích zdí (`KRESBA_PLOCHY` SOLID) | zbývá: vektorizace přenáší kapky tuhy jako plné plochy (classify/vectorize) |

## Rozhodnutí (návrh pro ROZHODNUTI.md, sloučí hlavní session)
- Dvojí kresba se neřeší smazáním, ale přesunem tahů do vypnuté a netisknuté hladiny `KRESBA_NAHRAZENA`. V souboru je pořád „vše z papíru“ (pravidla 1.2) a tiskne se jen jednou.
- Typy čar jsou definované v mm papíru a `LTSCALE` se rovná měřítku. Platí to pro model i pro výřez (`PSLTSCALE 1`). Návrh 6 v `docs/knowhow/druhy-vykresu/pro-dxf.md` je tím vyřešený.
- Rozvržení nepřidává vlastní razítko. Razítko je součástí papíru, tedy kresby.

## Příprava pro další práci
- Asociativní šrafy a kóty: obrysy zdí jako uzavřené LWPOLYLINE (z `walls[mat]` loops), `hatch.associate(path, [pline])`. U kót vazba na vrcholy obrysu přes DIMASSOC (ezdxf ji neumí vytvořit, šlo by to až skriptem v AutoCADu).
- `_replace_duplicates` se dá ladit parametry `tol` (0,6 mm) a podílem (0,9). Pro texty, které AI posune, by pomohlo porovnat obsah textu s rozpoznaným tahem.
- AutoCAD 2027 je na `C:\terezka\AutoCAD 2027\`. Pro automatický AUDIT by bylo potřeba převést DXF na DWG (accoreconsole DXF neotevře).

## Kontrola přímo v AutoCADu 2027 (uživatel otevřel KONTROLA_po.dxf)
- **Model:** výkres se načte v mm 1:1, hladiny i barvy odpovídají. Kontrolní kroužky jsou na obrazovce vidět, ale netisknou se.
- **Rozvržení `A3 1-100` bylo prázdné** (chyba v první verzi). `page_setup(scale=1)` v ezdxf nebere 1 jako 1:1, ale jako index standardního měřítka 1 = 1/128″ = 1′. Hlavní výřez papíru tak dostal střed 322 560 a výšku 501 811 mm a AutoCAD ukázal prázdný papír. **Opraveno:** `scale=(1, 1)`. Hlavní výřez má teď střed (210; 148,5) a výšku 326,7 mm, výřez výkresu 420 × 297 mm v měřítku 1:100.
- **Hláška „Proxy informace – chybějící aplikace ISM“:** v DXF nejsou žádné proxy objekty. ISM je modul AutoCADu pro rastrové obrázky (třídy IMAGE / RASTERVARIABLES). Hláška se týká jen podkladu skenu v hladině `SKEN`. Stačí potvrdit výchozí „Zobrazovat proxy grafiku“, výkres se tím nemění. **Zbývá** ověřit, proč tato instalace AutoCADu ISM při otevření DXF nenačte. Kdyby to vadilo, dá se sken vynechat z DXF a vkládat ho až v AutoCADu (příkaz PŘIPOJIT / ATTACH).
- **DXF nebo DWG:** appka běží v prohlížeči telefonu (ezdxf v Pyodide) a umí zapsat jen DXF, protože DWG je uzavřený formát Autodesku. AutoCAD otevře DXF beze ztrát. Pro další práci stačí po otevření jednou *Uložit jako → DWG*.
- Pozor na zkratky v české verzi: `Z` není ZOOM, ale EKVIDISTANTA. Psaní příkazů s podtržítkem otevírá našeptávač, který nástroj pro ovládání přeruší.

### Ověření opravy v AutoCADu (KONTROLA_po2.dxf)
- **Rozvržení `A3 1-100`:** celý list A3 na papíru, výřez v měřítku 1:100. Opraveno.
- **Náhled tisku** (Výstup → Náhled): černobíle podle monochrome.ctb, tloušťky čar odpovídají hladinám. Netiskne se `KONTROLA`, `KOTY_DOPLNENE`, `SKEN` ani okraj papíru. Na tisku je kresba, kóty, šrafy a osové kroužky jednou. Vyhovuje.
- **Model:** zapnuté `$LWDISPLAY 1` dělalo z textů ze skenu šedé skvrny. AutoCAD kreslí tloušťku v pixelech nezávisle na přiblížení, takže při pohledu na celý výkres se tahy slijí. **Opraveno:** `$LWDISPLAY 0`, tloušťky se uplatní při tisku a v náhledu. Tlačítkem „Tloušťka čáry“ ve stavovém řádku si je uživatel může kdykoli zapnout.
- **Zbývá:** černé rohy na okraji listu jsou okraj papíru na fotce, které vektorizace přenesla jako plochy (`KRESBA_PLOCHY`). Chce to ořez kresby na hranici listu ve scan/vectorize.
