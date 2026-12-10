# Druhy stavebních výkresů – know-how pro čtení a převod do AutoCADu

Přehled běžných druhů stavebních projektů a výkresů. U každého druhu popisuje, jak se kreslí a na co si dát pozor při čtení ručně kreslených starých výkresů. Slouží:
- ke čtení výkresu Claudem (souhrn pro prompt je v [pro-cteni.md](pro-cteni.md)),
- k výstupu DXF (hladiny, typy čar, šrafy, kóty: [pro-dxf.md](pro-dxf.md)),
- jako výklad k závazným pravidlům v [../../pravidla-vykresu.md](../../pravidla-vykresu.md).

Texty jsou psané vlastními slovy podle veřejných výukových materiálů a přehledů norem (odkazy níže a v jednotlivých souborech). Nejsou citací norem. Normy ČSN nejsou obecně závazné a staré výkresy se od nich často liší. **Rozhoduje to, co je na konkrétním papíře** (jeho legenda, poznámky, kóty).

## Soubory

| Soubor | Skupina | Druhy výkresů |
|---|---|---|
| [01-architektonicko-stavebni.md](01-architektonicko-stavebni.md) | Architektonicko-stavební řešení (D.1.1) | půdorysy podlaží, základy, řezy, pohledy, krov a střecha, schodiště, detaily, výplně otvorů (okna, dveře), tabulky místností |
| [02-stavebne-konstrukcni.md](02-stavebne-konstrukcni.md) | Stavebně konstrukční řešení (D.1.2) | výkres tvaru, výkres výztuže, sestava dílců, ocelové konstrukce, dřevěné konstrukce (krov jako tesařský výkres), statický výpočet a schémata |
| [03-tzb.md](03-tzb.md) | Technika prostředí staveb (D.1.4) | ZTI (kanalizace, vodovod), ÚT, VZT, elektro (silnoproud, slaboproud, hromosvod), plyn |
| [04-situace-katastr-site.md](04-situace-katastr-site.md) | Situační výkresy (C) a podklady | situace širších vztahů, celková a koordinační situace, katastrální mapa, polohopis a výškopis, inženýrské sítě (situace, podélný profil) |
| [05-stavebni-upravy-demolice-pasport.md](05-stavebni-upravy-demolice-pasport.md) | Změny staveb | stávající stav, bourací práce, nový stav, pasport (zjednodušená dokumentace skutečného provedení), zaměření |
| [06-stare-projekty-1950-1990.md](06-stare-projekty-1950-1990.md) | Staré a typové projekty | typové projekty 1950–1990, ruční kresba, staré jednotky, materiály, zkratky a normy, ještě starší plány (před r. 1950) |
| [pro-cteni.md](pro-cteni.md) | předání session `knowhow-cteni` | strukturovaný souhrn pro prompt v `js/ai.js` |
| [pro-dxf.md](pro-dxf.md) | výstup DXF | hladiny, typy čar, šrafy, kótovací styl; co je hotové a co je návrh |

## Rychlá tabulka druhů

| Druh výkresu | Typické měřítko | Nosná informace | Hlavní pasti při čtení |
|---|---|---|---|
| Situace širších vztahů | 1:1000–1:10 000 | poloha v obci | není v měřítku stavby, rozměry se nevyrovnávají |
| Celková / koordinační situace | 1:200–1:500 (staré i 1:250, 1:720 nebo 1:2880 jako podklad) | stavba, hranice, odstupy, sítě, výšky | souřadnice a výšky (S-JTSK, Bpv), parcelní čísla, staré sáhové podklady |
| Půdorys podlaží | 1:50, 1:100 (staré často 1:100, prováděcí 1:50) | zdi, otvory, kóty, místnosti | kóty v cm s horním indexem, rovina řezu nad parapetem, čárkované konstrukce nad řezem |
| Půdorys základů | 1:50, 1:100 | pasy, patky, prostupy, hloubky | výšky základové spáry, čárkované obrysy zdí nad základy |
| Řez | 1:50, 1:100 | výšky, skladby, konstrukce | výškové kóty v m, skladby v praporcích, lomený řez |
| Pohled | 1:100, 1:50 | fasáda, výšky, materiály | nic se nešrafuje řezem, terén tlustou čarou, kolorování |
| Krov / střecha | 1:50, 1:100 | prvky krovu, sklony | průřezy b/h v cm, značení pozic v kroužku, sklon ve stupních |
| Schodiště | 1:20–1:50 | stupně, výstupní čára | počet × výška/šířka stupně, řezová rovina přes rameno |
| Detail | 1:1–1:20 | vrstvy, spoje | jemné šrafy, mnoho popisů, jiné měřítko než výkres |
| Výpis výplní otvorů | 1:50, 1:100 (pohledy) | tvar, otevírání, rozměry | pohled zvenku/zevnitř, trojúhelník otevírání, L/P |
| Tabulka místností | — | čísla, plochy, povrchy | přepis tabulky doslova, plochy na 2 desetinná místa |
| Výkres tvaru | 1:50, 1:100 | tvar betonu, otvory, výšky | pohled shora / podhled, čárkované trámy pod deskou, úhlopříčky desek a prostupů |
| Výkres výztuže | 1:20–1:50, řezy 1:10–1:25 | pruty, pozice, výpis | `n× ⌀d á s`, pozice v kroužku, staré značky ocelí (10 216, 10 425…) |
| Ocelová konstrukce | 1:10–1:50 | profily, spoje | `I 16` = výška v cm, svary, šrouby |
| Dřevěná konstrukce | 1:10–1:50 | průřezy, spoje | `14/16` v cm, výpis řeziva |
| ZTI | 1:50, 1:100; schéma bez měřítka | potrubí, předměty, spády | rozvinuté řezy a axonometrie nejsou v měřítku |
| ÚT | 1:50, 1:100; schéma | tělesa, potrubí, armatury | písmenné zkratky armatur, přívod/zpátečka |
| VZT | 1:50, 1:100 | potrubí dvěma čarami, rozměry | rozměr potrubí `š×v`, směr proudění |
| Elektro | 1:50, 1:100 | značky, okruhy | značky podle legendy, počet vodičů čárkami |
| Plyn | 1:50, 1:100; schéma | potrubí, spotřebiče, HUP | DN/Js, materiál, tlak |
| Podélný profil sítě | délky 1:500–1:1000, výšky 1:50–1:100 | spády, hloubky | **různé měřítko vodorovně a svisle**, staničení |
| Katastrální mapa | 1:1000, 1:2000, 1:2880 | parcely, hranice | stavební parcely s tečkou, sáhové měřítko |
| Bourací práce | jako půdorys | co se bourá | žlutě / čárkovaně / křížkováno, na modrotisku barva zmizí |
| Pasport | 1:100, 1:50 | skutečný stav | zjednodušená kresba, zaměření, někdy bez šraf |
| Typový projekt 1950–1990 | 1:100, 1:50 | celý dům | razítko typového podniku, cm, staré materiály a třídy |

## Hlavní zdroje (společné)

- Přehled norem třídy 01 34 a anotace: [tzb-info – třída 01 34](https://www.tzb-info.cz/normy/trida-01-34), [ČSN 01 3420:2004](https://www.tzb-info.cz/normy/csn-01-3420-2004-07), [ČSN EN ISO 7519:2024](https://www.tzb-info.cz/normy/csn-en-iso-7519-2024-09), [ČSN 01 3406:2015](https://www.tzb-info.cz/normy/csn-01-3406-2015-10).
- FAST VUT, Ing. P. Hlavsa: [Výkresy, čáry, písmo, šrafy](https://www.fce.vutbr.cz/pst/hlavsa.p/AH01_vykresyCaryPismoSrafy.pdf) (skupiny čar 0,25 a 0,35, poměr 4:2:1, písmo, šrafy jen v řezu, legenda hmot).
- ČVUT FSv, katedra betonových a zděných konstrukcí: [Zásady kreslení výkresu tvaru, sestavy a výztuže](https://concrete.fsv.cvut.cz/projekty/pdf/Zasady_vykreslovani.pdf).
- Vyhláška 499/2006 Sb. o dokumentaci staveb: [text na tzb-info](https://www.tzb-info.cz/pravni-predpisy/vyhlaska-c-499-2006-sb-o-dokumentaci-staveb), [PDF (VUT)](https://www.fce.vutbr.cz/TST/venkrbec.v/BWA004/podklady/vyhlaska-dokumentace-staveb.pdf). Od 1. 7. 2024 platí nový stavební zákon 283/2021 Sb. a vyhláška 131/2024 Sb. Struktura částí A–E zůstává obdobná.

Zdroje k jednotlivým druhům jsou uvedené na konci každého souboru.

## Struktura projektové dokumentace (pro orientaci v číslování výkresů)

Podle vyhlášky 499/2006 Sb. (dokumentace pro stavební povolení / provádění) se dokumentace člení:

| Část | Obsah | Typické značení výkresů |
|---|---|---|
| A | Průvodní zpráva | — |
| B | Souhrnná technická zpráva | — |
| C | Situační výkresy: C.1 širší vztahy, C.2 celková situace, C.3 koordinační situace (+ katastrální situace) | C.1, C.2, C.3 |
| D | Dokumentace objektů: D.1.1 architektonicko-stavební řešení, D.1.2 stavebně konstrukční, D.1.3 požárně bezpečnostní, D.1.4 technika prostředí staveb (ZTI, ÚT, VZT, elektro, plyn…), D.2 technologie | D.1.1.01, D.1.1.02… |
| E | Dokladová část | — |

Staré projekty (1950–1990) mají jiné členění: úvodní projekt / prováděcí projekt, typový projekt s přílohami, části označené písmeny nebo čísly profesí (stavební část, statika, ZTI, ÚT, elektro). Číslo výkresu z razítka se přenáší **doslova**, ať je ve kterémkoli systému.
