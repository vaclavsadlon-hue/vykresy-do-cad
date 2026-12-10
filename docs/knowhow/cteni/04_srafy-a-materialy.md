# 04 – Materiálové šrafy

Výchozí tabulka vzorů a jejich převod na DXF HATCH je v [`docs/pravidla-vykresu.md`](../../pravidla-vykresu.md) bod 6 a v promptu (`ŠRAFY`). Zde jsou doplňky pro čtení.

## Zásady (ČSN 01 3406, výuka FAST VUT)
- Šrafuje se **jen to, co je v řezu**. Konstrukce v pohledu se nešrafují.
- **Převládající materiál smí zůstat bez šrafy** („prázdná šrafa“) – to musí být uvedeno v legendě. Nešrafovaná zeď mezi dvěma silnými líci tedy není chyba čtení; materiál se vezme z legendy.
- Výkres má mít **legendu hmot**; má přednost před obecnou tabulkou. U ručního kreslení se nedodržuje přesný úhel ani rozteč, ale vzor musí být v celém výkrese jednoznačný.
- Šrafy se kreslí tenkou čarou; obrys konstrukce v řezu je velmi tlustý (u zdi v kontaktu se vzduchem) nebo tlustý.

## Rozlišení podobných vzorů
| Vypadá jako | Častý význam | Jak odlišit |
|---|---|---|
| šikmé čáry 45° hustě | cihelné zdivo | nejčastější vzor u nosných zdí v půdorysu |
| šikmé čáry 45° řídce + tečky | železobeton | tečky / trojúhelníčky mezi čarami |
| šikmé čáry střídavě 2 hustoty | tvárnice, jiné zdivo, příčky | legenda; příčky bývají tenčí (65–150) |
| křížová šikmá šrafa | ŽB sloupy (bez legendy), kamenné zdivo, na starých výkresech i „nové zdivo“ | legenda; u malých čtvercových průřezů skoro vždy sloup |
| tečky a trojúhelníčky | prostý beton (základy, mazaniny) | bez šikmých čar |
| plně černá | ocel, malé ŽB průřezy, někdy nové konstrukce | velikost průřezu, legenda |
| šedá výplň (na skenu tónovaná) | železobeton, nové konstrukce | legenda |
| vlnovka / cik-cak | tepelná izolace | mezi dvěma tenkými čarami |
| silná + tenká čára souběžně | hydroizolace | v řezu podél základů a podlahy na terénu |
| čárky u povrchu, šikmé | rostlý terén | pod základy a vedle |
| kroužky | štěrk, štěrkopísek, škvára | v podsypech a pod podlahou |
| letokruhy, úhlopříčky v obdélníku | dřevo (trámy, pozednice, krokve) | úhlopříčka = trám v řezu |

## Výkresy stavebních úprav (rekonstrukce)
- **Stávající** konstrukce: šrafa nebo nešrafovaně, šedě; **bourané**: čárkovaně / tečkovaně, na barevných výkresech žlutě; **nové**: plně, šrafou nebo červeně. Na černobílém skenu se barvy ztrácí – rozhoduje legenda („BOURANÉ KONSTRUKCE“, „NOVÉ ZDIVO“). Bourané konstrukce **nepatří do `walls`** jako stávající zdi – zapsat je do `lines`/`hatch_regions` s poznámkou „bourané“ a upozornit.
