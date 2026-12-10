# 05 – Stavební úpravy, bourací práce, pasport

Výkresy změn staveb: stávající stav, bourací práce, nový stav (návrh), pasport (zjednodušená dokumentace skutečného provedení) a zaměření stávajícího stavu. Pro appku jsou zvlášť důležité, protože staré papírové projekty bývají právě podklady pro přestavby a uživatel je potřebuje rozlišit.

---

## 1. Stávající / bourané / nové: rozlišení na výkrese

Na jednom listu (nebo na řadě listů „stávající stav – bourání – nový stav“) se rozlišují tři stavy. **Neexistuje jedna závazná norma pro barvy.** Používá se tradiční zvyklost, kterou vždy potvrzuje legenda výkresu:

| Stav | Barevný výkres (tradice) | Černobílý výkres | Hladina DXF |
|---|---|---|---|
| stávající konstrukce (ponechané) | černě / šedě, bez šrafy nebo se šedou výplní | plná čára, šrafa stávajícího zdiva (často jen šedá / žádná) | běžné hladiny (`ZDIVO_*`, `KRESBA_ZDI`) |
| **bourané** konstrukce | **žlutě** (výplň nebo šrafa) | **čárkovaný obrys**, křížová šrafa, nebo šikmé čáry „X“ přes plochu, popis `BOURÁ SE` / `vybourat` | `STAV_BOURANE` |
| **nové** konstrukce | **červeně** (výplň nebo šrafa) | výrazná šrafa nového materiálu podle legendy, plný obrys | `STAV_NOVE` (+ šrafa podle materiálu) |

Další zvyklosti:
- nové otvory ve stávající zdi: výřez obrysu, nový překlad čárkovaně s odkazem, popis `nový otvor 900/1970`,
- zazdívka otvoru: nová šrafa (červeně) ve stávajícím otvoru,
- bourání podlah, omítek, obkladů jen textem nebo šrafováním plochy místnosti,
- legenda „stávající / bourané / nové“ je na výkrese téměř vždy. Při jejím chybění nehádat a dát výstrahu do `KONTROLA`.

**Pozor při čtení**:
- **na modrotisku, černobílé kopii a fotce barvy mizí**. Žlutá je na fotce téměř neviditelná. Bouranou konstrukci pak prozradí jen tenký obrys, popis a šrafa „X“. Proto u výkresu označeného „bourací práce“ / „stavební úpravy“ hledat i slabé obrysy,
- čárkovaný obrys může znamenat bourané i konstrukci nad rovinou řezu. Rozhoduje legenda a název výkresu,
- kótují se hlavně nové konstrukce a otvory. Bourané se kótují jen rozsahem,
- bourané konstrukce **nesmí zmizet**: patří do DXF ve své hladině, aby šly vypnout.

## 2. Výkres bouracích prací

**Obsah**: půdorysy (příp. řezy) stávajícího stavu s vyznačením bouraných konstrukcí, popis postupu a zajištění (podchycení, statické zajištění, provizorní podpěry), výpis bouraných prvků (okna, dveře, příčky, komíny), poznámky o nakládání s odpady.

**Měřítka**: stejná jako půdorysy (1:50, 1:100).

**Kótování**: rozsah bourání (délky, otvory), výšky nových otvorů a prostupů, odkazy na statické zajištění.

## 3. Nový stav (návrh stavebních úprav)

Výkres jako běžný půdorys / řez (viz [01](01-architektonicko-stavebni.md)), ale stávající konstrukce bez šrafy nebo šedě a nové barevně / výraznou šrafou. Někdy kombinovaný výkres „stávající + bourané + nové“ na jednom listu.

## 4. Pasport stavby a zaměření stávajícího stavu

**Pasport** = zjednodušená dokumentace skutečného provedení stavby (pořizuje se, když původní dokumentace chybí nebo neodpovídá skutečnosti). Obsah: průvodní zpráva, souhrnná technická zpráva, zjednodušený situační nákres, zjednodušená výkresová dokumentace (půdorysy, charakteristické řezy, pohledy, popis místností podle současného užívání).

**Zaměření stávajícího stavu** (pro projekt přestavby): skutečné rozměry včetně nepravoúhlostí, tlouštěk zdí a omítek, výšek, otvorů, komínů, trámů, poruch (trhliny).

**Měřítka**: 1:100, 1:50.

**Kresba**:
- zjednodušená, často bez šraf materiálu (zdivo jen vyplněné nebo ohraničené), s poznámkami o materiálech a stavu,
- staré domy: zdi nejsou rovné ani kolmé, tloušťky se mění (kámen, smíšené zdivo 450–900 mm), klenby (v půdorysu čárkovaně úhlopříčky nebo oblouky s popisem `valená klenba`, `křížová klenba`, `pruská placka`), trámové stropy, komínové průduchy, zazděné otvory,
- zaměření mívá **úhlopříčky místností** (kontrolní míry) a kóty k jednotlivým rohům. Tyto kóty určují nepravoúhlý tvar.

**Pozor**:
- **nepravoúhlé tvary** jsou skutečné. Rekonstrukce je nesmí „narovnat“ do pravých úhlů, když kóty (úhlopříčky, rozdílné protilehlé délky) říkají jinak. Rozdíl protilehlých stran místnosti v řádu cm je informace, ne chyba čtení,
- stavební úřad mohl pasport „ověřit“ razítkem. Razítko a ověřovací doložku přenést jako text,
- popis místností podle současného užívání se může lišit od původního projektu na jiném listu.

---

## Zdroje
- [Graphisoft – výplně otvorů podle stavu při rekonstrukci (příklad barev: žlutá bouraná, červená nová)](https://help.graphisoft.com/MEP/29/CZE/_MEP_Designer_Help/050_ViewsVB/050_ViewsVB-111.htm). Ukazuje běžnou praxi, není to norma.
- [Praha 5 – rozsah a obsah dokumentace bouracích prací](https://www.praha5.cz/app/uploads/2017/01/Rozsahaobsahdokumentacebouracichpraci.doc).
- [Portál veřejné správy – pasport stavby](https://portal.gov.cz/sluzby-vs/narizeni-porizeni-pasportu-stavby-S48388), [ověření pasportu](https://portal.gov.cz/sluzby-vs/overeni-pasportu-stavby-S47342), [stavební zákon 183/2006 Sb., § 125](https://www.pracepropravniky.cz/zakony/stavebni-zakon-uplne-zneni/paragraf-125/), [estav – pasport stavby](https://www.estav.cz/cz/6740.pasport-stavby-mate-povinnost-mit-dokumentaci-skutecneho-stavu-domu).
- [NPÚ – Měřická dokumentace historických staveb (Veselý)](https://hrad-bouzov.cz/publikace/mericka-dokumentace-historickych-staveb.pdf): zaměřování a kreslení starých staveb.
