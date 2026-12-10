# 04 – Situační výkresy, katastr, polohopis, inženýrské sítě

Výkresy, které ukazují stavbu v území: situace (část C dokumentace), katastrální mapa jako podklad, geodetické zaměření (polohopis a výškopis), inženýrské sítě (situace a podélné profily).

Společné: **souřadnice a výšky jsou absolutní** (S-JTSK, výškový systém Bpv). Kóty v situaci jsou v **m** na 2 desetinná místa (odstupy, rozměry stavby), někdy v mm. Měřítka jsou malá, a proto má každá chyba v měřítku velký dopad. Číslo kóty má vždy přednost.

---

## 1. Situace (C.1 širší vztahy, C.2 celková, C.3 koordinační)

**Typický obsah**:
- **širší vztahy (C.1)**: poloha stavby v obci, výřez katastrální nebo základní mapy, 1:1000–1:10 000,
- **celková situace (C.2)**: hranice pozemku a parcelní čísla sousedů, stavba (obrys 1. NP tlustě, obrys střechy čárkovaně), odstupy od hranic a sousedních staveb, zpevněné plochy, oplocení, přístup a příjezd, výšky (±0,000 v m n. m., terén), severka,
- **koordinační situace (C.3)**: navíc všechny přípojky a sítě (stávající i nové), ochranná pásma, zařízení staveniště, kácení.

**Měřítka**: 1:200, 1:250, 1:500. Staré situace i 1:720 nebo 1:2880 (sáhové katastrální mapy jako podklad).

**Čáry**:
- navrhovaná stavba: velmi tlustá plná (nebo vyplněná / šrafovaná plocha),
- stávající stavby: tenká plná se šrafou nebo šedou výplní, bourané čárkovaně nebo křížkem,
- **hranice pozemku: tenká čerchovaná se dvěma tečkami** (u parcel podle katastru tenká plná),
- obrys střechy / přesahy: tenká čárkovaná,
- osy komunikací: čerchovaná,
- sítě: čára s písmennou zkratkou nebo barvou (bod 4).

**Kótování**: odstupy stavby od hranic (m, `4,50`), rozměry stavby (celkové), poloměry oblouků komunikací (`R 6,00`), výšky: `±0,000 = 285,400 m n. m. Bpv`, výšky terénu (původní `PT`, upravený `UT`), spády zpevněných ploch (`2 %`). Souřadnice lomových bodů (Y, X v S-JTSK) v tabulce.

**Popisy**: parcelní čísla (stavební parcela s prefixem `st.` nebo tečkou), katastrální území, legenda (navrhované / stávající / bourané, sítě), severka, číslo výkresu, měřítko.

**Pozor**:
- **S-JTSK**: souřadnice Y a X jsou kladné hodnoty v řádu stovek tisíc a jednotek milionů metrů (`Y = 745 123,45`, `X = 1 043 210,12`), osy směřují na západ a na jih. Neprohazovat Y/X a nečíst je jako kóty,
- výška `±0,000` se v situaci zapisuje i jako absolutní. Výška terénu se vztahuje k Bpv, ne k ±0,000,
- měřítko situace bývá jiné než u výkresů stavby na stejném listu.

## 2. Katastrální mapa a polohopis

**Obsah**: hranice parcel, parcelní čísla, budovy, druhy pozemků (mapové značky), hranice katastrálních území, body bodových polí. Polohopis při zaměření: obrysy staveb, zpevněných ploch, oplocení, sloupy, šachty, stromy. Výškopis: výškové body s kótami, vrstevnice.

**Měřítka**: 1:1000, 1:2000 (DKM / KMD bez pevného měřítka), staré **1:2880** (stabilní katastr, sáhový systém: 1 palec mapy = 40 sáhů), 1:1440, 1:5000 (SMO-5).

**Značky** (Značkový klíč ČÚZK, příloha katastrální vyhlášky 357/2013 Sb.):
- hranice parcely tenká plná, hranice k. ú. silnější s tečkami,
- stavební parcela: číslo s tečkou / `st.`, budova tenkou čarou se šrafou nebo symbolem druhu,
- druhy pozemků malými symboly (orná půda, zahrada, louka, les, vodní plocha),
- body bodového pole (trojúhelník, kroužek), hraniční znaky (malý kroužek),
- výškové body: tečka / křížek s výškou (`285,47`), vrstevnice tenká plná s popisem výšky.

**Pozor**:
- staré mapy (Rakousko-Uhersko, první republika) jsou v **sáhovém měřítku 1:2880** a mají souřadnicový systém Gusterberg nebo Sv. Štěpán (ne S-JTSK). Vzdálenosti mohou být v sázích a stopách (1 vídeňský sáh = 1,8965 m, 1 stopa = 0,3161 m, 1 palec ≈ 26,3 mm),
- staré výšky mohou být v **jadranském systému** (Jadran). Ten se liší od Bpv přibližně o 0,4 m (Jadran je výš). Přesný rozdíl závisí na místě, při čtení jen zapsat systém, nepřepočítávat,
- katastrální mapa není zaměření: hranice mají omezenou přesnost. Nevyrovnávat stavbu podle mapy.

## 3. Geodetické zaměření (polohopis a výškopis pro projekt)

**Obsah**: zaměřený stav (budovy, zpevnění, terénní hrany, sítě podle viditelných znaků: poklopy, šoupata, hydranty, sloupy), výškové body a vrstevnice, tabulka souřadnic, legenda.

**Čáry**: terénní hrany (svah: tenké čárky šrafy od horní hrany kolmo dolů, delší a kratší střídavě), vrstevnice (základní tenké, zdůrazněné silnější s popisem), stromy (kroužek koruny s tečkou kmene, druh a obvod).

**Pozor**: kóty výšek bodů jsou výšky, ne délky. Svahová šrafa není šrafa materiálu. Do DXF patří do `TEREN` / `KRESBA_PLOCHY`, ne do `SRAFA_*`.

## 4. Inženýrské sítě (situace, podélný profil, přípojky)

**Obsah**: trasy sítí v situaci (vodovod, kanalizace splašková a dešťová, plynovod, elektro NN/VN, veřejné osvětlení, sdělovací kabely, teplovod), šachty, hydranty, ochranná pásma, křížení. U kanalizace a vodovodu **podélný profil**.

**Označení sítí v situaci** (podle legendy výkresu, obvyklá praxe):

| Síť | Zkratka na čáře | Obvyklá barva |
|---|---|---|
| vodovod | `V`, `Vo`, `PV` (přípojka vody) | modrá |
| kanalizace splašková | `K`, `Ks`, `Sp`, `SK` | hnědá |
| kanalizace dešťová | `D`, `Kd`, `Dš` | hnědá / zelená |
| kanalizace jednotná | `J`, `JK` | hnědá |
| plynovod | `P`, `G`, `NTL`, `STL` | žlutá |
| elektro NN / VN | `NN`, `VN`, `E` | červená |
| veřejné osvětlení | `VO` | červená / oranžová |
| sdělovací kabel | `SK`, `SEK`, `TK` | oranžová / zelená |
| teplovod | `T`, `HV` | fialová |

Barvy nejsou normou pro výkresy (ČSN 73 6005 řeší prostorové uspořádání a odstupy sítí) a liší se podle projektanta. Na černobílé kopii zbydou jen zkratky a typy čar.

**Podélný profil**:
- vodorovně délky (staničení `0,000`, `0,025.40` v km nebo m), svisle výšky,
- **vodorovné a svislé měřítko se liší** (např. délky 1:500, výšky 1:50 = převýšení 10×). Proto nejde převést jednou transformací px → mm. Při čtení zapsat obě měřítka,
- pod profilem tabulka: staničení, výška terénu, výška dna (nivelety), hloubka uložení, spád (‰, %), DN a materiál, šachty.

**Kótování**: spády `i = 2,0 %` / `20 ‰`, výšky dna šachet (`DNO 281,35`), poklopy (`POKL. 284,10`), délky úseků, DN.

**Pozor**:
- v podélném profilu neplatí 1:1 v obou osách. Geometrie musí vycházet z čísel v tabulce, ne z kresby,
- ochranné pásmo je čárkovaná čára souběžná se sítí, není to síť,
- stávající sítě bývají kresleny tence nebo čárkovaně, nové tlustě. Rozlišení vždy z legendy.

---

## Zdroje
- [Vyhláška 499/2006 Sb. – tzb-info](https://www.tzb-info.cz/pravni-predpisy/vyhlaska-c-499-2006-sb-o-dokumentaci-staveb) (situační výkresy C.1–C.3), [PDF (VUT)](https://www.fce.vutbr.cz/TST/venkrbec.v/BWA004/podklady/vyhlaska-dokumentace-staveb.pdf).
- [FA ČVUT – situace (cvičení PS II)](https://www.fa.cvut.cz/studium/predmety/pozemni-stavitelstvi-ii/cviceni/2122-ps2-7ul_situace.pdf).
- [ČÚZK – značkový klíč katastrální mapy](https://services.cuzk.gov.cz/doc/znackovy-klic-kn.pdf), [katastrální vyhláška 357/2013 Sb.](https://www.dauc.cz/predpisy/249/357-2013-sb), [VŠB – Katastr nemovitostí II (skripta)](https://www.hgf.vsb.cz/export/sites/hgf/544/.content/galerie-souboru/skripta/Katastr-nemovitosti-II.pdf).
- [ČVUT – geodezie pro architekty](https://k154.fsv.cvut.cz/~kremen/geodezie_pro_architekty_6_2024.pdf).
- [ČSN 73 6005 – anotace (prostorové uspořádání sítí)](https://www.tzb-info.cz/normy/csn-73-6005-2020-10).
