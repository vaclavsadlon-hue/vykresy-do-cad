# 40 – Styl kanceláře ve výstupech (session *styl-kancelare*, balík M)

## Cíl
Naučený styl kanceláře (`styl_kancelare.json` z `nastroje/uceni/uceni.py styl`, zápis 38) zapnout ve všech třech výstupech:
DXF z appky, DWG z AutoCADu (`autocad/nakresli.py`) a MCP server. Výkres pak vypadá jako od projektanta z kanceláře:
hladiny kanceláře (název, barva, typ a tloušťka čáry), kótovací styl podle měřítka (M50 pro 1:50, M100 pro 1:100 …)
a písmo kanceláře (ISOCPEUR). Bez stylu se nemění nic. K tomu tři drobnosti ze zápisu 38 (jednotky, slovník, razítko).

## Postup a rozhodnutí
- **Kde styl použít.** Generátor AutoCADu i `dxfout.py` mají jména hladin, stylu kót (`KOTY`) a písma (`CZ`) napevno
  na desítkách míst a jiná session teď mění `generator.py`, `vk_knihovna.lsp` a `mcp_server.py`. Proto se kreslí dál
  ve standardu appky a styl se použije **až na hotový výkres** (přejmenování / přesun). Změny ve sdílených souborech
  jsou pár řádků, logika je v nových modulech.
- **Slepá ulička (zvažováno, nepoužito):** dosadit jména kanceláře přímo do generátoru (mapa hladin všude, kde se
  píše `"KOTY"`) – zasáhlo by desítky řádků a kroky MCP serveru, které podle hladin nehledají, ale skupiny STAVBA
  znovu skládají. Dovětek na konci je idempotentní a kroky MCP fungují beze změny.
- **DXF:** kóty se v ezdxf vykreslují do bloků hned při `render()`, takže změna stylu potom by geometrii kót
  nepřekreslila. Proto dvě fáze: `dxf_priprav` před kreslením nastaví stylu `KOTY` hodnoty kanceláře a písmu `CZ`
  font kanceláře; `dxf_dokonci` po kreslení přejmenuje `KOTY → M100`, `CZ → ISOCPEUR` a přesune entity na hladiny kanceláře.
- **AutoCAD:** `vk:kancelar` (AutoLISP v `kancelar_acad.py`, ne v `vk_knihovna.lsp`) na konci programu:
  hladina kanceláře neexistuje → hladina appky se přejmenuje (`entmod` skupiny 2); existuje → entity (i atributy
  a obsah pojmenovaných bloků) se přesunou a prázdná hladina appky se smaže `-PURGE`. Kótovací styl kanceláře se uloží
  přes `-DIMSTYLE _S` a kóty dostanou jeho jméno (`entmod` skupiny 3) – AutoCAD je přegeneruje (ověřeno: blok kóty
  má `_Oblique` a text ISOCPEUR). Pak `-PURGE` stylu `KOTY` a písma `CZ`.
- **Mapování hladin generátoru:** styl mapuje podle hladin `dxfout` (ZDIVO, ZDIVO_SRAFA, SKRYTE …). Hladiny generátoru
  se na ně převádějí tabulkou `kancelar.APP_KLICE` (např. `SRAFA_CIHLA → ZDIVO_SRAFA`, `MISTNOSTI → TEXT`,
  `DVERE → OKNA`, jen když se hladina kanceláře jmenuje i po dveřích – `DVERE_OKNA`).
- **Netisknutý cíl se nepoužije:** mapování `RAZITKO → RAMECEK` ve skutečném stylu by razítko schovalo
  (RAMECEK je hladina výřezu, netiskne se). Pomocné hladiny appky (KONTROLA, VYREZY, PODKLAD, SKEN …) se nemapují nikdy.
- **Kótovací styl podle měřítka:** styl kanceláře se stejným DIMSCALE (M50 pro 1:50); když chybí, vezme se
  nejpoužívanější styl s DIMSCALE a pojmenuje `M{S}`. Styly bez DIMSCALE s hodnotami ve výkresových jednotkách
  (Standard s dimtxt 125) se neberou.
- **Bezpečnost:** styl je soubor od uživatele a jeho hodnoty jdou do AutoLISPu. `kancelar.nacti()` pustí jen jména
  bez zakázaných znaků (`<>/\":;?*|=` a řídicí znaky), barvy 1–255, standardní tloušťky, typy čar ze seznamu,
  kótovací proměnné v rozsahu a písmo jako holé jméno `.ttf/.shx`; řetězce escapuje `lstr()`. Test s hladinou
  `zlá"hladina` ve fixture.
- **Model nese styl:** `kompaktni()` (jen používané hladiny, kóty, písmo; ~1,8 kB) se ukládá do modelu (`styl_kancelare`)
  – do `x.vk.json` MCP serveru (další kroky ho drží) a do `*_model.json` z appky (AutoCAD ho pak použije sám).

## Řešení (soubory)
- `py/vykresy/kancelar.py` (nový, i do `PY_FILES` ve `js/worker.js` a `APP_FILES` v `sw.js`): `nacti`, `nacti_soubor`,
  třída `Styl` (`hladina`, `mapa`, `koty(S)`, `pismo`, `souhrn`, `kompaktni`), `dxf_priprav`, `dxf_dokonci`.
- `py/vykresy/dxfout.py`: `export(..., styl=None)` – 2 volání + zpráva `report["styl_kancelare"]`.
- `py/vykresy/api.py`: `styl` u `c_export`, `c_export_package`, `c_model_json`; nový `c_styl_info` (kontrola pro Nastavení).
- `autocad/vykresy_acad/kancelar_acad.py` (nový): AutoLISP `vk:kancelar`, `program`, `radky(model)`, `vloz` (před `vk:dokonci`),
  `vychozi_cesta()` (projekty-uceni/_knihovna), `z_argumentu()` pro MCP.
- `autocad/vykresy_acad/generator.py`: jen `program(model, out_dwg, styl=None)` (3 řádky).
- `autocad/nakresli.py`: `--styl CESTA` (`--styl ""` vypne styl, který nese model).
- `autocad/mcp_server.py`: parametr `styl` (true = styl z knihovny učení / cesta / objekt / false) u `novy_vykres` a `nakresli_dwg`;
  `_krok` připojí dovětek ke každému měnícímu kroku, když model styl nese.
- Webová appka: karta **Nastavení → Styl kanceláře** (`index.html`, `js/app.js`): nahrát JSON → jádro ho ověří (`styl_info`)
  → uloží se kompaktní styl do `localStorage` (`vykresy.styl`) → `export_package` ho dostane; podpis exportu (`optsSig`) zahrnuje styl.
- `tests/test_styl_kancelare.py` (nový) + `tests/styl_kancelare_test.json` (smyšlené názvy): načtení a kontrola,
  bez stylu beze změny, DXF se stylem (1:100 i 1:50), příkazy jádra, AutoLISP, drobnosti z učení; `--autocad` scénář
  MCP serveru, `--styl CESTA` skutečný styl (jen lokálně).

## Drobnosti ze zápisu 38
- `pravda.py`: `$INSUNITS` = palce/stopy a medián kót > 100 → jednotky se odhadnou z kót (mm/cm/m); info.json má přednost.
  Na skutečných projektech **9 z 10** výkresů s palci v hlavičce teď vyjde jako mm i bez info.json (05_uloha3 nemá kóty → zůstanou palce).
- `slovnik.py`: seznam běžných slov `STOP` + holá slova (4+ písmena, bez číslice a tečky) z vět delších než 6 slov se nepočítají.
  Kandidátů **90 → 50**, mimo slovník **65 → 31**; vypadly čára, pro, řezu, na, se, kóty…; zůstaly ČV, AKU, KZS, WC, DPS, EKO, KARI.
- `styl.py`: razítko i bez bloku s atributy – obdélník v hladině razítka s ≥ 3 texty (`typ: ramecek`), nebo tabulka z čar
  v papíru (souvislé vodorovné/svislé čáry, ≥ 3 texty, < 40 % listu; `typ: tabulka_z_car`). Ukládá rozměr, výšky a styly
  textů a polohu polí (text zkrácený na 24 znaků). `merge()` bere nejčastější razítko, ne první.
  Na skutečných projektech **0 → 11 z 11** (tabulka 154,4 × 60 mm, 16 textů, rozvržení „A3 PDF“; u 01 jiné jednotky papíru).
  Pozn.: RAMECEK v kanceláři je hladina výřezu (jen VIEWPORT), ne rámeček.

## Výsledky (2026-12-12)
| Ověření | Výsledek |
|---|---|
| DXF syntetika + testovací styl, 1:100 | 2943 entit, 20 kót ve stylu M100 (šikmé čárky, DIMSCALE 100), písmo ISOCPEUR, audit 0 chyb / 0 oprav, PNG `tests/out/styl_kancelare_test.png` |
| DXF syntetika + testovací styl, 1:50 | kóty K50 (styl kanceláře se stejným měřítkem), audit 0 |
| DXF syntetika + skutečný styl | 17 hladin appky → 6 hladin kanceláře, 203 entit přesunuto, M100, ISOCPEUR, audit 0 |
| DXF bez stylu | **bajtově shodné** s jádrem před změnou (commit 54886a5, `PYTHONHASHSEED=1`; liší se jen časová značka zápisu ezdxf) |
| DWG `nakresli.py --kontrola --styl` testovací, 1:100 | AUDIT „0 chyb, opraveno 0“, DIMSTYLE M100, TEXTSTYLE ISOCPEUR, 20/20 kót asociativních, **20/20 kót shodných s výkresem bez stylu** (body, změřená hodnota, text), 4,4 s |
| DWG skutečný styl, 1:50 (A2) | AUDIT 0, kóty **M50**, 20/20 asociativních a shodných, hladiny „01 velmi tlustá plná“, „00 kóty“, „00 šrafy“, „DVERE_OKNA“, „00 popis“, „00 osy“ |
| DWG → DXF → PNG | blok kóty má `_Oblique` a MTEXT ISOCPEUR (kóty přegenerované), barvy hladin kanceláře |
| MCP bez okna: novy_vykres se stylem → 4 zdi, okno, kóty, posun zdi | kóta 3525 → 4525 po STRETCH, 3/3 asociativní, plné jen hladiny kanceláře, AUDIT 0, DIMSTYLE M100 |
| MCP nakresli_dwg se stylem | 20 hladin, 101 entit převedeno, KOTY (20 20), AUDIT 0 |
| Appka (náhled na localhost) | nahrání testovacího stylu → souhrn v kartě, uložení 1 799 B, po načtení stránky zůstane, odebrání; chybný soubor → česká hláška |

Stávající testy: viz konec zápisu.

## Příprava pro další práci
- **Sloučení:** změny v `generator.py` (jen funkce `program`) a `mcp_server.py` (import, schéma `STYL`, `_styl`, `_krok`,
  dva řádky v `novy_vykres` a `nakresli_dwg`) jsou oddělené od práce na šrafách/rámu okna. `sw.js` VERSION jsem nezvedal –
  při sloučení zvednout (nový soubor `py/vykresy/kancelar.py` v `APP_FILES`).
- **Příčky:** kancelář nemá hladinu příček v mapování (`ZDIVO_PRICKY: null`) → příčky zůstanou v `ZDIVO_PRICKY`.
  Kandidát je „01 tlustá plná“ (0,25, barva 90); `uceni/styl.py` ji dnes určí jako roli `jine`. Vylepšit roli podle tloušťky.
- **PDF z appky** (`pdfout.py`) styl kanceláře nepoužívá (kreslí vlastní tloušťky podle hladin appky).
- **Razítko kanceláře** je teď popsané (rozměr, pole), ale generátor ho zatím nekreslí – další krok balíku M.
- Obnovit styl v knihovně: `python nastroje/uceni/uceni.py import` (přepočítá `_vystup/styl.json` s razítkem) a `uceni.py styl`.
- Pyodide: `kancelar.py` je čistý Python, v prohlížeči ověřen `styl_info`; export DXF se stylem v Pyodide (ezdxf 1.4.5 stejně jako lokálně)
  nebyl spuštěn, protože appka je za přihlášením.

## Stávající testy (2026-12-12, po změnách)
| Test | Výsledek |
|---|---|
| `tests/test_styl_kancelare.py` (+ `--autocad`) | 6/6 + scénář MCP v AutoCADu prošel |
| `tests/test_autocad_mcp.py --autocad` | vše prošlo (AUDIT 0, kóty po posunu sedí) |
| `nastroje/uceni/test_uceni.py` | 18/18 kontrol |
| `tests/test_export_velke.py` | 8/8 |
| `tests/test_pdf.py` | 6/6 |
| `tests/run_all.py` (po `make_scan_data.py`) | PASS 6/6 (zdi ≤ 18 mm, otvory ≤ 34 mm, plochy ≤ 0,36 %, audit 0, čistota 0/0) |

Test stylu je přidaný do CI (`.github/workflows/testy.yml`, bez AutoCADu).
