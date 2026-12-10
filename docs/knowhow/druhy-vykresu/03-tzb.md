# 03 – Technika prostředí staveb / TZB (D.1.4)

ZTI (kanalizace, vodovod), ústřední vytápění, vzduchotechnika, elektroinstalace, plyn. Společné:
- **Podklad je stavební půdorys kreslený tence nebo šedě**. Instalace jsou nejvýraznější (tlustá čára nebo barva). Podklad stavební části se v DXF nemá vydávat za novou kresbu. Instalace do hladin `TZB_*`, podklad do běžných hladin.
- Kromě půdorysů jsou **schémata**: rozvinuté řezy stoupaček, axonometrická schémata (ÚT, ZTI, plyn), jednopólová schémata rozvaděčů. **Schémata nejsou v měřítku** a axonometrie mají šikmé čáry pod 30° / 45°. Geometrie se nevyrovnává podle kót ani do pravých úhlů.
- Potrubí se označuje **písmeny na čáře nebo u ní** (druh média) a **dimenzí** (`DN 25`, staré `Js 25`, `⌀ 110`, `32×4,4`), materiálem (`PVC`, `PP`, `PE`, `Cu`, `Fe/Zn`, `LT` litina, `Ka` kamenina) a sklonem / spádem šipkou ve směru klesání (`2 %`, `1:50`).
- Normy: ČSN 01 3450 (ZTI a plyn), ČSN 01 3452 (vytápění a chlazení), ČSN 01 3454 (VZT a klimatizace) v revizích z roku 2006. Starší vydání (1980. léta) byla „Výkresy ve stavebnictví – výkresy …“. Elektro podle ČSN EN 60617 (databáze IEC 60617). Pro zjednodušené kreslení potrubí ČSN EN ISO 6412.
- Měřítka půdorysů 1:50, 1:100. Detaily strojoven 1:20, 1:25.

---

## 1. ZTI – kanalizace a vodovod

**Obsah**:
- půdorysy kanalizace (ležaté potrubí pod podlahou, připojovací potrubí, stoupačky, čisticí tvarovky, vpusti, revizní šachty, přípojka),
- půdorysy vodovodu (přípojka, vodoměr, ležaté rozvody, stoupačky, výtokové armatury, ohřívač),
- rozvinuté řezy kanalizačních stoupaček a schéma vodovodu, podélný profil přípojky,
- zařizovací předměty (z podkladu).

**Čáry a označení** (podle legendy výkresu):
- splašková kanalizace `K` / `Sp`, dešťová `Dš` / `D`, jednotná `J`, tlaková `Kt`,
- studená voda `SV` (`V`), teplá `TV` (staré `TUV`), cirkulace `C` (`CV`), požární voda `PV`,
- ležaté potrubí pod podlahou často čárkovaně, stoupačky jako kroužek s označením (`S1`, `KS1`, `V1`),
- ve schématu mají jednotlivá média různé typy čar. Vždy se řídit legendou.

**Kótování**: dimenze (`DN 100`, `⌀110`, staré `Js 100`, `150 Ka`), spád `2 %` šipkou, výška dna potrubí / nivelety (`−1,350` / `ÚD −1,35` = úroveň dna), délky úseků, kóty os stoupaček od zdí.

**Typické značky**: zařizovací předměty (vana, sprcha, umyvadlo, WC se splachovací nádržkou, pisoár, bidet, dřez, výlevka, pračka), čisticí tvarovka `ČT`, podlahová vpusť (kroužek / čtverec s křížem), střešní vpusť, lapač střešních splavenin, revizní šachta (kroužek nebo čtverec s písmenem `RŠ` / `Š`), odvětrání nad střechu (`VH` větrací hlavice), vodoměrná šachta, uzávěr, výtokový ventil, nástěnná baterie, zpětná klapka.

**Staré vs. dnešní**: staré materiály litina (`LT`), kamenina (`Ka`), azbestocement (`AZC`, `Eternit`), ocelové pozinkované trubky (`Fe Zn ¾"` – **palce!**). Dimenze vodovodu v palcích (`½"`, `¾"`, `1"`, `5/4"`, `6/4"`, `2"`). Septiky a žumpy u RD. Dešťová voda do vsakovací jámy.

**Pozor**: palcové dimenze (`¾"` ≈ DN 20) nejsou délkové kóty. Rozvinutý řez není v měřítku půdorysu. Čárkovaná čára v ZTI = potrubí pod podlahou / v zemi, ne skrytá hrana konstrukce.

## 2. Ústřední vytápění (ÚT)

**Obsah**: půdorysy s otopnými tělesy, rozvody (přívod a zpátečka), stoupačky, zdroj tepla (kotel, předávací stanice), komín, armatury. Axonometrické / rozvinuté schéma soustavy. Výpis otopných těles.

**Čáry**: přívodní potrubí a zpětné potrubí rozlišené typem čáry (např. plná / čárkovaná) nebo barvou (přívod červeně, zpátečka modře). Expanzní, pojistné a odvzdušňovací potrubí dalšími typy. Označení větví číslicí na potrubí. **Vždy podle legendy**: stejný typ čáry může mít v různých projektech jiný význam.

**Značky**: otopná tělesa v půdorysu jako obdélník podél stěny (článková, desková, konvektor, registr z trubek, otopný had. U hadů a registrů se kreslí skutečný počet trubek), čerpadlo (kroužek s trojúhelníkem), expanzní nádoba, kotel, směšovací ventil.

**Zkratky armatur** (výběr): `V` ventil, `PV` přímý, `RV` rohový, `ŠV` šikmý, `TRV` termostatický rohový, `ZV` zpětný ventil, `K` kohout, `KK` kulový kohout, `Š` šoupě, `RŠ` regulační šroubení, `PjV` pojistný ventil, `TV` trojcestný ventil, `OV` odvzdušňovací ventil, `F` filtr, `Č` čerpadlo. **Pozor**: `TV` znamená teplou vodu i trojcestný ventil. Rozhoduje kontext a legenda.

**Kótování**: dimenze potrubí, spád (`↘ 3 ‰`), výkony těles (`W`, staré `kcal/h`!), typ a délka tělesa (`DT 11 600/1000`, staré `Kalor 500/160 – 12 čl.`), výšky os potrubí.

**Staré vs. dnešní**: staré soustavy samotížné (velké dimenze, spády), litinová článková tělesa (`Kalor`, `Termo`), výkony v kcal/h (1 kcal/h ≈ 1,163 W), kotle na tuhá paliva s uhelnou.

**Pozor**: `12 čl.` = počet článků, ne kóta. Výkon v kcal/h vs. W.

## 3. Vzduchotechnika (VZT)

**Obsah**: půdorysy a řezy s potrubím, VZT jednotky, distribuční prvky (vyústky, anemostaty, talířové ventily), požární klapky, tlumiče hluku, prostupy konstrukcemi, schéma zařízení.

**Čáry**: potrubí **dvěma čarami** ve skutečné šířce (obdélníkové i kruhové), osa potrubí čerchovaně. Potrubí nad rovinou řezu čárkovaně. Druh vzduchu (přívod, odvod, čerstvý, odpadní) se rozlišuje šipkami a barvou nebo písmenem podle legendy.

**Kótování**: rozměr potrubí `400×250` (šířka × výška) nebo `⌀200`, výška osy / spodní hrany (`SH +2,800`), průtok `m³/h`, prostupy (`otvor 450×300`).

**Značky**: vyústka (obdélník se šipkou), anemostat (čtverec s úhlopříčkami / kroužky), talířový ventil (kroužek), požární klapka (`PK`, kříž v potrubí), regulační klapka, ventilátor (kroužek s lopatkami), tlumič.

**Staré vs. dnešní**: ve starých obytných domech VZT téměř chybí. Jen průduchy ve zdivu, větrací průduchy v komínových tělesech, ventilátory v WC/koupelnách, digestoře. Větší objekty (školy, kina) mají VZT jako samostatnou část.

**Pozor**: rozměr `400×250` je průřez potrubí, ne kóta polohy. Dvojice čar potrubí se nesmí převést jako zeď (příčka). V legendě bývá barevné rozlišení, které se na černobílé kopii ztratí.

## 4. Elektroinstalace (silnoproud, slaboproud, hromosvod)

**Obsah**: půdorysy světelných a zásuvkových okruhů (vývody, vypínače, svítidla, zásuvky, rozvaděče), slaboproud (zvonky, telefon, TV/STA, data, EPS, EZS), hromosvod (jímače, svody, zkušební svorky, uzemnění), schémata rozvaděčů, legenda značek.

**Čáry**: vedení tenkou čarou nebo jen naznačená (dnes často jen značky s číslem okruhu). Počet vodičů krátkými šikmými čárkami přes vedení nebo číslem. Hromosvod tlustou čárkovanou / čerchovanou čarou podle legendy.

**Typické značky** (ČSN EN 60617, vždy ověřit v legendě výkresu):
- svítidlo: kroužek s křížem (`⊗`), zářivka: úsečka s krátkými čárkami na koncích,
- vypínač: malý kroužek s šikmou čárkou (jednopólový), střídavý s čárkami na obě strany, tlačítko kroužek s tečkou,
- zásuvka: půlkruh s čárkou (jednoduchá), s více čárkami pro vícenásobnou, s ochranným kolíkem / třífázová podle doplňků,
- rozvaděč: obdélník (často z poloviny vyplněný), elektroměr, jistič,
- slaboproud: zvonek, telefonní zásuvka, anténní zásuvka, hlásič.

**Kótování**: výšky montáže (`v = 1200` vypínače, `v = 300` zásuvky), délky vedení, průřezy (`CYKY 3×2,5`, staré `AYKY`, `CYA`, hliníkové vodiče `AY`), jištění `B16`.

**Staré vs. dnešní**: staré instalace hliníkové (`AY`, `AYKY`), dvouvodičové bez ochranného vodiče, rozvaděče s pojistkami, slaboproud jen zvonek a telefon. Značky se v čase měnily. Bez legendy nehádat.

**Pozor**: elektro značky jsou malé a husté. Nepřiřazovat je ke zdem ani k otvorům. Čísla u značek jsou čísla okruhů, ne kóty.

## 5. Plynoinstalace

**Obsah**: přípojka a hlavní uzávěr plynu (HUP), plynoměr, rozvod (ležaté potrubí, stoupačky), spotřebiče (kotel, sporák, karma, WAW), odtah spalin, větrání, schéma (axonometrie).

**Čáry a označení**: plynovod typem čáry podle legendy, často s písmenem `P` / `G` na čáře nebo žlutou barvou. Ve schématu axonometrie.

**Kótování**: dimenze (`DN 25`, staré `Js 25`, palce `1"`), materiál (`ocel`, `Cu`, `PE`), tlak (`NTL`, `STL`, kPa / staré `mm v. sl.`, `kp/m²`), výška uložení, délky úseků.

**Značky**: HUP (kohout ve skříňce), plynoměr (obdélník s písmenem / G), kulový kohout, spotřebiče jako obdélník s označením, regulátor tlaku, komín/odtah.

**Staré vs. dnešní**: staré domy svítiplyn (do 1970–1990), karmy v koupelnách, plynové kamínko (`WAW`, `Karma`, `Petry`). Tlak v mm vodního sloupce.

**Pozor**: `NTL` / `STL` jsou zkratky tlaku, ne popisy místností. Žlutá barva plynu na modrotisku zmizí.

---

## Zdroje
- [tzb-info – schematické značky pro kreslení dokumentace ve vytápění](https://www.tzb-info.cz/tabulky-a-vypocty/114-znacky-pro-kresleni-dokumentace-ve-vytapeni): druhy čar v ÚT, potrubí podle teplonosné látky, otopná tělesa, armatury a jejich písmenné zkratky, značky látek (TV, HV, SV, TUV, CV, P).
- Anotace norem: [ČSN 01 3450 (ZTI a plyn)](https://www.tzb-info.cz/normy/csn-01-3450-2006-02), [ČSN 01 3452 (vytápění a chlazení)](https://www.tzb-info.cz/normy/csn-01-3452-2006-02), [starší ČSN 01 3452](https://www.tzb-info.cz/normy/csn-01-3452), [ČSN 01 3454 (VZT)](https://www.tzb-info.cz/normy/csn-01-3454-2006-02), [ČSN EN ISO 6412-3](https://www.tzb-info.cz/normy/csn-en-iso-6412-3-2018-08), [třída 13 00 (značení potrubí podle média)](https://www.tzb-info.cz/normy/trida-13-00?obor=2).
- [Agentura ČAS – grafické značky na schématech (IEC 60617)](https://agenturacas.gov.cz/wp-content/uploads/Graficke-znacky-na-schematech.pdf).
