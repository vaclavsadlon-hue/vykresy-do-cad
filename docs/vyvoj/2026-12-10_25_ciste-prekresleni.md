# 25 – Čisté překreslení podle porozumění (místo obtažení)

Datum: 2026-12-10 · větev `claude/ciste-prekresleni-b320a7` · vedlejší session (sdílené soubory slučuje hlavní session)

## Cíl
Skutečná fotka `IMG_3255` dávala v AutoCADu 2027 nepoužitelný výsledek. Bylo v něm asi 4100 obtažených entit: 1369 TEXT_KRESBA, 954 SRAFA_KRESBA a 419 KOTY_KRESBA. Zdi byly rozpadlé na tečky, list zkosený a okraje fotky černé. Projektant potřebuje výkres **čistě překreslený podle kót**:
- zdi jako uzavřené obrysy se šrafou
- skutečné kóty
- osy s bublinami
- rozvržení A3 v měřítku
- sken jen jako vypnutý podklad

## Postup (včetně slepých uliček)
1. **Dorovnání listu.** `scan.straighten` hledá dlouhé čáry Houghovou transformací a skoro-identickou homografii řeší Gauss–Newtonem se 4 parametry, s robustním vyřazením odlehlých čar. Tmavé okraje dotýkající se kraje vybělí (`whiten_outside`).
   - Odchylka čar klesla z 2,7° na 0,50° (90. percentil) a trvá asi 2,5–4 s.
   - První verze s rozlišením π/3600 na 2400 px trvala 11,8 s, proto se přešlo na π/1800 na 1800 px.
   - Zbytek asi 0,35° na levých svislicích není projektivní (objektiv nebo prohnutý papír). Ponecháno.
   - Uložený list projektu se znovu nedorovnává, jinak by se posunuly souřadnice čtení. Dorovnává se jen při `set_sheet(straighten=True)`.
2. **Model z čtení.** `Reconstructor` dostal:
   - osy (`prep_axes`, přichycení k tenkým čarám skenu do 2 mm)
   - `_extras`: osy s bublinami, výškové kóty, značky, poznámky, šrafy oblastí, izolace
   - `px_affine` pro přesné vložení skenu
   - odděleně měřítko popisu (normalizované 1:50) a skutečný poměr z kót (1:35)
3. **Krátké kóty.** Kóta 30 mm se chytala špatné vynášecí čáry, protože rovnoběžky 527 a 539 px splývají. Pomohlo dvojí: `_tiny_dims` zkouší virtuální bod vzdálený o hodnotu kóty a nechá variantu s nižší cenou nejmenších čtverců, a v řetězu je povolena stejná čára pro drobnou kótu. Kót, jejichž geometrie nesedí s napsanou hodnotou o víc než 5 mm, bylo 9, nyní 5.
   - Virtuální bod nemá vazbu na sken (`global` / `gap` řádky se pro něj vynechávají).
   - Zbylých 5 (900/907, 1150/1157, 2330/2324, 230/236, 30/24) jsou skutečné nesoulady ve výkresu. Nehádá se. Nové **měkké nejisté místo** „kóty spolu nesouhlasí“ ukáže, o kolik a kde, a uživatel opraví nebo potvrdí.
4. **Nejistá místa.** `Reconstructor.uncertain()` vrací položky se stabilními klíči: měřítko, nečitelná nebo nejistá kóta, tvrdý i měkký rozpor kót, zeď bez opory ve skenu, šikmá zeď, nezadaná tloušťka, nečitelné oblasti, nejisté texty, nesedící plocha a varování AI. Potvrzení se ukládá do `ai.confirmed`.
5. **Čistý DXF** (`dxfout.export`, přepsán celý od `export` dál):
   - zdi jako uzavřené `LWPOLYLINE` podle materiálu na ZDIVO_NOSNE a ZDIVO_PRICKY s **asociativní** šrafou; materiál „unknown“ se nešrafuje a nejde do legendy
   - okna a dveře jako bloky s atributy
   - skutečné `DIMENSION` ve stylu KOTY, krátké texty mimo čáru
   - osy CENTER zkrácené k bublině a bubliny na OSY_ZNACKY
   - značky, výškové kóty (blok), šrafy oblastí a legenda
   - rozvržení: nejmenší ISO list na šířku, výřez 1:S na střed
   - prázdné hladiny se vyčistí
   - obtažená kresba jde **jen** do vypnuté netiskové hladiny `PODKLAD` (XDATA `VYKRESY_SKEN` s původní hladinou); sken jako `IMAGE` ve vypnuté hladině `SKEN`, přesně pod výkresem
6. **Bez čtení Claude se hotový výkres neexportuje.** `export_podklad` vytvoří `*_PODKLAD.dxf` s výrazným nápisem „PODKLAD K PŘEKRESLENÍ – NENÍ HOTOVÝ VÝKRES“. V appce je k tomu tlačítko „Podklad k překreslení“.
7. **Appka:**
   - V Kontrole je první záložka **„K potvrzení“** s tlačítkem Potvrdit a přiblížením na místo.
   - Export je zablokovaný rámečkem „N míst není potvrzeno“. Volby jsou „Projít na Kontrole“ a „Exportovat i tak“; výjimka se zapíše do historie operací.
   - Vektorizace kresby je ve výchozím nastavení vypnutá (`settingsVer 3` s migrací).

## Soubory
- `py/vykresy/scan.py`: `straighten`, `_long_lines`, `whiten_outside`
- `py/vykresy/model.py` (nový): model výkresu jako JSON
- `py/vykresy/api.py`: `_straighten`, `c_export_podklad`, `c_model_json`, `uncertain` a `scale_real` ve výsledku, protokol „NEJISTÁ MÍSTA“
- `py/vykresy/reconstruct.py`: `STD_SCALES`/`std_scale`, `prep_axes`, `_tiny_dims`, `solve_axis(virt, commit)`, `_extras`, `uncertain`, `px_affine`
- `py/vykresy/dxfout.py`: nový `export`, `export_podklad` a pomocné funkce `_wall_polylines`, `_dims`, `_axes`, `_marks`, `_levels`, `_podklad`, `_image`, `_layout_ext`
- `tests/cistota.py` (nový, metrika čistoty), `tests/test_pipeline.py`, `tests/run_all.py` (7. kritérium), `tests/test_real.py` (přepsán), `tests/vector_metrics.py`
- `index.html`, `js/app.js`, `css/style.css`
- verze:
  - `PY_VERSION 2026-12-10-ciste-prekresleni`
  - `worker.js?v=16`
  - `sw.js v19`
  - `style.css?v=9`, `pyrt.js?v=11`, `app.js?v=14`

## Výsledky
**IMG_3255 s ručně přepsaným čtením** (`tests/data/real/`, gitignorováno, necommituje se):

| | před (HEAD 3c3f8a6) | po |
|---|---|---|
| entit | 4110 | **622** (tiskne se 138, PODKLAD 475) |
| DXF | 1435 kB | 249 kB |
| zdi | 14 kusů obtažení, kótovaných 0 | 7 zdí, uzavřené obrysy, 0/58 nepravoúhlých hran |
| kóty | 419 obtažených úseků | **53/53 DIMENSION** (5 nesedí > 5 mm, hlášeno k potvrzení) |
| šrafy zdí | obtažené | asociativní 1/1 (cihla) |
| ze skenu v tisku | vše | **0** |
| rozvržení | – | A3 1:50 |
| audit | 0 | 0 |
| sken pod výkresem | – | odchylka medián 0,12 mm, max 0,86 mm papíru |

Nejistých míst k potvrzení je 9: měřítko, rozpor svislých kót a vodorovné kóty 30, nezadaná tloušťka, nečitelné oblasti, nejistý text „1000“ a další. Srovnávací obrázek před/po zůstává mimo git, protože obsahuje skutečný výkres.

**Syntetika `tests/run_all.py`: PASS 6/6.**
- zdi 10–18 mm, plochy ≤ 0,36 %
- pokrytí 98,91–99,31 %, falešné 0,75–0,80 %
- čistota: 0 ze skenu v tisku, 0 nepravoúhlých hran; 1 kóta ≠ hodnota, a to záměrně chybná kóta 345 v syntetice

**Testy appky** (lokální server, port 8771):
- `test_odolnost` 63/63
- `test_uspora` 28/28
- `test_historie` 32/32
- `test_spolehlivost` (`?cloud=fake`) 33/33, včetně exportu DXF s auditem po pádech

UI je ověřené v prohlížeči: záložka K potvrzení (9 položek) a blokace exportu s rámečkem.

**AutoCAD 2027:** viz oddíl „Kontrola v AutoCADu 2027 a hláška ISM“.

## Model výkresu jako samostatný JSON (na žádost hlavní session)
Model je teď samostatný JSON, oddělený od kreslení. Kreslit z něj může i souběžná session „Kreslení přímo v AutoCADu a výstup DWG“ (AutoCAD nativně → DWG).
- **Kód:**
  - nový `py/vykresy/model.py` (`dumps`/`loads`, formát `vykresy-model` verze 1)
  - příkaz jádra `model_json`
  - `Reconstructor.run()` nově vrací i `wall_items` (osa, tloušťka, materiál a opora každé zdi)
  - `model.py` je přidaný do `PY_FILES` ve workeru a do precache v `sw.js`
- **Popis formátu:** [`docs/model-vykresu.md`](../model-vykresu.md).
- **Testovací model IMG_3255:** `tests/data/real/IMG_3255_model.json` (75 kB, bez podkladu 35 kB). Je lokální a gitignorovaný. Vytváří ho `tests/test_real.py`.
- **Ověření:** DXF z načteného JSON se po hladinách a typech entit shoduje s DXF kresleným přímo. Shoda je součástí podmínky PASS v `test_real`.
- **Verze:**
  - `PY_VERSION 2026-12-10-model-vykresu`
  - `worker.js?v=17`
  - `sw.js v20`
  - `pyrt.js?v=12`

## Kontrola v AutoCADu 2027 a hláška ISM
**První soubor** `IMG_3255_cisty_vykres.dxf` otevřel uživatel; snímky jsem dělal přes computer use.
- **Model:** zdi jsou rovné uzavřené obrysy se šrafou, kóty skutečné, osy mají bubliny 3 a 4 a je tam legenda.
- **Šrafa:** vybraná cihelná šrafa je v editoru šraf „Asociativní“.
- **Rozvržení „A3 1-50“:** výřez je v měřítku. Náhled tisku je černobílý, hladiny KONTROLA a SKEN se netisknou.
- **Vady:** výškové kóty +5,600 a +5,830 se překrývají a text kóty 230 leží přes značku DOB.

**Hláška „Proxy informace – chybějící aplikace ISM“** se při otevření objevila.
- **Příčina:** v CLASSES byly čtyři třídy aplikace ISM (RASTERVARIABLES, IMAGE, IMAGEDEF, IMAGEDEF_REACTOR). Tři z nich přidal rastr skenu v hladině SKEN. Třídu RASTERVARIABLES zapisuje ezdxf do **každého** DXF, i bez obrázku. Jiné neznámé objekty v souboru nejsou.
- **Oprava:**
  - Rastr se do DXF nedává (`dxfout.export(..., embed_image=False)`).
  - `_strip_raster_classes` odstraní třídy ISM ze sekce CLASSES, pokud výkres žádný rastr nemá. Totéž platí pro `export_podklad`.
  - Sken se dodává zvlášť: obrázek se čtvercovými pixely (`square_size`) a skript `<název>_sken_pripojit.scr` (`attach_info`). Skript sken připojí do hladiny SKEN přesně pod výkres a odsune ho dozadu (DRAWORDER).
  - Appka přidává skript do exportního balíčku i k podkladu, přibalí ho ke stažení obrázku a v protokolu je ruční postup (bod vložení a měřítko).
- **Ověření:**
  - Uživatel otevřel `IMG_3255_cisty_vykres_2.dxf` v AutoCADu 2027 **bez hlášky**.
  - Audit 0 chyb a v souboru nikde text „ISM“.
  - `test_real` hlídá, že v DXF nejsou třídy rastru (podmínka PASS).
  - V appce (Pyodide) `export_package` vrací dxf + jpg + scr + txt a DXF neobsahuje ISM.
- **Neověřeno:** přesnost připojení skenu skriptem přímo v AutoCADu. Okno AutoCADu se mi nepodařilo vrátit do popředí. Zbývá také ověřit, že AutoCAD bere JPEG bez rozlišení jako „bez jednotek“, tedy šířka = měřítko.
- **Verze:**
  - `PY_VERSION 2026-12-10-bez-rastru`
  - `worker.js?v=18`
  - `sw.js v21`
  - `pyrt.js?v=13`, `app.js?v=15`

## Příprava pro další práci
- Až bude k dispozici skutečná záloha čtení od hlavní session, nahradit ruční přepis v `tests/data/real/IMG_3255_cteni.json` a zopakovat `tests/test_real.py`.
- Drobné překryvy textů: výškové kóty +5,600 a +5,830 u sebe, text kóty 230 přes značku DOB. Doplnit odsouvání textů od značek.
- Nesoulady kót řešit přesnějším čtením. Model je teď hlásí, místo aby je skrýval.
- Zbytkové zkosení asi 0,35° na okraji fotky (nelineární) by šlo řešit mřížkovou korekcí.
