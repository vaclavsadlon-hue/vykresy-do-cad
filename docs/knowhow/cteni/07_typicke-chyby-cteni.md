# 07 – Typické chyby čtení a jak je poznat

| Chyba | Jak se projeví | Jak poznat / předejít |
|---|---|---|
| **Špatná jednotka** (cm čteno jako mm) | zdi 45 mm, místnosti 360 mm; nebo naopak 45000 mm | `vec_dim_unit`, `vec_wall_thickness`, `vec_dim_sheet`; určit jednotku z více vodítek (03 bod 1) |
| **Ztracený horní index** (`47²⁵` → 4725 vs 472) | řetězec nesedí o 9/10 hodnoty | `vec_dim_convert`, `dim_chain_sum` |
| **Spodní údaj otvoru jako délka** (`1750(850)`) | řetězec je delší o 1750; „kóta“ bez hraničních značek | `vec_dim_opening_height`; v promptu výslovně |
| **Záměna podobných číslic** v rukopisu: 1↔7, 3↔8, 5↔6, 0↔6, 4↔9, 2↔7 | součet řetězce nesedí o násobek 100/1000 nebo o rozdíl dvou číslic | `dim_chain_sum` ukáže rozdíl; dopočítat chybějící z celkové kóty jen jako návrh (nikdy potichu) |
| **Desetinná čárka** v ploše místnosti (`18,45` → 1845) | plocha 1845 m² | `vec_room_area` |
| **Výšková kóta jako délková** | `+2,800` v `dimensions` | prompt: výšky jen do `levels`; `value_m` vs text `vec_level_value` |
| **Číslo přiřazené k sousednímu úseku** (málo místa, čísla střídavě nad/pod) | dva sousední úseky prohozené – součet sedí, geometrie ne | kóta proti kresbě (`reconstruct.py` „neodpovídá měřítku“) |
| **Duplicitní kóta z překryvu výřezů** | stejná kóta 2× | `dim_duplicate`, slučování `mergeDims` |
| **Číslo kóty mimo výřez** | kóta s `?` | `?` se doplní ze sousedního výřezu; zbylé do upozornění |
| **Prohozená šířka a výška dveří** (`197/80`) | dveře 1970 široké | `vec_open_swap` |
| **Parapet v m čtený jako mm** (`P 0,850` → 0,85 mm) | parapet ~0 | `vec_open_sill` |
| **Schodiště** `17×175/280` čteno `17×17,5/28` bez převodu | 2h+b = 63 | `vec_stair` (převádí cm automaticky, varuje jen u nesmyslu) |
| **Bourané konstrukce jako stávající zdi** | zeď navíc | legenda; čárkovaný / tečkovaný obrys; prompt |
| **Ruční oprava ignorována** (přeškrtnuto, dopsáno) | v DXF stará hodnota | prompt: `note` + `texts` category `correction` + `warnings` |
| **Šrafa převládajícího materiálu chybí** → `unknown` | zdi bez materiálu | legenda („nešrafováno = …“) |
| **„1. patro“ = 2NP** na starém výkresu | špatné podlaží | 01 Podlaží; `vec_room_floor` |
| **Číslo místnosti vs plocha** prohozené | místnost „18,45“ s plochou 104 | kategorie textu podle tvaru (plocha má čárku a m²) |
| **Kóta os místo kóty líců** | posun zdí o polovinu tloušťky | `chain_role axis`; osa uprostřed zdi, pokud kóty neurčí jinak |
| **Měřítko z razítka neodpovídá kresbě** (kopie zmenšená) | kóty proti kresbě systematicky ×0,7 / ×1,41 | rozhoduje číslo kóty, měřítko jen pro odhad; `reconstruct.py` měřítko z kót |

Postup při rozporu: číslo z papíru se **nepřepisuje**. Rozpor se hlásí s rozdílem a podezřelou hodnotou; nejistá místa jdou do `unreadable`, aby je uživatel viděl na skenu.
