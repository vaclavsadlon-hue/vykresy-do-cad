# 01 – Architektonicko-stavební řešení (D.1.1)

Výkresy stavební části pozemních staveb: půdorysy, základy, řezy, pohledy, krov a střecha, schodiště, detaily, výplně otvorů, tabulky místností. Situace je v [04](04-situace-katastr-site.md).

Společný základ pro všechny výkresy v tomto souboru:
- **Čáry** ve třech tloušťkách v poměru 4 : 2 : 1 (velmi tlustá : tlustá : tenká) a čára pro grafické značky mezi tenkou a tlustou. Skupina 0,35 = 0,7 / 0,35 / 0,18 (+ 0,25 pro značky), skupina 0,25 = 0,5 / 0,25 / 0,13 (+ 0,18). Pro 1:100 se často používá skupina 0,25, pro 1:50 skupina 0,35. Podrobně viz [pravidla bod 5](../../pravidla-vykresu.md#5-čáry).
- **Šrafuje se jen v řezu.** Převládající materiál může zůstat bez šrafy, výkres má mít legendu hmot (ČSN 01 3406).
- **Kóty** v mm (staré výkresy často v cm), výškové kóty v m na 3 (staré na 2) desetinná místa, součtové řetězce.
- **Popisy** kolmým bezpatkovým písmem velké abecedy, min. 2,5 mm. Na starých výkresech ruční technické písmo, často i malá písmena.

---

## 1. Půdorys podlaží

**Typický obsah**: vodorovný řez budovou ve výšce asi 1 m nad podlahou (nad parapety, pod nadpražími). Řezem proťaté svislé konstrukce (zdi, sloupy, komíny), otvory, příčky. Pod rovinou řezu v pohledu: podlahy, schody, zařizovací předměty, parapety. Nad rovinou řezu čárkovaně: průvlaky, otvory ve stropě, horní část schodiště, překlady. Dále kóty, osy, výškové kóty, označení místností, značky řezů, severka, legenda, razítko.

**Měřítka**: 1:100 (studie, stavební povolení, staré projekty), 1:50 (provádění), 1:200 velké objekty.

**Čáry**:
- velmi tlustá: obrysy nosných zdí a sloupů v řezu,
- tlustá: příčky v řezu, obrysy ostatních konstrukcí v řezu,
- tenká: hrany pod řezem (stupně, parapety, podlahové přechody), okna, dveře, zařizovací předměty, šrafy, kóty,
- tenká čárkovaná: konstrukce nad rovinou řezu (průvlak, překlad, otvor ve stropu), zakryté hrany. Na starších výkresech i čerchovaná se dvěma tečkami (viz legenda),
- tenká čerchovaná s dlouhými čárkami: osy,
- tlustá čerchovaná (jen krátké úseky na koncích a v lomech) + šipky + písmena: stopa roviny řezu.

**Šrafy**: zdi podle materiálu (cihly šikmé 45°, beton tečky a trojúhelníčky, ŽB kombinace nebo plná šedá, příčky jiná hustota). V 1:100 bývají tenké zdi a příčky jen vybarvené nebo prázdné. Na ručních výkresech je šrafa často jen naznačená u kraje zdi nebo zdi jsou kolorované (cihla červeně).

**Kótování**:
- vně obrysu 3–4 řetězce: otvory a pilíře → členění obrysu → osy → celkový rozměr,
- uvnitř tloušťky zdí, světlé rozměry místností, polohy otvorů ve vnitřních zdech,
- otvory v půdorysu: šířka nad kótou, pod ní výška nebo parapet. Zápis `900/1970` nebo `90/197` (cm). Výška parapetu `p = 850` / `PAR. 85`,
- výškové kóty podlah v obdélníčku nebo na odkazové čáře (`±0,000`, `−0,150`),
- sklon rampy šipkou ve směru stoupání s `%`.

**Popisy, legenda**: čísla místností (podle podlaží 101, 102… nebo 1.01), název, plocha m², podlaha. Označení oken a dveří v kroužku nebo šestiúhelníku s odkazem na výpis. Legenda materiálů zdiva. Poznámky („kóty v mm“, „±0,000 = 285,40 m n. m.“).

**Typické značky**:
- okno: dvě až tři rovnoběžné tenké čáry v otvoru (rám a sklo), čára parapetu pod rovinou řezu, šambrána / ostění,
- dveře: křídlo + oblouk otevírání čtvrtkruhem (staré výkresy i jen přímka křídla pod 30–45°). Dvoukřídlé dva oblouky, posuvné šipka, kyvadlové dva oblouky na obě strany,
- komín: průduchy (staré 15×15, 15×20, 20×20 cm) jako malé čtverce, kouřový průduch často vyplněný nebo s úhlopříčkou, větrací s označením. Komínová tělesa v půdorysu každého podlaží, vybírací a vymetací dvířka značkou,
- schodiště: viz bod 6,
- zařizovací předměty: vana, umyvadlo, WC, sprcha, dřez, sporák, kamna, kotel (tenkou čarou, zjednodušeně),
- prostup / otvor: obdélník s křížem úhlopříček (v desce plně, ve stěně čárkovaně),
- severka, značka řezu s písmeny a šipkami, odkaz na detail (kroužek s číslem detailu / číslem výkresu).

**Ruční starý vs. dnešní**:
- staré: kóty v cm s horním indexem (`31⁵` = 315 mm), tloušťky zdí `15`, `30`, `45`, `60`, `10` (příčka na ploch). Okna jako `120/150`, dveře `80/197`, místnosti s plochou na 2 desetinná místa, ručně psané názvy (`kuchyň`, `pokoj`, `koupelna`, `WC`, `předsíň`, `spíž`, `prádelna`, `kotelna`, `uhelna`), kolorování zdí,
- dnes: mm, CAD čáry, šrafy z knihoven, výplně otvorů jako bloky.

**Na co si dát pozor**:
- rovina řezu prochází okny. Čáry parapetu jsou pod řezem tence, překlad nad řezem čárkovaně. Nezaměnit překlad za zeď,
- čárkovaná čára v půdorysu může být konstrukce nad řezem, zakrytá hrana i hranice podlahy. Rozhoduje legenda a kontext,
- dvojí hodnoty `1500(870)`: obvykle šířka / výška parapetu, nebo hodnota jiného podlaží,
- u zdí s omítkou vs. bez: staré kóty jsou často „hrubé“ (bez omítky) a jindy „čisté“. Ověř podle součtů řetězců,
- úhlopříčka přes celou místnost bývá otvor ve stropě (schodiště, šachta). Úhlopříčka přes pole stropu na výkresu tvaru = rozsah desky.

## 2. Půdorys základů

**Obsah**: půdorys základových pasů a patek (pohled shora po odkrytí, nebo vodorovný řez nad základy), obrysy zdí 1. PP / 1. NP nad základem čárkovaně nebo tence, prostupy pro přípojky (`prostup ⌀150, −0,800`), výtahové jámy, šachty, odskoky základové spáry, výkopy. Doplněk: řezy základy a výpis betonu.

**Měřítka**: 1:50, 1:100, detail odskoků 1:20.

**Čáry**: obrys základů tlustě, šrafa nebo tečky betonu. Zdi nad základem tenkou čárkovanou nebo čerchovanou čarou (podle legendy). Hrany výkopu (horní hrana svahu tenká plná, svahování šrafou krátkých čárek).

**Kótování**:
- šířky pasů a patek a jejich polohy vůči osám nebo lícům zdí (excentricita),
- výšky základové spáry a horní hrany základu (`−1,200`, `−0,350`), hloubky odskoků,
- prostupy výškou osy nebo spodní hrany.

**Šrafy**: prostý beton (tečky + trojúhelníčky), ŽB, kamenné základy (staré domy: lomový kámen nepravidelnými mnohoúhelníky), podkladní beton, štěrkový polštář (kroužky), rostlá zemina a násyp.

**Staré vs. dnešní**: staré základy z lomového kamene nebo prostého betonu (`B 135`, `B 170`, `beton 140`), hloubka „do nezámrzné hloubky“ ~ 80–120 cm, kóty výšek relativně k ±0,00. Výkopy často jen poznámkou.

**Pozor**: výšky ve výkresu základů jsou často záporné a vztažené k ±0,000 přízemí, ne k terénu. Původní a upravený terén (PT / UT) se liší. Pas pod zdí není vždy osově (excentrický pas u hranice pozemku).

## 3. Řez

**Obsah**: svislý řez budovou vedený tak, aby zachytil schodiště, rozdílné výšky a skladby. Proťaté konstrukce (zdi, stropy, základy, střecha), pohled za rovinu řezu, terén, výškové kóty, skladby podlah, stropů a střech na odkazových čarách (praporcích), odkazy na detaily.

**Měřítka**: 1:50, 1:100. Detail řezu 1:20.

**Čáry**: proťaté nosné konstrukce velmi tlustě, ostatní proťaté tlustě, pohledové hrany tence. Terén tlustou čarou (rostlý terén se značkou zeminy krátkými šikmými čárkami pod čarou). Hydroizolace jako kombinace dvou typů čar (silná + čárkovaná/tečky), ne jedna tlustá čárkovaná. Tepelná izolace vlnovkou nebo cik-cakem.

**Šrafy**: všechny proťaté vrstvy podle ČSN 01 3406. V 1:100 se tenké vrstvy (omítky, izolace) nešrafují, jen se popíšou.

**Kótování**:
- **výškové kóty** jsou hlavní: trojúhelníková značka na vodorovné čáře, číslo nad ní, znaménko povinné. Úrovně: čistá podlaha (±0,000), hrubá podlaha, spodní hrana stropu, nadpraží, parapet, římsa, atika, hřeben, terén, základová spára,
- svislé řetězce na okraji: konstrukční výšky podlaží, světlé výšky, parapety a otvory,
- vodorovné kóty jen základní (osy, celkové),
- sklon střechy ve stupních u roviny střechy (`35°`) nebo v %,
- světlá výška místnosti `SV = 2600`, `sv. v. 260`.

**Popisy**: skladby: odkaz s praporkem, vrstvy od horní k dolní, tloušťky v mm (staré v cm). Přepisovat celé a doslova, pořadí vrstev zachovat. Názvy místností v řezu nemusí být.

**Staré vs. dnešní**: staré řezy mají méně skladeb (často „podlaha dle výběru“), strop jako Hurdis/MIAKO/trámový, výškové kóty na 2 desetinná místa (`+2,80`). Někdy jen relativně k podlaze podlaží (`+0,00` každé podlaží zvlášť!).

**Pozor**:
- **lomený řez**: stopa řezu v půdorysu se láme (vyznačeno tlustými úseky v lomech). Řez pak není jedna rovina a vodorovné vzdálenosti se nesčítají přímočaře,
- značka výškové kóty na čáře terénu vs. podlahy. Výšky terénu bývají kladné/záporné vůči ±0,000, absolutní výšky v m n. m. mají jiný řád (`285,40`),
- skladby na praporcích jsou čteny shora dolů ve stejném pořadí jako vrstvy na výkrese.

## 4. Pohled

**Obsah**: vnější vzhled fasády (uliční, dvorní, boční). Okna a dveře s členěním a otevíráním, římsy, střecha, komíny nad střechou, terén, výškové kóty, popis materiálů fasády.

**Měřítka**: 1:100, 1:50.

**Čáry**: obrys budovy a terén tlustě, ostatní hrany tence, nic se nešrafuje „řezem“. Materiál povrchu může být naznačen (obklad spárořezem, omítka tečkami, krytina řadami). Skryté nebo vzdálené části čárkovaně.

**Kótování**: především výškové kóty (terén, parapety, nadpraží, římsa, okap, hřeben, komín). Vodorovné kóty výjimečně.

**Popisy**: materiály a barvy fasády textem nebo odkazem na legendu (`omítka vápenná štuková`, `obklad keramický`, `klempířské prvky Pz plech`).

**Staré vs. dnešní**: ruční pohledy často se stínováním (stíny pod římsou, v ostění) nebo kolorované. Stíny nejsou čáry konstrukcí a nemají se převádět jako hrany, ale do kresby (hladina `HRANY_POHLED` nebo `KRESBA_PLOCHY`).

**Pozor**: šrafování v pohledu neznamená materiál v řezu (stín, sklo, obklad). Pohled může být zrcadlový ke půdorysu (dvorní fasáda). Strany určuj podle názvu pohledu a světových stran.

## 5. Krov a střecha

**Obsah**:
- **výkres krovu**: půdorys krovu (krokve, vaznice, pozednice, vazné trámy, plné a prázdné vazby, výměny kolem komínů a oken) a příčné / podélné řezy vazbami,
- **výkres střechy**: půdorys střešní roviny (sklony, úžlabí, nároží, hřebeny, okapy, svody, komíny, vikýře, střešní okna, prostupy),
- výpis řeziva (pozice, průřez, délka, počet, objem m³) a výpis klempířských prvků.

**Měřítka**: 1:50, 1:100. Detaily uložení 1:10, 1:20.

**Čáry**: prvky krovu v řezu velmi tlustě nebo s úhlopříčkami (dřevo v příčném řezu), v pohledu tence. Krokve v půdorysu tenkou čarou nebo zjednodušeně osou. Vaznice a pozednice tlustě. Obrys střechy tlustě, hrany sklonů tence.

**Šrafy**: dřevo v příčném řezu křížem úhlopříček nebo letokruhy. Ve starších výkresech i jen plné začernění malých průřezů. Zdivo pod pozednicí cihelnou šrafou.

**Kótování**: osové vzdálenosti krokví (`á 900`, `á 90`), rozpětí, výšky (pozednice, vaznice, hřeben, `+6,350`), sklon `45°` nebo `1:1`, průřezy prvků `b/h` (`140/160` mm nebo `14/16` cm).

**Popisy a značky**: pozice prvků čísly v kroužku (1 – pozednice, 2 – krokev, 3 – vaznice, 4 – sloupek, 5 – vzpěra/pásek, 6 – kleština… číslování je projektové, vždy podle výpisu). Plná vazba bývá označena (PV, A, B), prázdná vazba (PrV). Spoje tesařské (čep, plátování, osedlání), ocelové spojky.

**Staré vs. dnešní**: staré krovy vaznicové s plnými vazbami ~ á 3–4,5 m, krokve á 0,8–1,0 m, průřezy v cm. Typové domy 1960–1980: sedlové / valbové krovy nebo ploché střechy (dvouplášťové). Výpis řeziva v m³ s třídou `SM II. tř.`.

**Pozor**: průřez `14/16` je šířka/výška v cm, ne kóta. Sklon ve stupních vs. % (`35°` vs `35 %` ≈ 19,3°). Půdorys krovu kreslí krokve často jen část a zbytek naznačí („krokve á 900“). V DXF nevymýšlet nekreslené krokve, jen poznámku.

## 6. Schodiště

**Obsah**: půdorys schodiště v každém podlaží (spodní a horní rameno, podesta), řez ramenem, výpočet schodiště (počet stupňů × výška / šířka), zábradlí, výkres výztuže schodnic (část D.1.2).

**Měřítka**: v půdorysu podlaží 1:50 / 1:100. Samostatný výkres schodiště 1:20, 1:25.

**Čáry a značky**:
- hrany stupňů (výstupní hrany) tence,
- **výstupní čára**: tenká čára vedená ve středu ramene (u točitých / zakřivených ve výstupní čáře podle šířky ramene). **Začíná kroužkem na prvním stupni a končí šipkou** na výstupu,
- rovina řezu v půdorysu přetíná rameno **šikmou dvojitou (zlomovou) čarou**. Část nad rovinou řezu se kreslí čárkovaně nebo se vynechá,
- zábradlí tenkou čarou nebo dvojicí čar,
- číslování stupňů: od nástupu u horního i dolního konce.

**Kótování**: `14 × 175/280` (počet stupňů × výška/šířka), šířka ramene, délka ramene v půdorysu (= (n−1) × šířka stupně), podesta, výškové kóty nástupu, podesty a výstupu, průchodná a podchodná výška v řezu. Staré `17 × 17/29` (cm).

**Pozor**: počet stupňů v zápisu a počet nakreslených čar se mohou lišit o 1 (výstup na podestu = poslední stupeň je podlaha). Ověř: výška stupně × počet = konstrukční výška podlaží. Směr šipky = stoupání (vždy nahoru, ne „směr chůze“ dolů).

## 7. Detaily

**Obsah**: zvětšené části konstrukcí (napojení střechy, soklu, okenního ostění, atiky, schodiště, základu, balkonu). Všechny vrstvy s materiály a tloušťkami, kotvení, klempířské prvky.

**Měřítka**: 1:1, 1:2, 1:5, 1:10, 1:20.

**Čáry a šrafy**: jemnější rozlišení. Tepelná izolace vlnovkou, hydroizolace a parozábrana samostatnými čarami s popisem, dřevo letokruhy, kovy plně nebo hustou šrafou, omítka tečkami, malta.

**Kótování**: tloušťky vrstev v mm, přesahy, spády `2 %`, výškové kóty navazující na hlavní výkresy.

**Popisy**: skladby vrstev výpisem s čísly, odkazy na výrobky.

**Pozor**: **měřítko detailu se liší od výkresu**, na jednom listu bývá víc detailů s různým měřítkem (každý s vlastním `M 1:10`). Při převodu každý detail zvlášť podle jeho měřítka a kót. Odkaz na detail (kroužek s číslem / číslem výkresu) se přenáší jako text.

## 8. Výplně otvorů (okna, dveře, vrata) – výpis

**Obsah**: tabulka nebo list s pohledy na každý typ výplně: označení (`O1`, `D3`, `1/O`, `5/D`), schematický pohled s členěním a otevíráním, rozměry, počet kusů, materiál, zasklení, kování, parapety, poznámky (L/P, protipožární odolnost).

**Měřítka**: pohledy 1:50, 1:100, schéma bez měřítka.

**Značky otevírání v pohledu**:
- otevíravé křídlo: dvě čáry od rohů protilehlé strany do středu strany se závěsy (**trojúhelník vrcholem ke straně závěsů**),
- sklopné: vrchol trojúhelníku dole, výklopné: nahoře,
- otevíravě-sklopné: oba trojúhelníky,
- posuvné: vodorovná šipka, kyvné / otočné: osou otáčení,
- plná nebo čárkovaná čára trojúhelníku rozlišuje otevírání k pozorovateli / od pozorovatele. **Vždy podle legendy výpisu**, protože výpisy kreslí pohled zvenku i zevnitř.

**Levé / pravé dveře**: podle české praxe a ČSN EN 12519 jsou levé ty, které mají závěsy vlevo při pohledu ze strany, na kterou se otevírají. Ve výpisu `L` / `P`.

**Kótování**: šířka × výška (`900/1970`, `1200×1500`), u oken stavební otvor vs. rozměr rámu (poznámka!), parapet, nadpraží.

**Staré vs. dnešní**: staré okna dřevěná zdvojená nebo špaletová (dvě křídla za sebou, v půdorysu 4 čáry), dveře hladké / prosklené, zárubně ocelové / dřevěné obložkové. Rozměry v cm (`80/197`, `60/197`, `120/150`). Typové výpisy odkazují na katalogy (ČSN 74 6101 pro dveře, typové řady oken).

**Pozor**: kóta otvoru vs. kóta výplně vs. kóta zárubně (dveře `80/197` = šířka křídla, otvor je větší). Číslo v kroužku ve výpisu = typ, ne kus. Počty L/P se sčítají.

## 9. Tabulky místností a další tabulky

**Obsah**: číslo místnosti, název, plocha m² (2 desetinná místa), podlaha (materiál / skladba), povrch stěn, povrch stropu, světlá výška, poznámka. Součty ploch podle podlaží a bytů. Dále výpisy (klempířské, zámečnické, truhlářské prvky, překlady).

**Čtení**: přepiš tabulku úplně a doslova (sloupce, řádky, součty) do hladiny `TABULKY`. Plochy porovnej s plochami z geometrie (±3 %, pravidla 4.4 bod 7). Desetinná čárka. Staré tabulky mají často sloupce `č. m.`, `účel`, `plocha m²`, `podlaha`, `omítka`, `malba` (`malba vápenná`, `olejový sokl 150`).

---

## Zdroje
- [FAST VUT – Výkresy, čáry, písmo, šrafy (Hlavsa)](https://www.fce.vutbr.cz/pst/hlavsa.p/AH01_vykresyCaryPismoSrafy.pdf): tloušťky a skupiny čar, písmo, šrafy jen v řezu, legenda hmot, hydroizolace dvěma typy čar.
- [ČSN 01 3420:2004 – anotace (tzb-info)](https://www.tzb-info.cz/normy/csn-01-3420-2004-07): rozsah normy (výkopy, základy, svislé konstrukce, schodiště, stropy, podlahy, střechy).
- [ČSN EN ISO 7519:2024 – anotace](https://www.tzb-info.cz/normy/csn-en-iso-7519-2024-09): nová mezinárodní norma pro výkresy stavební části a sestavy dílců.
- [FAST VUT BH02 – návrh schodiště](https://www.fce.vutbr.cz/PST/bstud/BH02_2015/S10_navrh_schodiste.pdf), [návod na vypracování](https://www.fce.vutbr.cz/PST/bstud/BH02_2015/V1_navod_na_vypracovani.pdf), [zpracování tabulek a výkresů](https://www.fce.vutbr.cz/PST/komstud/BH02vykresy.doc).
- [ČVUT FSv – kreslení plošných základů](https://people.fsv.cvut.cz/~bilypet1/vyuka/ATV4/Zakladani/kresleni_plosnych_zakladu.doc), [ČVUT – plošné zakládání](https://geotechnika.fsv.cvut.cz/wp-content/uploads/2024/09/01_pz_plosne_zalozeni.pdf).
- [FA ČVUT – šikmé střechy, konstrukční řešení (pojmenování prvků krovu)](https://www.fa.cvut.cz/studium/predmety/pozemni-stavitelstvi-iv/prednasky/psiv_2021_05-sikme-strechy-konstruknci-reseni.pdf).
- [MU – stavební výkresy a schémata](https://is.muni.cz/el/ped/podzim2018/TI1001/um/13_Stavebni_vykresy_schemata.pdf), [SPŠ Příbram – kótování a popis výkresů](https://www.spspb.cz/wp-content/uploads/2020/06/VY_32_INOVACE_JJ_POS_08.pdf).
