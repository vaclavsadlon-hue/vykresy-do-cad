---
verze: 2
generator: ">=0.3.0"
oblast: styl
pro: oboji
---
# Konvence půdorysu 1:50 (styl školní předlohy 124 PSI1, Porotherm)

**Je to styl, ne zákon.** Kresli to jen, když to je na papíře (předloze, skenu), nebo když to zapíná zvolený styl (`popis.styl` v modelu). Zásada „nic nepřidávat, nic nevynechat“ má přednost. Slouží jako kontrolní seznam: projdi předlohu prvek po prvku, ať nic, co na ní je, nechybí.

Sloupec **pravidlo** je obecný (převezme ho i jiný server), sloupec **zápis v modelu** platí pro `vykresy-acad` (`docs/model-acad.md`).

## Zdi a šrafy
| pravidlo | zápis v modelu |
|---|---|
| Obvodové zdivo 500 (Porotherm 50): šrafa souvislé čáry 45° + čárkované 135° | `zdi[].vzor: [["ANSI31",0.47,0],["DASH",0.47,135]]` |
| Příčky 115/140 v půdorysu bez šrafy, vzor jen v legendě (115 vodorovné čáry, 140 šikmé) | `zdi[].vzor: []`; vzorky legendy jako `srafy` (`LINE 0.315`, `ANSI31 0.7`) |
| Zlom kresby = čára zlomu, zeď končí do prázdna | `zdi[].presah: [0, …]` + čára zlomu v `cary` |

## Okna
| pravidlo | zápis v modelu |
|---|---|
| Rám okna v půdorysu: pás 50 mm, střed 50 mm od osy zdi dovnitř, příčky 100 mm od ostění | `otvory[].ram: {"sirka":50,"posun":-50,"pricka":100}` |
| Značka okna v kroužku (O1…) s odkazovou čarou do osy okna, vně domu | `texty` s `ramecek: "kruh"`, `odkaz` |
| Kóta okna má dva řádky: nad čarou šířka, pod čarou `parapet (výška)` nebo jen výška (bez parapetu) | text úseku `<>\X750 (1280)` / `<>\X2280` |

## Překlady
| pravidlo | zápis v modelu |
|---|---|
| Nad oknem i dveřmi pásy vložek (5× KP 7 ve zdi 500 = čáry po 70 mm), protažené o uložení (125 mm do 1,25 m, jinak 250 mm), v otvoru symbol (úhlopříčky) | `cary` s `druh: "preklad"` (hladina PREKLADY) |
| U dveří v příčce překlad KP 11,5 ohraničený čarami za ostěním | `cary` `druh: "preklad"` |
| Značka překladu v kroužku (P1…) + výpis překladů (OZN., typ, počet, celkem ks) | `texty` `ramecek: "kruh"`; tabulka jako texty `zarovnani: "vlevo"` |

## Dveře
| pravidlo | zápis v modelu |
|---|---|
| Zárubně 50 mm u obou ostění: otvor 800 → křídlo 700, otvor 900 → křídlo 800 | `otvory[].zarubne: 50` (z popisu: (otvor − křídlo)/2) |
| Práh: obdélníček v otvoru + symbol „N“ | `cary` v hladině DVERE |
| Značka dveří: kroužek dělený vodorovně, nahoře D1, dole P/L; u svislých dveří otočený o 90° | kružnice + čára v `cary` (OZNACENI), dva `texty` `pevne` |
| Popis křídla `700/1970` u dveří; kóta otvoru 800 nad čarou a 2000 pod ní | `texty` `rot`; úsek kóty `<>\X2000` |

## Kóty
| pravidlo | zápis v modelu |
|---|---|
| Vně 3 řady: otvory a pilíře, rozměr mezi líci, celkový (+ přesahy) | `koty[]` řetězce s `cara` |
| Vnitřní řetězce přes místnosti včetně tlouštěk příček | `koty[]` |
| Krátké úseky (115, 140, 150, 250, 500) mají text vyvedený odkazovou čarou | úsek `" "` + `texty` `pevne` + odkazová čára v `cary` (KOTY); generátor i appka umí i samy (`popisky.py`) |
| Značka ARCHTICK, písmo 2,5 mm | styl KOTY (výchozí) |

## Výškové kóty
| pravidlo | zápis v modelu |
|---|---|
| ±0,00 v rámečku v místnosti | `texty` + rámeček |
| Výšky nadpraží/překladů (+2,000 …): text na lomené odkazové čáře se šipkou, otočený podle čáry (ne trojúhelník) | zatím `cary` (KOTY_VYSKOVE) + `texty` `pevne` |

## Zařízení a vybavení
| pravidlo | zápis v modelu |
|---|---|
| Skříně (obdélník s úhlopříčkami), vana, WC, umyvadla, spotřebiče | `cary` `druh: "zarizeni"` (hladina ZARIZENI) |
| Obklad v koupelně: čára souběžně se stěnou | `cary` `druh: "obklad"` |
| Čísla místností jen číslem, když předloha má plochy v tabulce | `texty` (vrstva MISTNOSTI), ne `mistnosti` |

## List
| pravidlo | zápis v modelu |
|---|---|
| A3 na šířku, výkres vlevo; vpravo legenda materiálů, výpis prvků, tabulka místností, výpis překladů, severka; razítko vpravo dole | `list.format`, `texty`, `cary`, `razitko` |
| Texty tabulek a legendy zarovnané vlevo | `texty[].zarovnani: "vlevo"` |
| Razítko nesmí překrýt kóty, nic se nesmí oříznout | `list.okno` (mm papíru) + `list.stred` (bod modelu) |
