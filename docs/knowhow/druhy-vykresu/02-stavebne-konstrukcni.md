# 02 – Stavebně konstrukční řešení (D.1.2)

Výkresy nosných konstrukcí: tvar betonových konstrukcí, výztuž, sestava dílců, ocelové a dřevěné konstrukce, statická schémata. Konstrukční výkresy se kótují **vždy v mm**, i na starých projektech (výjimky: staré tesařské výkresy a průřezy v cm). Výškové kóty jsou v m.

---

## 1. Výkres tvaru (betonové konstrukce)

**Obsah**: tvar a rozměry betonových prvků (stropní desky, trámy, průvlaky, sloupy, stěny, věnce, schodiště, základy), otvory a prostupy, výškové kóty, označení prvků (`D1`, `T2`, `P3`, `S2`, `V1`, `ST1`, `Z1`…), osy, materiál (třída betonu, prostředí, krytí), řezy prvky.

**Měřítka**: 1:50, 1:100. Řezy 1:20, 1:25.

**Pohled**: výkres tvaru stropu je půdorys, ale musí být na listu jasné, zda jde o **pohled shora** (na desku, prvky pod deskou čárkovaně) nebo **pohled zdola / podhled** (prvky pod deskou plnou čarou). Na výkrese bývá poznámka. Bez ní soudit podle čárkovaných trámů.

**Čáry**:
- obrys betonu v řezu tlustě (řezem proťaté sloupy a stěny pod stropem se šrafou nebo vybarvením),
- hrany v pohledu tence, prvky pod deskou při pohledu shora tenkou čárkovanou,
- **úhlopříčka přes pole desky** = rozsah desky / dílce s jejím označením (`D1`, `tl. 200`). Nejde o otvor,
- **kříž úhlopříček v obdélníku** = otvor nebo prostup (v desce plnou čarou, ve stěně / pod deskou čárkovanou),
- osy tenkou čerchovanou s dlouhými čárkami.

**Šrafy**: ŽB v řezu (šrafa + tečky, šedá výplň nebo jen obrys podle legendy). Zdivo pod stropem cihelnou šrafou. Prostý beton tečkami a trojúhelníčky.

**Kótování**: řetězce na osy a líce, tloušťka desky v ploše (`tl. 180`), rozměry průřezů trámů `b/h` (`250/450`), výškové kóty horní a dolní hrany desky, spodní hrany trámů a průvlaků, prostupy kótované k nejbližší konstrukci, otvory s výškou parapetu/spodní hrany.

**Popisy**: tabulka materiálů (`beton C25/30 – XC1`, staré `B 250`, `B 20`), krytí výztuže, odkaz na výkres výztuže prvku.

**Pozor**:
- značka prvku na výkresu tvaru je klíč k výkresům výztuže. Přenášet doslova do `OZNACENI`,
- jedna úhlopříčka (rozsah desky) vs. kříž (otvor). Záměna je častá a zásadní,
- staré výkresy kreslí stropní desky v řezu podélně s „uložením“ na zdi. Uložení (délka opření) se kótuje zvlášť.

## 2. Výkres výztuže

**Obsah**: obrys betonového prvku tence, výztuž tlustě (jeden reprezentativní prut z každé skupiny a kóta rozsahu, na kterém jsou pruty rozloženy), řezy s pruty jako tečkami, rozkreslení tvarů prutů s kótami ohybů, výpis výztuže (pozice, ⌀, tvar, délka, počet, hmotnost), materiál (ocel B500B, staré `10 216 E`, `10 335 J`, `10 425 V`, `10 505 R`), krytí.

**Měřítka**: 1:20, 1:25, 1:50. Řezy 1:10, 1:20. Rozkreslené pruty bez měřítka (s kótami).

**Čáry**:
- obrys betonu tenkou plnou čarou,
- pruty tlustou (velmi tlustou) plnou čarou, v řezu jako vyplněné tečky (příčně proťaté pruty),
- rozsah rozložení prutů kótou s krajními značkami, pás řešené výztuže čárkovaně,
- dolní a horní výztuž desek na samostatných výkresech (nebo rozlišení plnou / čárkovanou čarou podle legendy),
- u prutů se kreslí kolečka udávající, zda druhosměrná výztuž leží nad nebo pod nimi.

**Značení prutů** (typické zápisy):
- `5× ⌀12 – 3` nebo `3 ⌀12 á 150` – počet, průměr, pozice, rozteč (`á` / `à` = osová vzdálenost),
- pozice v kroužku na odkazové čáře, stejné číslo ve výpisu,
- třmínky `tř. ⌀6 á 200`, `⌀8/150`,
- sítě `KARI 6/150 – 6/150`, `SZ`, staré „svařované sítě“,
- staré: `⌀ 10 R po 20 cm`, `⌀ 8 E á 25`, `V 14` (písmeno oceli za průměrem).

**Kótování**: polohy prutů od líce (krytí `c = 25`) nebo osově, délky prutů, kotevní délky, přesahy (stykování), ohyby (vnitřní průměr trnu).

**Pozor**:
- čísla u prutů nejsou kóty délek. Číslo v kroužku je pozice, `á 150` je rozteč, `⌀12` je průměr. Do kót je nedávat,
- výpis výztuže je tabulka. Přepsat celou (hmotnosti, součty) do `TABULKY`,
- staré značky ocelí: `E` 10 216 hladká, `J` 10 335, `V` 10 425 (Roxor), `R` 10 505 (podle dobových katalogů. Ověřit na výkrese, výrobci měli vlastní zkratky),
- pruty v DXF: hladina `VYZTUZ` (tlustá), obrys betonu `HRANY_POHLED` nebo `KRESBA_ZDI` tence. Tloušťka prutu na papíře není jeho průměr.

## 3. Výkres sestavy dílců (prefabrikáty)

**Obsah**: skladba prefabrikovaných prvků (stropní panely, překlady, schodišťová ramena, věncovky, panely stěn). Každý dílec je obdélník s **úhlopříčkou nebo označením typu**, počet a orientace, uložení a ztužující věnce, dobetonávky.

**Měřítka**: 1:50, 1:100.

**Značení**: typ dílce (`PZD 3600/1200`, `SPIROLL 265`, `I 18`, keramické překlady `KP`, ŽB překlady `L` / `RZP`…), často zkráceně písmenem a číslem s výpisem dílců na listu. Panelové domy: označení panelů podle typové soustavy (`T 06 B`, `VVÚ-ETA`, `P 1.11`, `G 57`… a čísla panelů).

**Pozor**: obdélník s jednou úhlopříčkou = dílec (ne otvor). Dílce stejného typu se kreslí opakovaně, převádět všechny, ne jen jeden. Typ dílce = `OZNACENI`, ne `TEXT`.

## 4. Ocelové konstrukce

**Obsah**: dispoziční (montážní) výkresy (půdorysy, pohledy, řezy s osami, polohou a značením prvků), dílenské výkresy jednotlivých dílců, kotvení, spoje, výpis materiálu (rozpiska).

**Měřítka**: dispozice 1:50, 1:100. Dílenské 1:10, 1:20. Detaily spojů 1:5, 1:10.

**Čáry**: tři tloušťky v poměru 1 : 2 : 4. V dispozici prvky často **jen osou** (tlustou čarou) s označením profilu. Ve výkresu dílce obrysy tlustě, skryté hrany čárkovaně, osy čerchovaně.

**Značení profilů**:
- dnešní: `IPE 200`, `HEA 160`, `HEB 200`, `UPE 160`, `L 70×7`, `TR ⌀108×4`, `TR 100×100×5` (uzavřený čtvercový), `FL 100×10` (pásovina), `P 10` (plech),
- staré: `I 16` / `I 160` (normální I profil, číslo = výška v cm / mm), `U 14`, `L 60/60/6`, `JÄKL 100/100/4` (uzavřený profil), `T 80`, `ø 108/4`, materiál `11 373`, `11 523`, `10 370`,
- šrouby `M16 – 8.8`, `4× M20`, svorníky, kotevní šrouby,
- svary podle ČSN EN ISO 2553: odkazová čára se šipkou, na ní značka svaru (koutový = trojúhelník), účinná výška `a5`, délka a rozteč přerušovaného svaru. Velikost koutových svarů se někdy uvádí jen souhrnně nad rozpiskou.

**Kótování**: osové rozměry konstrukce, výšky (`+4,200` horní hrana nosníku, `HHN`, `SHN`), rozteče děr, polohy spojů, převýšení.

**Pozor**: `I 16` není kóta 16 mm. V dispozici je čára prvku jeho **osa** (u nosníků horní hrana podle poznámky). Šrouby `M` vs. průměr díry. Starý `JÄKL` = uzavřený obdélníkový profil.

## 5. Dřevěné konstrukce (krov, stropy, tesařské výkresy)

**Obsah**: půdorysy trámových stropů a krovů, řezy vazbami, detaily spojů, výpis řeziva.

**Měřítka**: 1:50, 1:100. Detaily 1:10, 1:20.

**Čáry a šrafy**: dřevo v příčném řezu **kříž úhlopříček** v obdélníku průřezu nebo letokruhy, v podélném řezu vlnité podélné čáry (léta). Prvky v půdorysu tence nebo osou. Ocelové spojovací prostředky plně.

**Značení**: průřez `b/h` (`120/180` mm, staré `12/18` cm), pozice v kroužku, třída (`SM II`, `C24`), spoje (čep, plát, rybinové plátování, kolíky, svorníky `M12`, hřebíky `4,2×100`, spony), osová vzdálenost `á 900`.

**Trámový strop (staré domy)**: trámy `á 80–100 cm`, záklop, podbití, rákos a omítka. V půdorysu bývá trámový strop naznačen směrem trámů (šipka / několik čar) a textem, ne všemi trámy.

**Pozor**: zápisy `14/16` jsou průřezy, ne kóty. U krovu viz [01 bod 5](01-architektonicko-stavebni.md#5-krov-a-střecha).

## 6. Statika (statický výpočet a schémata)

**Obsah**: statické schéma (prut, podpory, zatížení), výsledky (momenty, posouvající síly), návrh průřezů. Výkresová část statiky = výkresy tvaru, výztuže, ocel a dřevo (body 1–5) a **schémata nosného systému** (půdorys nosných konstrukcí se směrem pnutí stropů a polohou průvlaků a věnců).

**Značky**: kloubová podpora (trojúhelník), posuvná (trojúhelník s čarou / kolečky), vetknutí (šrafovaná čára). Spojité zatížení šipkami / obdélníkem, osamělá síla šipkou. Šipka pnutí stropu přes pole s typem stropu (`Hurdis`, `PZD`, `MIAKO`, `ŽB deska tl. 150`).

**Jednotky**: dnes kN, kN/m, kN/m², MPa. Staré (do ~1980) `kp`, `Mp`, `t`, `kp/cm²`, `t/m²`, `kp/m²` (1 kp ≈ 9,81 N, 1 Mp ≈ 9,81 kN, 1 kp/cm² ≈ 0,098 MPa).

**Pozor**: statická schémata **nejsou v měřítku konstrukce**. Nevyrovnávat je podle kót půdorysu, převádět jako kresbu. Čísla sil a momentů nejsou délkové kóty.

---

## Zdroje
- [ČVUT FSv – Zásady kreslení pro výkres tvaru, sestavy dílců a výztuže](https://concrete.fsv.cvut.cz/projekty/pdf/Zasady_vykreslovani.pdf) (a [anglická verze](https://concrete.fsv.cvut.cz/projekty/pdf/Zasady_vykreslovani_en.pdf)).
- ČVUT FSv (NNKB): [návod výkres tvaru](https://people.fsv.cvut.cz/~tipkamar/vyuka_soubory/NNKB/pomucky_NNKB_soubory/09_navod_vykres_tvaru.pdf), [výztuž desky](https://people.fsv.cvut.cz/~tipkamar/vyuka_soubory/NNKB/pomucky_NNKB_soubory/06_navod-vykres_vyztuze_desky.pdf), [výztuž trámu](https://people.fsv.cvut.cz/~tipkamar/vyuka_soubory/NNKB/pomucky_NNKB_soubory/08_navod-vykres_vyztuze_tramu.pdf), [cvičení NNKB](https://people.fsv.cvut.cz/~holanjak/vyuka/NNKB/prezentace/cv06.pdf).
- [FAST VUT – konstrukční zásady (BZK)](https://www.fce.vutbr.cz/BZK/zvolanek.l/vyuka_bzk/KcniZasady.pdf), [BL001 cvičení](https://www.fce.vutbr.cz/bzk/zich.m/BL001_cviceni_09.pdf).
- [ČVUT FSv – kreslení ocelových konstrukcí (BOKO)](https://people.fsv.cvut.cz/~novakjo6/Data/133BOKO/8CV_BOKO.pdf): tloušťky čar 1:2:4, rozpiska, značení prvků, šroubů a svarů.
- [MU – svarové spoje (značení svarů)](https://is.muni.cz/el/ped/podzim2020/TI1001/um/11_svarove_spoje.pdf), [MU – konstrukční dokumentace (značení ocelí)](https://is.muni.cz/el/ped/podzim2018/TI1001/um/12_Konstrukcni_dokumentace.pdf), [STN EN ISO 2553 – náhled](https://normy.normoff.gov.sk/norma/134303/nahlad).
