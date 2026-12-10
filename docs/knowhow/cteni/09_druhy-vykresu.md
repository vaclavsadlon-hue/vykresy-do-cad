# 09 – Druhy výkresů: co na nich čekat

> **Sloučení se `docs/knowhow/druhy-vykresu/pro-cteni.md`** (session `knowhow-druhy`, v době psaní jen v její větvi, ještě nesloučeno do main). Podrobný popis druhů výkresů je tam; tento soubor je stručný přehled pro čtení a stav převzetí jejích návrhů.

## Stav převzetí návrhů z `pro-cteni.md`
| Bod | Návrh | Stav |
|---|---|---|
| B1 | jednotka podle druhu a doby, staré míry (sáhy, stopy) | **v promptu** (JEDNOTKY) |
| B2 | čísla, která nejsou délkové kóty (průřezy b/h, profily, výztuž, DN, otvory, schodiště, souřadnice) | **v promptu** (KÓTY) |
| D3 | šrafa jen pásem podél líce = celá zeď | **v promptu** (ZDI) |
| E1 | opravená kóta: platí nová hodnota | **v promptu** (KÓTY, note) – pole `corrected_from` zatím ne |
| C1 (část) | bourané konstrukce nepatří mezi zdi | **v promptu** (ZDI) – zatím jako `lines.outline` + warnings, ne nový `kind` |
| G (schodiště) | 2h + b, rozsahy h a b | **v kódu** (`vec_stair`); „počet × h = KV“ zatím ne |
| A1–A3 | nové `drawing.type`, `views[]` s vlastním měřítkem, `not_to_scale` | **nepřevzato** – mění schéma, slučování (`merge`) i rekonstrukci; samostatná práce |
| B4, C3, D1, D2, E4, E5 | nové `kind`/enum hodnoty, barvy šraf, údaje oken | **nepřevzato** – změna schématu `SCHEMA` v `js/ai.js` + `reconstruct.py` + `dxfout.py` |
| E2, E3, E6, F | razítko starých projektů, tabulky, víceznačné zkratky, pořadí čtení podle druhu | částečně pokryto stávajícím promptem a [02](02_slovnik-zkratek-a-znacek.md), [08](08_postup-cteni.md) |

## Přehled druhů (vlastní návrh)
| Druh (`drawing.type`) | Typický obsah | Měřítko | Na co dát pozor při čtení |
|---|---|---|---|
| `pudorys` | zdi v řezu ~1 m nad podlahou, otvory, schodiště, kóty vně i uvnitř, místnosti, osy | 1:50, 1:100 (staré i 1:200) | spodní údaj otvoru `výška(parapet)`; čísla místností podle podlaží; čárkovaně hrany nad řezem |
| `rez` | svislé konstrukce v řezu, stropy, podlahy, střecha, terén, výškové kóty | 1:50, 1:100 | výšky v m; svislé kóty v mm; skladby podlah a střech v praporcích; KV = rozdíl podlah |
| `pohled` | fasáda, okna, římsy, terén, výškové kóty | 1:100 | nešrafuje se; výšky parapetů, nadpraží, hřebene, atiky |
| `zaklady` | základové pasy a patky, prostupy, výšky základové spáry | 1:50, 1:100 | šířky pasů 400–1000; prostý beton (tečky); hydroizolace; čárkovaně obrys zdi nad základem |
| `vykres_tvaru` | stropní desky, průvlaky, věnce, otvory, výšky hran | 1:50, 1:100 | D1 = deska (ne dveře); úhlopříčka pole = rozsah desky; kříž = otvor; dvojí kóty `1500(870)` jsou skutečné kóty |
| `vyztuz` | pruty, třmínky, výpis výztuže | 1:20–1:50 | `Ø 12 á 200` není kóta; výpis přepsat celý jako tabulku |
| `krov` | krokve, vaznice, sloupky, pozednice | 1:50 | průřezy `140/180` nejsou kóty; dřevo v řezu (kříž / letokruhy) |
| `situace` | hranice pozemků, objekty, výšky terénu, sítě | 1:200–1:1000 | kóty v m; souřadnice S-JTSK; absolutní výšky |
| `detail` | výřez konstrukce, skladby, izolace | 1:5–1:20 | mnoho vrstev → hatch_regions + insulation; drobné kóty v mm |
| `tzb` | rozvody (ZTI, ÚT, elektro, VZT) nad podkladem stavby | 1:50, 1:100 | stavební podklad tence; čárkovaně potrubí v zemi (ne zdi); DN není kóta; schémata bez měřítka |
| stavební úpravy (`jiny`) | stávající / bourané / nové | 1:50, 1:100 | barvy ztracené na skenu → legenda; bourané ne do `walls` |
