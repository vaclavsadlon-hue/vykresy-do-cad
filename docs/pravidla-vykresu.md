# Pravidla čtení, kótování a tvorby výkresů

Závazné zadání pro celou appku: **čtení Claudem** (`js/ai.js`), **rekonstrukci a kontroly** (`py/vykresy/reconstruct.py`) a **export do AutoCADu** (`py/vykresy/dxfout.py`).
Cíl: výstup v AutoCADu odpovídá 1:1 papíru, obsahuje vše, co na papíře je, a je okótovaný přehledně a konzistentně podle českých zvyklostí.

Zdroje (souhrn a výklad, ne citace norem):
- ČSN 01 3420 (výkresy pozemních staveb), ČSN 01 3406 (označování hmot v řezech), ČSN EN ISO 129-1 (kótování), ČSN EN ISO 128-20/-23 (čáry), ČSN EN ISO 3098 (písmo), ČSN EN ISO 8560 (modulové osy).
- Výukové materiály: [FAST VUT – Výkresy, čáry, písmo, šrafy](https://www.fce.vutbr.cz/pst/hlavsa.p/AH01_vykresyCaryPismoSrafy.pdf), [SPŠ Příbram – Kótování a popis výkresů](https://www.spspb.cz/wp-content/uploads/2020/06/VY_32_INOVACE_JJ_POS_08.pdf), [ČVUT – Zásady kreslení výkresu tvaru, sestavy a výztuže](https://concrete.fsv.cvut.cz/projekty/pdf/Zasady_vykreslovani.pdf), [ČVUT – Návod výkres tvaru](https://people.fsv.cvut.cz/~tipkamar/vyuka_soubory/NNKB/pomucky_NNKB_soubory/09_navod_vykres_tvaru.pdf).

Normy ČSN nejsou obecně závazné. Starší výkresy se od nich mohou lišit. **Přednost má vždy to, co je na konkrétním papíře.** Pravidla slouží k výkladu nejasností, ke kontrole a k čistému výstupu, ne k přepisování výkresu.

---

## 1. Základní zásady (platí vždy)

1. **Rozhoduje číslo kóty, ne měřítko kresby.** Geometrie v DXF se vyrovnává tak, aby odpovídala napsaným kótám (viz [02](vyvoj/2026-12-07_02_mobilni-architektura-a-jadro.md)). Neokótované prvky se dopočítají poměrem mezi okótovanými body.
2. **Nic nevynechat.** Každá čára, šrafa, značka, text a kóta z papíru musí být v DXF. Buď jako „chytrý“ prvek (DIMENSION, HATCH, TEXT, blok), nebo aspoň jako vektorová kresba v hladině podle druhu. Co nejde přečíst, se nevymýšlí, ale označí se v hladině `KONTROLA`.
3. **Nic nepřidávat.** Do výkresu se nedokresluje nic, co na papíře není. Výjimkou jsou značky v hladině `KONTROLA` a legenda materiálů v hladině `LEGENDA`.
4. **Původní text doslova.** Texty, popisy a čísla se přepisují přesně jak jsou (diakritika, zkratky, závorky, horní indexy). Opravy se neprovádějí, rozpory se jen hlásí.

## 2. Jednotky a zápis hodnot

| Údaj | Jednotka na výkrese | Zápis | Poznámka pro čtení |
|---|---|---|---|
| Délkové kóty | **mm** (dnešní i většina konstrukčních výkresů) | bez jednotky: `9630`, `2140` | Staré stavební výkresy mohou mít **cm** s horním indexem pro mm (`31⁵` = 315 mm). **Jednotku urči z výkresu** (velikosti místností, tloušťky zdí 150/300/450, poznámka „kóty v mm“), nikdy ji nepředpokládej. |
| Výškové kóty | **m**, 3 desetinná místa | `+5,830`, `−0,150`, `±0,000` | Desetinná čárka. ±0,000 = obvykle čistá podlaha 1. NP. Absolutní výšky (m n. m., Bpv) mívají 2–3 desetinná místa. |
| Dvojí hodnota | — | `1500(870)`, `750(1620)` | Číslo v závorce je druhý údaj (např. jiná varianta/podlaží/výška parapetu). Čti **obě** hodnoty: `value_mm` = první, závorka do `note`/`value_text`. |
| Otvory | mm nebo cm | `900/1970`, `80/197` | šířka/výška zlomkem; parapet zvlášť (`p=900`, `P 0,850`). V půdorysu u otvoru: **nad** kótovací čarou šířka (kóta řetězce), **pod** ní výška otvoru a v závorce parapet (`1750(850)`) – to není délková kóta. Viz [knowhow/cteni/03](knowhow/cteni/03_koty-a-jednotky.md). |
| Úhly | ° | `3°15'` | jednotka se píše vždy |
| Sklony | % nebo 1:x | `2 %`, `1:12` | šipka po spádu, u schodů a ramp ve směru stoupání |

## 3. Osy (modulová / koordinační síť)

- **Osová čára**: tenká čerchovaná čára s dlouhými čárkami. Končí **kroužkem s označením os**: čísla zleva doprava (1, 2, 3…), písmena zdola nahoru (A, B, C…). V hustém výkresu mohou být osy naznačené jen u kroužků nebo v průsečících.
- **Poloha osy vůči zdi**:
  - Když kóty neříkají jinak, **leží osa nosné zdi / sloupu uprostřed jeho tloušťky** (osa zdi = osa souměrnosti průřezu).
  - Když je osa okótovaná k líci (např. `150 | 300` od osy k líci), řídí se kótami. Excentrickou polohu zachovej a ověř, že kóty os a kóty líců dávají stejné součty.
  - V DXF vznikne osa ve hladině `OSY` přesně v ose zdi (uprostřed mezi líci po vyrovnání podle kót) nebo v okótované poloze.
- **Kóty os** jsou samostatný řetězec a leží **dál od obrazu** než kóty konstrukcí. Řetězec os musí dát stejný celkový součet jako ostatní řetězce téže strany (po odečtení přesahů za krajní osy).
- Označení prvku podle os (např. „sloup B7“) je platná identifikace. Zachovej ho v textu.

## 4. Kótování

### 4.1 Prvky kóty
- **Kótovací čára**: tenká plná čára, rovnoběžná s kótovaným rozměrem. Nesmí splývat s obrysem, osou ani pomocnou čarou ani na ně navazovat.
- **Pomocná (vynášecí) čára**: tenká plná čára kolmo ke kótovanému rozměru. **Přesahuje kótovací čáru o 2–4 mm** (na papíře). Od obrysu je odsazená malou mezerou (hlavně u tenkých obrysů). Nekříží kótovací čáry, ke kterým nepatří.
- **Hraniční značka**:
  - Délkové kóty ve stavebních výkresech mají **šikmou čárku pod 45° skloněnou doprava**, tenkou plnou čarou. **Na celém výkrese jeden typ a velikost značek.**
  - Šipky jsou jen u úhlů, poloměrů a průměrů. Tečka se používá u odkazových čar v ploše.
- **Kótovací číslo**: nad kótovací čárou, 1–2 mm od ní, přibližně uprostřed úseku, rovnoběžně s čarou. Svislé kóty se čtou zprava, tedy text otočený o 90°. Číslo se nepíše přes jiné čáry. Výška písma je **min. 2,5 mm** na papíře.
- **Málo místa**: čísla se střídají nad a pod čarou, nebo se píší vedle na prodlouženou kótovací čáru či na odkazovou čáru. Při čtení přiřaď číslo k úseku podle polohy a hraničních značek, ne jen podle vzdálenosti.

### 4.2 Soustava kót (řetězce)
- Ve stavebních výkresech se kótuje **součtově (řetězcově)**: podrobné kóty (otvory, pilíře) → dílčí kóty (části obrysu) → kóty os → celková kóta.
- **Pořadí od obrazu směrem ven**: nejkratší (podrobné) kóty nejblíž konstrukci, celková kóta nejdál. Kóty os dál než základní kóty. Rozestupy řetězců jsou stejné (typicky 7–10 mm na papíře).
- **Řetězce na sebe musí pasovat**:
  - Součet kót na jedné kótovací čáře = součet kót na další kótovací čáře téže soustavy = celková kóta.
  - Hranice úseků v různých řetězcích, které leží na stejné pomocné čáře, mají stejnou souřadnici (sdílený bod).
- **Vně obrysu** (půdorys): obvodové konstrukce a otvory v nich, členění obrysu, osy, celkové rozměry. Kótuje se na všech stranách, kde je to na papíře.
- **Uvnitř obrysu**: tloušťky stěn, průřezy sloupů, světlé rozměry místností a mezi konstrukcemi, polohy a šířky otvorů ve vnitřních stěnách, prostupy (zaměřené k nejbližší nosné konstrukci).
- Každý rozměr se uvádí jen jednou. Kótuje se od hran, líců a os, které jdou na stavbě zaměřit.

### 4.3 Výškové kóty
- V řezu a pohledu se hodnota píše **nad kótovací značku (trojúhelník)** na vodorovné čáře.
- V půdorysu:
  - vodorovná plocha: číslo v obdélníčku nebo na odkazové čáře,
  - hrana mezi dvěma úrovněmi: odkazová čára se šipkou na hraně,
  - bod: odkazová čára z křížku „X“.
- Znaménko je povinné: `+` nad, `−` pod, `±0,000`. Na výkrese bývá uvedeno, čemu ±0,000 odpovídá (`±0,000 = 346,50 m n. m.`). Tento údaj je třeba přečíst a přenést.
- U výkresu tvaru jsou výškové kóty horní a dolní hrany desky, spodní hrany průvlaků a věnců, nadpraží a parapety.

### 4.4 Kontroly konzistence (appka je provádí a hlásí do `KONTROLA`)
1. Součet každého řetězce = celková kóta téže strany (tolerance ±2 mm). Jinak upozorni na nesoulad s rozdílem a označ podezřelou kótu (kóta s nejnižší jistotou čtení nebo ta, kterou vyřadí vyrovnání).
2. Řetězce na protilehlých stranách (např. horní a dolní celková kóta) dávají stejný rozměr, pokud je obrys obdélníkový.
3. Kóta proti geometrii skenu: odchylka > 3 % = podezřelé přečtení nebo nekreslený rozměr („neodpovídá měřítku“). Na starých výkresech je to časté. Hlásit, ale číslo má přednost.
4. Kóty os: rozestupy os ze všech řetězců souhlasí. Osa zdi leží uprostřed líců, pokud kóty neurčují jinak.
5. Tloušťky zdí z kót se shodují na celé délce zdi a odpovídají šrafě a legendě.
6. Výškové kóty mají správný formát (znaménko, 3 desetinná místa) a navazující úrovně dávají smysl (např. horní hrana desky = spodní hrana + tloušťka).
7. Plochy místností z geometrie proti napsaným plochám (±3 %).
8. Žádná kóta není v DXF dvakrát (duplicity z překryvu výřezů).

## 5. Čáry

| Druh | Použití | Tloušťka (skupina 0,35) |
|---|---|---|
| velmi tlustá plná | obrysy svislých nosných konstrukcí v řezu (zdi, sloupy) | 0,70 mm |
| tlustá plná | viditelné obrysy v řezu, obrys sklopeného řezu | 0,35 mm |
| tenká plná | hrany v pohledu, rozhraní materiálů, šrafy, kóty a pomocné čáry, odkazové čáry, úhlopříčky otvorů a prostupů, výstupní čáry schodů, okna, dveře, zařizovací předměty | 0,18 mm |
| tenká čárkovaná | hrany nad rovinou řezu, zakryté hrany, prostupy ve svislé konstrukci | 0,18 mm |
| tlustá čárkovaná | hrany svislé nosné konstrukce nad rovinou řezu (vyšší podlaží) | 0,35 mm |
| tenká čerchovaná (dlouhé čárky) | osy, řezové roviny, vztažné přímky | 0,18 mm |
| čára pro grafické značky | značky, kroužky os | 0,25 mm |

- Poměr tlouštěk je 4 : 2 : 1. Při čtení podle tloušťky čáry rozlišuj nosné konstrukce v řezu (silné) od kresby v pohledu (tenké).
- **Úhlopříčky / proškrtnutí**: obdélník přeškrtnutý křížem je **otvor nebo prostup** (v desce plnou čarou, ve svislé konstrukci čárkovanou). Jediná úhlopříčka přes pole desky vymezuje **rozsah desky / dílce** (často s označením D1, F1…). Takové čáry se převádějí jako kresba a zároveň se zapíší jako prvek s označením.
- Hydroizolace se kreslí jako kombinace dvou typů čar, ne jako jedna tlustá čárkovaná čára. Tepelná izolace má vlnovku nebo cik-cak (viz šrafy).

## 6. Šrafy a materiály (ČSN 01 3406 – typické vzory)

- Šrafuje se **jen v řezu**. Pohled se nešrafuje. Převládající materiál může zůstat bez šrafy. Výkres má mít **legendu hmot**. Když na papíře je, přečti ji a použij ji pro přiřazení vzorů (má přednost před tabulkou níže).

| Na papíře | Materiál | DXF HATCH (výchozí) |
|---|---|---|
| šikmé souběžné čáry 45° | cihelné zdivo | ANSI31 |
| šikmé čáry střídavě husté / dvojité | tvárnice, jiné zdivo | ANSI32 |
| křížové šikmé čáry | ŽB sloupy / kámen / jiné, podle legendy | ANSI37 / dle legendy |
| tečky a trojúhelníčky | prostý beton | AR-CONC |
| dvojitá plná + čerchovaná, šedá plná výplň, nebo šrafa + tečky | železobeton | ANSI31 + AR-CONC, nebo SOLID šedá |
| vlnovka / cik-cak mezi dvěma čarami | tepelná izolace | INSUL (nebo vlastní vlnovka) |
| silná + tenká čára, čárkování podél | hydroizolace | čáry ve hladině `IZOLACE_HYDRO` |
| nepravidelné tečky, kroužky | štěrk, písek | GRAVEL / AR-SAND |
| šikmé čáry s krátkými čárkami u povrchu | rostlý terén / zemina | EARTH |
| letokruhy / šikmé čáry s vlnkou | dřevo | vlastní / ANSI36 |
| plná černá | ocel / malé ŽB průřezy | SOLID |

- Úhel a rozteč šrafy změř ze skenu a použij je (1:1). Výchozí měřítko vzoru jen tam, kde šrafa není čitelná.
- Původní čáry šrafy zůstávají jako vektorová kresba ve hladině `SRAFA_KRESBA`. Chytrá šrafa (HATCH) je navíc ve hladině `SRAFA_*` podle materiálu.

## 7. Texty, označení a popisy

- Popisy jsou kolmým bezpatkovým písmem, velkými písmeny, rovnoběžně s dolním okrajem. Výška min. 2,5 mm. Názvy místností mají větší písmo a jsou podtržené.
- **Označení prvků** v kroužcích a rámečcích (F1, D1, ST1, S2, P3, T2, DOB…): písmeno udává druh prvku, číslo variantu. Přečti text i tvar rámečku (kroužek / obdélník / šestiúhelník), polohu a odkazovou čáru (k čemu ukazuje). V DXF vznikne blok s atributem, nebo kroužek či rámeček + text, ve hladině `OZNACENI`.
- **Odkazové čáry**: v ploše končí tečkou, na hraně šipkou, na kótě bez značky. U skladeb (podlahy, střechy) mají praporek se seznamem vrstev. Seznam vrstev přepiš celý a doslova.
- **Místnosti**: číslo (X01, X02… podle podlaží), název, plocha m², podlaha, světlá výška.
- **Podlaží**: 1S, 1NP, 2NP… (nebo přízemí, patro – nekombinovat).
- **Otvory**: označení (O1, D1, 900/1970), parapet, nadpraží, směr otevírání, kování a další údaje doslova.
- **Razítko** (popisové pole, vpravo dole):
  - stavba, objekt, název výkresu, číslo výkresu, měřítko, datum, formát, stupeň, část, projektant, kreslil, kontroloval, investor, změny,
  - specifikace betonu a zdiva nad razítkem.
  - Všechny údaje přenést.
- **Poznámky, legenda, tabulky** (výpisy prvků, oken, dveří): přepsat celé jako text nebo tabulku ve hladině `TEXT_POZNAMKY` / `TABULKY`.
- **Značky řezů** (šipky se značkou A–A), **severka**, **spádové šipky**, **výstupní čáry schodů** (kroužek na začátku, šipka na konci, počet stupňů a rozměr `14× 175/280`).

## 8. Zdi, otvory, konstrukce

- Zeď = dva líce a mezi nimi šrafa nebo výplň (případně plná černá). Tloušťku urči z kót. Když kóta chybí, použij změřenou tloušťku zaokrouhlenou na typickou hodnotu (65, 80, 100, 115, 125, 140, 150, 175, 200, 240, 250, 290, 300, 365, 375, 400, 440, 450, 500, 600 mm) a označ ji jako nekótovanou.
- **Osa zdi uprostřed** mezi líci (viz 3). Rohy a napojení zdí jsou čistě uzavřené bez přesahů a mezer. Zdi stejného materiálu se v rohu sloučí, různé materiály oddělí rozhraní.
- **Otvory ve zdi** přeruší obrys zdi. Okno = rám + sklo (2–3 čáry v otvoru) + označení. Dveře = křídlo + oblouk otevírání (směr podle papíru) + označení. Šířka a poloha otvoru z kót.
- **Sloupy, pilíře, komíny, šachty, prostupy** jsou samostatné prvky s obrysem, šrafou nebo úhlopříčkami a s označením.
- **Nosné / nenosné**: silnější obrys a šrafa znamenají nosnou konstrukci. Příčky jsou tenčí, často s jinou šrafou.

## 9. Výstup do AutoCADu (DXF)

- **Měřítko 1:1 v mm** (model). Text, kóty a typy čar jsou nastavené pro tisk v měřítku výkresu (DIMSCALE a LTSCALE = měřítko).
- **Kótovací styl `KOTY`**:
  - značky ARCHTICK (šikmá čárka 45°), velikost 1,5–2 mm,
  - text 2,5 mm nad čarou (DIMTAD=1, DIMGAP ≈ 1 mm), přesah pomocných čar DIMEXE ≈ 2,5 mm, odsazení DIMEXO ≈ 1,5 mm,
  - jednotky mm bez desetin (DIMDEC=0), písmo bezpatkové (Arial / ISOCP),
  - kóty jsou skutečné asociativní DIMENSION, uspořádané do řetězců se stejnými rozestupy jako na papíře.
- **Výškové kóty**: blok výškové značky (trojúhelník) s atributem hodnoty ve formátu `+0,000`, ve hladině `KOTY_VYSKOVE`.
- **Osy**: čára CENTER/DASHDOT ve hladině `OSY` + kroužek s textem ve hladině `OSY_ZNACKY`.
- **Šrafy**: HATCH podle tabulky v bodě 6, se změřeným úhlem a roztečí, + legenda materiálů ve hladině `LEGENDA`.
- **Hladiny podle druhu a tloušťky čar** (tloušťka a typ čáry jsou nastavené na hladině, entity mají ByLayer):

  | Hladina | Obsah |
  |---|---|
  | `ZDIVO_NOSNE` (0,70) | obrysy nosných zdí v řezu |
  | `ZDIVO_PRICKY` (0,35) | obrysy příček |
  | `SLOUPY` | obrysy sloupů |
  | `SRAFA_*` | chytré šrafy podle materiálu |
  | `SRAFA_KRESBA` | původní čáry šraf |
  | `IZOLACE_TEPELNA`, `IZOLACE_HYDRO` | izolace |
  | `OKNA`, `DVERE`, `OTVORY_PROSTUPY` | otvory |
  | `HRANY_POHLED` (0,18) | hrany v pohledu |
  | `HRANY_SKRYTE` (čárkovaná) | zakryté hrany |
  | `HRANY_NAD` (tlustá čárkovaná) | hrany nad rovinou řezu |
  | `OSY`, `OSY_ZNACKY` | osy |
  | `KOTY`, `KOTY_VYSKOVE`, `KOTY_KRESBA` | kóty (`KOTY_KRESBA` = kóty přenesené jen jako kresba) |
  | `TEXT`, `TEXT_POZNAMKY`, `OZNACENI`, `MISTNOSTI`, `TABULKY` | texty a označení |
  | `SCHODY`, `SYMBOLY`, `RAZITKO`, `LEGENDA` | ostatní obsah výkresu |
  | `KONTROLA` | co je potřeba zkontrolovat |
  | `KRESBA_NEZARAZENO` | vektorová kresba, kterou se nepodařilo zařadit |
  | `SKEN` | podklad |

- **1:1 se skenem**: všechny vektory (i nezařazené) procházejí stejným převodem px → mm jako zbytek výkresu. Sken jako podklad (IMAGE) v hladině `SKEN` sedí na kresbu.
- **Kontrola souboru**: `doc.audit()` 0 chyb. Vykreslení do PNG a srovnání se skenem vedle sebe je součástí testů.

## 10. Postup čtení výkresu (pro Clauda i pro kontrolu)

1. Typ výkresu: půdorys, řez, pohled, výkres tvaru, výztuže, základů, krovu, situace. Měřítko a jednotky kót.
2. Razítko, legenda, poznámky, specifikace materiálů.
3. Osy a jejich označení, kóty os.
4. Obrys a nosné konstrukce: zdi (líce, tloušťka, materiál podle šrafy a legendy), sloupy, průvlaky.
5. Otvory a prostupy, příčky, schodiště, šachty, komíny.
6. **Všechny řetězce kót** na všech stranách (vně i uvnitř) a ověření, že jejich součty sedí. Výškové kóty.
7. Šrafy a izolace (oblasti, vzor, úhel, rozteč).
8. Všechny texty, označení prvků, odkazy, místnosti, tabulky.
9. Kontrola úplnosti: projdi výkres po částech a porovnej s tím, co už je přečteno. Co chybí, doplň. Co je nečitelné, zapiš do `unreadable` s polohou.
