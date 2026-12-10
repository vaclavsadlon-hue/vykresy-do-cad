# Pro čtení (předání session `knowhow-cteni`)

Strukturovaný souhrn poznatků z [druhů výkresů](README.md), které by se měly promítnout do promptu a šablony v `js/ai.js`. Tato session prompt neměnila. Body jsou seřazené podle přínosu pro přesnost DXF. U každého je **co Claude má udělat** a **proč**.

Značení: 🟥 zásadní (bez toho vznikají chybné rozměry nebo ztracený obsah), 🟨 důležité, 🟩 vylepšení.

---

## A. Rozpoznání druhu výkresu a jeho důsledky

🟥 **A1. Rozšířit `drawing.type`** (dnes `pudorys | rez | pohled | situace | detail | zaklady | krov | vykres_tvaru | vyztuz | tzb | jiny`) o:
- `bouraci` (bourací práce / stavební úpravy), `pasport` (zaměření / pasport), `schodiste`, `vypis_otvoru` (výpis oken a dveří), `tabulka`, `sestava_dilcu`, `ocel`, `drevo`, `profil` (podélný profil sítě), `schema` (TZB / elektro schéma bez měřítka), `katastr`,
- a `tzb_profese: zti | ut | vzt | elektro | plyn | site | null`.

Proč: druh mění pravidla. Schéma a profil se nesmí vyrovnávat podle měřítka, bourací výkres musí rozlišit tři stavy a výztuž má čísla, která nejsou kóty.

🟥 **A2. Více obrazů na listu**: list často obsahuje půdorys + řez + detaily s **různými měřítky**. Navrhuji pole `views: [{type, title, scale_text, scale_denominator, x0,y0,x1,y1}]`. Každý prvek pak patří do view podle polohy. Kóty a vyrovnání počítat zvlášť pro každé view. Bez toho se detail 1:10 vyrovná s půdorysem 1:100.

🟥 **A3. Nestejné měřítko a obrazy bez měřítka**:
- podélný profil: `scale_h` (délky) a `scale_v` (výšky) zvlášť. Číst tabulku pod profilem (staničení, výšky, spády),
- schémata (rozvinuté řezy, axonometrie ÚT / ZTI / plyn, jednopólová schémata, statická schémata): `not_to_scale: true`. Žádné vyrovnání podle kót a žádné narovnání šikmých čar do pravých úhlů.

## B. Jednotky a zápis čísel

🟥 **B1. Jednotka podle druhu a doby**: stavební část 1950–1990 typicky **cm s horním indexem** (`31⁵`), konstrukční výkresy (tvar, výztuž, ocel) **mm**, situace **m** (2 desetinná místa), plány před 1950 **m** nebo **vídeňské míry** (`3° 2' 6"`). Do `unit_evidence` uvést důvod (poznámka, tloušťky zdí `15/30/45`, místnosti).

🟥 **B2. Čísla, která nejsou délkové kóty** (nesmí do `dimensions`, patří do `texts` / `element_marks` / `notes` s kategorií):
- průřezy `b/h`: `14/16`, `250/450` (dřevo, trámy) → `texts.category = 'section'` + `refers_to`,
- profily `I 16`, `IPE 200`, `L 60/6`, `JÄKL 100/100/4`,
- výztuž `5× ⌀12 – 3`, `⌀8 á 150`, `KARI 6/150`, pozice v kroužku,
- dimenze potrubí `DN 25`, `Js 25`, `⌀110`, `¾"`, rozměr VZT `400×250`,
- otvory `900/1970`, `80/197` (šířka/výška) → do `openings.width_mm/height_mm`,
- schodiště `14 × 175/280` → `stairs.label` + `steps`,
- počty článků `12 čl.`, výkony `W`, `kcal/h`, síly `kN`, `Mp`,
- souřadnice S-JTSK (`Y = 745 123,45`), staničení `0,125.40`, výšky bodů terénu.

🟨 **B3. Staré jednotky a značky** (zachovat text doslova, do `note` doplnit výklad): `Js` = DN, `Jt` = PN, `kp`, `Mp`, `kp/cm²`, `kcal/h`, `mm v. sl.`, beton `B 170`, ocel `10 425 (V)`, `11 373`. Výšky `Bpv` × `Jadran` do `drawing.level_datum` (nepřepočítávat).

🟨 **B4. Výškové kóty**: staré na 2 desetinná místa (`+2,80`), někdy relativní ke každému podlaží (`±0,00` v každém půdorysu). Rozlišit absolutní (`285,40`, m n. m.) a relativní. Do `levels` přidat `kind: floor | top | bottom | terrain_orig | terrain_new | foundation | ridge | eaves | sill | head | pipe_invert | other`.

## C. Čáry a jejich význam podle druhu

🟥 **C1. Čárkovaná čára má víc významů**. Rozlišit podle druhu výkresu a legendy (`lines.kind`):
- půdorys: konstrukce nad rovinou řezu (`hidden_above`), zakrytá hrana (`hidden`),
- bourací výkres: **bouraná konstrukce** (nový `kind: demolished`),
- základy: obrys zdi nad základem,
- ZTI: potrubí pod podlahou / v zemi (nepatří k zdem!),
- situace: obrys střechy, ochranné pásmo sítě,
- výkres tvaru: trám / průvlak pod deskou.

🟥 **C2. Úhlopříčky**: jedna úhlopříčka přes pole desky / dílce = rozsah desky nebo dílec (`slab_diagonal` + značka `D1`/typ dílce). Kříž v obdélníku = otvor / prostup (`penetration_cross`). Úhlopříčky místnosti v zaměření = kontrolní míry (kóty!). Na výkrese dřeva kříž v malém obdélníku = **průřez řeziva**.

🟨 **C3. Nové `lines.kind`**: `demolished`, `new` (nové konstrukce ve stavebních úpravách), `boundary` (hranice pozemku, čerchovaná se dvěma tečkami), `contour` (vrstevnice), `slope_hatch` (svahové šrafy), `rebar` (prut výztuže), `pipe` / `duct` / `cable` s `tzb_medium` (`K`, `Dš`, `SV`, `TV`, `C`, `ÚT-P`, `ÚT-Z`, `VZT`, `P`, `E`…), `protective_zone`, `stair_walkline` (výstupní čára), `dimension_only` (kótovací čáry kreslené bez čísla).

🟨 **C4. Rovina řezu**: tlustá čerchovaná s krátkými úseky jen na koncích a v lomech + šipky + písmena (`section_line` + `label`). Lomený řez má tlusté úseky i v lomech. Číst směr pohledu (šipky).

## D. Šrafy a materiály

🟥 **D1. Kolorování a barvy**: přidat `hatch_regions.color` (`red | yellow | grey | black | blue | green | brown | none`) a `fill: solid | lines | dots | mixed`. Barva rozlišuje stavy (nové červeně, bourané žlutě) i materiály (cihla červeně). Bez barvy se ztratí informace o bourání.

🟨 **D2. Rozšířit `HATCH_PATTERNS`**: `wood_cross` (průřez řeziva křížem / letokruhy), `wood_long` (podél vláken), `plaster` (omítka tečkami), `masonry_mixed` (smíšené / lomové zdivo nepravidelnými mnohoúhelníky), `fill_earth` (násyp × rostlá `earth`), `slope` (svahové šrafy, nejde o materiál), `demolished` (křížová šrafa bourání), `solid_black` (začerněné nosné zdi v 1:100).

🟨 **D3. Šrafa jen u kraje zdi** (ruční starý výkres): šrafa pásem podél líce znamená **celou zeď** daného materiálu. `hatch_regions.polygon` má být celý průřez zdi, ne jen pruh šraf. Původní čáry šraf zůstanou v kresbě.

🟩 **D4. Legenda hmot má přednost**. Přečíst ji vždy jako `notes.kind = 'legend'` s dvojicemi „vzor → materiál“ a použít je pro `pattern`.

## E. Texty, značky, tabulky

🟥 **E1. Opravené kóty a texty**: přeškrtnutá hodnota + nová hodnota = platí nová. Přidat `dimensions.corrected_from` (stará hodnota) a `confidence`. Varování do `warnings`.

🟨 **E2. Razítko starých projektů**: `title_block.other` doplnit o `HIP`, `OP`, `stupeň` (`ÚP`, `PP`), `typový projekt` (označení typu), `schválil MNV/ONV`, `číslo zakázky`. Ověřovací razítka stavebního úřadu a pasportu přepsat jako text.

🟨 **E3. Výpisy a tabulky** (výztuž, řezivo, okna, dveře, místnosti, klempířské prvky): `notes.kind = 'table'` s celým obsahem (řádky a sloupce, např. TSV). Hodnoty v tabulce se nesmí míchat s kótami.

🟨 **E4. Okna a dveře**: `openings` doplnit o `swing_side: L | P`, `type: single | double | sliding | swing | folding`, `sill_mm`, `frame: spaletove | zdvojene | jednoduche | null`. Ve výpisu pohled zvenku / zevnitř (`view_side`).

🟨 **E5. Symboly**: rozšířit `symbols.kind` o TZB a situaci: `radiator`, `boiler`, `pump`, `valve`, `floor_drain`, `cleanout`, `manhole`, `hydrant`, `gas_meter`, `hup`, `socket`, `switch`, `light`, `distribution_board`, `diffuser`, `fire_damper`, `tree`, `survey_point`, `rebar_mark`, `weld`, `support` (statické podpory). Každý s `label` doslova.

🟩 **E6. Víceznačné zkratky** (`UT`, `TV`, `P`, `OK`, `K`, `V`): v promptu uvést, že význam určuje druh výkresu a legenda. Při nejistotě nechat text doslova a přidat `warnings`.

## F. Pořadí čtení podle druhu (doplnění pravidel bod 10)

- **Situace**: severka a měřítko → hranice a parcelní čísla → stavba a odstupy → výšky (±0,000 v m n. m.) → sítě podle legendy → tabulka souřadnic.
- **Bourací / stavební úpravy**: legenda stavů → bourané (i slabé žluté) → nové → nové otvory a překlady → kóty nových konstrukcí.
- **Výkres tvaru**: pohled shora / zdola → osy → prvky a jejich značky → tloušťky desek a průřezy → otvory (kříž) × rozsahy desek (úhlopříčka) → výšky.
- **Výztuž**: obrys → pozice prutů a jejich zápisy → řezy → výpis výztuže (tabulka).
- **TZB**: legenda médií a značek → stoupačky → ležaté rozvody s DN a spády → předměty a armatury → schéma (bez měřítka).
- **Profil sítě**: obě měřítka → tabulka pod profilem → šachty a spády.
- **Pasport / zaměření**: kóty včetně úhlopříček → nepravoúhlé tvary nechat → tloušťky zdí podle kót → klenby a trámy textem.

## G. Kontroly navíc (pro `reconstruct.py` / `kontrola.py`, k zvážení)

- schodiště: `počet × výška stupně` = konstrukční výška podlaží (±10 mm),
- výztuž: počet prutů v zápisu vs. rozsah / rozteč (`(L / á) + 1`),
- profil sítě: spád = rozdíl výšek dna / délka úseku,
- bourací výkres: každá bouraná konstrukce má hladinu `STAV_BOURANE` a nemizí,
- pasport: když se protilehlé strany místnosti liší > 20 mm, **nenarovnávat** do obdélníku.
