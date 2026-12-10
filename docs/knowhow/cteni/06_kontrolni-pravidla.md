# 06 – Kontrolní pravidla věrohodnosti (co je nesmysl)

Kontroly **nic neopravují** – číslo z papíru má přednost. Hlásí místa, kde je přečtení pravděpodobně chybné, aby je uživatel zkontroloval proti papíru. Výsledek: upozornění v appce (krok Kontrola) a značka v hladině `KONTROLA` v DXF.

Úrovně: **warn** = téměř jistě chyba čtení nebo jednotky; **info** = netypické, ověřit.

## A. Kontroly konzistence kót (už dříve, `kontrola.check`, pravidla bod 4.4)
| # | Pravidlo | Kód |
|---|---|---|
| 1 | součet řetězce = celková kóta (±2 mm) | `dim_chain_sum` |
| 2 | celkové kóty na protilehlých stranách stejné | `dim_opposite` |
| 6 | formát výškové kóty (znaménko, 3 desetinná místa) | `level_format` |
| 8 | žádná kóta dvakrát | `dim_duplicate` |
| 3, 4, 7 | kóta proti kresbě, osy, plochy místností | `reconstruct.py` |

## B. Kontroly věrohodnosti (nové, `kontrola.plausibility`)
| Kód | Pravidlo | Úroveň | Proč |
|---|---|---|---|
| `vec_dim_convert` | `value_mm` musí odpovídat zápisu `value_text` v jednotce výkresu (mm: beze změny; cm: ×10, horní index = mm; m nebo desetinná čárka podle jednotky) | warn | chyba převodu cm↔mm, ztracený horní index, přečtená čárka |
| `vec_dim_unit` | medián délkových kót < 120 mm nebo > 30 m | warn | špatně určená jednotka celého výkresu |
| `vec_dim_sheet` | kóta větší než 1,3 × rozměr listu v měřítku | warn | kóta se na papír nevejde → chyba jednotky, měřítka nebo čtení (přidaná nula) |
| `vec_dim_opening_height` | kóta tvaru `1750(850)` se součtem 1800–3400 v řetězci | info | spodní údaj otvoru (výška + parapet) vložený jako délka |
| `vec_wall_thickness` | tloušťka zdi < 50 nebo > 1500 mm | warn | nesmysl |
| `vec_wall_atypical` | tloušťka mimo typickou řadu (souhrnně jedno upozornění) | info | překlep, záměna číslic (130 ↔ 150, 380 ↔ 300) |
| `vec_wall_scale` | `thickness_mm` vs tloušťka změřená ve skenu – poměr > 2,5× | warn | chyba jednotky nebo přiřazení kóty k jiné zdi |
| `vec_open_size` | dveře šířka 500–2600, výška 1700–3200; okno 250–5000 × 250–3500 | warn | nesmyslný rozměr |
| `vec_open_swap` | dveře s výškou menší než šířkou | warn | prohozená čísla (š/v) |
| `vec_open_sill` | parapet z poznámky (`p=900`, `P 0,850`) mimo 0–2500 mm | warn | chyba jednotky parapetu |
| `vec_stair` | `n× h/b`: 2h + b mimo 590–670 mm, h mimo 120–220, b mimo 200–400 | warn | chyba čtení popisu schodiště |
| `vec_level_value` | `value_m` neodpovídá textu výškové kóty | warn | chybný převod (např. `+2,800` → 28) |
| `vec_level_value` | relativní výška nad ±150 m (bez „m n. m.“ / Bpv) | warn | absolutní výška bez označení nebo chyba |
| `vec_room` | plocha místnosti mimo 0,3–1000 m² | warn | ztracená desetinná čárka |
| `vec_room` | světlá výška mimo 1800–6000 mm | warn | chyba čtení nebo jednotky |
| `vec_room_floor` | trojmístná čísla místností nezačínají číslem podlaží výkresu (většina) | info | jiné podlaží nebo chybně přečtené číslo |

Tolerance jsou záměrně široké: kontrola má zachytit chyby čtení (řádově, prohozené, chybějící čárka), ne vychytávat netypické, ale skutečné rozměry starých domů.

## C. Kontroly, které dělá člověk (zatím ne kód)
- Počet výšek schodiště × h = rozdíl výšek podlah v řezu.
- Nadpraží oken v jedné fasádě stejné; parapet + výška otvoru = nadpraží.
- Tloušťka zdi v půdorysu = tloušťka v řezu.
- Číslo výkresu a podlaží v razítku = obsah výkresu.
- Osy: rozestupy v půdorysu = v řezu.
Kandidáti na další kontroly – vyžadují spojení více listů (projekt) nebo spolehlivé přiřazení výšek k podlažím.
