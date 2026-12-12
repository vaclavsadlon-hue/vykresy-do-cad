# Model výkresu (JSON) – formát `vykresy-model`, verze 1

Model výkresu je **čistý popis výkresu podle porozumění**: osy, zdi, otvory, kóty, texty, šrafy a nejistá místa, vše ve skutečných milimetrech stavby a srovnané podle kót. Je oddělený od kreslení:

```
čtení Claude (js/ai.js) + sken ──► reconstruct.Reconstructor.run() ──► MODEL ──┬─► dxfout.export()  → DXF (appka)
                                                                              └─► jiný kreslič     → např. AutoCAD → DWG
```

- **Kód:** [`py/vykresy/model.py`](../py/vykresy/model.py)
  - `dumps(model, underlay=True)` převede model na text JSON.
  - `loads(text)` převede JSON zpět na model, ze kterého umí kreslit `dxfout.export`. Kontroluje přitom formát a verzi.
- **V appce:** příkaz jádra `model_json` vrací bajty JSON (UTF-8). S `underlay=false` vynechá obtažení ze skenu.
- **Test:** `tests/test_real.py` model uloží, načte zpět a nakreslí z něj DXF. Ten se musí po hladinách a typech entit shodovat s DXF kresleným přímo.
- **Testovací model skutečného výkresu:** `tests/data/real/IMG_3255_model.json`. Je jen lokální, gitignorovaný a **necommitovat**. Vzniká z ručního přepisu čtení `tests/data/real/IMG_3255_cteni.json` při spuštění `tests/test_real.py`.

## Souřadnice a jednotky
- Všechny souřadnice a délky jsou v **mm skutečné stavby** (model space 1:1). Výjimky jsou uvedené u položek.
- Osa x vede doprava, osa y nahoru. Počátek je v levém dolním rohu listu (`sheet`).
- Body se zapisují jako `[x, y]`, obdélníky jako `[x0, y0, x1, y1]` (x0 < x1, y0 < y1) a polygony jako seznam bodů. Polygon je uzavřený, poslední bod se neopakuje.
- Čísla jsou zaokrouhlená na 0,001 mm.
- `x`/`y` u `uncertain` a `warnings` jsou **pixely obrázku listu** (pro přiblížení v appce), ne mm. Na mm se převedou přes `px_affine`.

## Hlavička a měřítko

| klíč | typ | význam |
|---|---|---|
| `format` | `"vykresy-model"` | identifikace |
| `version` | int | verze formátu (teď 1). Starší verze appka načte, novější odmítne. |
| `units` | `"mm"` | jednotky |
| `coords` | text | popis souřadnic pro člověka |
| `drawing` | objekt | z čtení: `type`, `title`, `scale_text`, `scale_denominator`, `dimension_unit` (`mm`/`cm`/`m`, v jakých jednotkách jsou kóty **napsané**), `floor_or_level`, `summary` … |
| `title_block` | objekt | razítko: `project`, `investor`, `location`, `author`, `drawn_by`, `date`, `drawing_number`, `part`, `stage`, `other[]` |
| `scale_den` | int | **měřítko tisku a popisu** (normalizované, např. 50 → 1:50). Podle něj se volí výška textů a velikost bublin. |
| `scale_real` | int | poměr zjištěný z kót (informace, např. 35) |
| `scale_given` | bool | měřítko bylo na výkrese napsané (false: zvolené, je v `uncertain`) |
| `sheet` | `{w, h, px:[W,H]}` | rozměr listu v mm stavby a v pixelech skenu |

## Geometrie

### `axes[]` – osy
`{label, o, p1, p2, bubble, r}`
- `o` je `"h"` nebo `"v"`.
- `p1`–`p2` je úsečka osy (čára CENTER).
- `bubble` je `[x, y]` středu bubliny, nebo `null`, když bublina není.
- `r` je poloměr bubliny v mm stavby (5 mm papíru × `scale_den`).
- `label` je popis v bublině; `""` znamená nepřečtený.

### `walls` – obrysy zdí podle materiálu
`{materiál: [polygon, …]}`
- Je to sjednocení všech zdí: rohy a T-styky jsou už čisté a všechny hrany pravoúhlé.
- Každý polygon je jedna uzavřená smyčka. Kreslí se jako uzavřená křivka a šrafa podle materiálu.
- Materiály:
  - `brick` (cihla)
  - `concrete` (beton)
  - `reinforced_concrete` (železobeton)
  - `stone` (kámen)
  - `aerated` (pórobeton)
  - `wood` (dřevo)
  - `partition` (příčka)
  - `insulation` (izolace)
  - `other` (jiné)
  - `unknown`: nešrafuje se a nejde do legendy

### `wall_items[]` – jednotlivé zdi
`{id, o, material, thickness, thickness_given, p1, p2, rect, evidence, label}`
- `o` je `"h"`, `"v"` nebo `"d"` (šikmá).
- `p1`–`p2` je osa zdi; `thickness` je tloušťka po vyrovnání podle kót.
- `thickness_given` je tloušťka ze čtení (mm), nebo `null`.
- `rect` je obdélník zdi (u šikmé `null`).
- `evidence` říká, co zeď drží na místě:
  - `"líce zdi"`, `"plná zeď"` nebo `"jeden líc"`: opora ve skenu
  - `"ai"`: jen čtení, takové místo je i v `uncertain`
- Na kreslení obrysu použijte `walls` (spojené). `wall_items` slouží k popisu, výběru a jiným kresličům.

### `diag_walls[]` – šikmé zdi
`{material, pts:[4 body]}`

### `outlines[]` – hrany obrysu zdí
Seznam úseček `[p1, p2]` (jen pro kontrolu; `walls` je obsahuje).

### `openings[]` – otvory ve zdech
`{j, kind, wall_o, rect, label, width_mm, height_mm, note, hinge?, swing?, below?, frame_mm?}`
- `kind`: `window`, `door` nebo `opening`.
- `rect` je výřez ve zdi (přes celou tloušťku).
- `wall_o` je orientace zdi.
- `hinge`/`swing` jsou body pantu a konce křídla dveří (jen když jsou přečtené).
- Kreslí se jako bloky OKNO/DVERE s atributy `label`, `width_mm`, `height_mm`.
- `note` je poznámka ze čtení (např. „pod čarou 1750(850)“).
- Fakta odvozená jen z přečteného (zápis 39, `reconstruct.opening_output_facts`): `below` = údaj pod kótovací čarou u okna doslova; `frame_mm` = zárubeň dveří (stavební otvor − šířka z popisu)/2, jen když vyjde 25–60 mm. Bez přečteného údaje se nic nedoplňuje.

### `dims[]` – kóty
`{type, angle, p1, p2, base, text, value, measured, used, conflict?, override?}`
- `type`: `"linear"` (`angle` 0 = vodorovná, 90 = svislá) nebo `"aligned"`.
- `p1`, `p2` jsou definiční body na kótovací čáře; `base` je bod kótovací čáry.
- `text` je text kóty, jak je napsaný; `value` je číslo v mm.
- `measured` je skutečná délka `p1`–`p2` v mm. Od zápisu 28 je geometrie dorovnaná **přesně** na zapsané kóty v celých mm, takže `measured == value` u každé kóty bez rozporu.
- `conflict: true` znamená, že kóta odporuje ostatním kótám (smyčka kót s jiným součtem). Ve výkrese má délku podle ostatních kót, je v `uncertain` (druh `dim_conflict`) a ve `warnings` se značkou pro hladinu KONTROLA. Kreslit ji s textem z papíru (`text`).
- `used: false` znamená, že kóta byla v rozporu a nebyla použita k vyrovnání.
- `override` je případný text ručně zadaný uživatelem.
- `below` (zápis 39) = druhý řádek textu kóty pod čarou (výška(parapet) otvoru, jak je na papíře); kreslí se jako `<>\X` + `below`.
- Kreslit jako asociativní kótu (DIMENSION) ve stylu KOTY s textem `text`. Pozor na `drawing.dimension_unit`: když jsou kóty v cm, faktor délek je 0,1.

### `levels[]` – výškové kóty
`{text, value_m, p}`, kreslí se značkou (trojúhelník + text).

## Popis a značky
- **`texts[]`:** `{text, p, h, rot, category, confidence}`
  - `h` je výška textu v mm stavby (3,5 mm × `scale_den`); `rot` je ve stupních.
  - `category`: `label`, `room`, `note`, `correction` …
  - `confidence`: `high`, `medium`, `low`. Nízká jistota je i v `uncertain`.
- **`marks[]`:** značky (panely F1, ST1, DOB …) `{text, frame, p, leader, h}`
  - `frame`: `circle`, `rect` nebo `none`.
  - `leader` je `[x, y]` konce odkazové čáry, nebo `null`.
- **`notes[]`:** poznámky `{text, p, h}`.
- **`rooms[]`:** místnosti `{number, name, p, area_written, area_model, …}`.
- **`hatches[]`:** šrafované plochy mimo zdi `{pattern, poly, angle, spacing, note}`
  - `pattern`: materiál jako u zdí, `other` znamená křížové šrafování.
  - `spacing` je rozteč v mm stavby.
- **`insulation[]`:** izolace `{poly, …}`.
- **`lines[]`:** význačné čáry `{kind, p1, p2}`
  - `outline`: hrana v pohledu
  - `slab_diagonal`: úhlopříčka panelu
  - `penetration_cross`: kříž prostupu
  - `hidden`: skrytá hrana
  - `above`: hrana nad řezem
- **`symbols[]`:** symboly `{kind, label, box}` (`penetration`, `column` …).
- **`stairs[]`:** schodiště.

## `popis` – informace o výkresu (zápis 39)
Doplní se při exportu modelu (`api._popis`, `model.popis`). Je to jediný zdroj informací o konkrétním výkresu pro kreslení jinde (AutoCAD přes MCP). Export k němu přidá čitelný `<nazev>_README.md` (`model.readme`), který je jen výpisem – upravuje se model.
- `zdroj`: `druh` (zdroj skenu), `datum`, `list_mm`, `dpi`, `format`, `verze_formatu`.
- `styl`: `nazev` (`predloha` = kreslit jen přečtené; jinak styl kanceláře) a volby výstupu, např. `pricky_srafa: false` (příčky bez šrafy v DXF i v AutoCADu).
- `necteno`: co čtení zatím nezachytí (rám okna, práh, dělená značka dveří, překlady, tvar výškové kóty, obklad …) – kreslič to **nesmí dokreslit podle zvyklostí**.
- `nejista`: `{co, duvod, p (mm), potvrzeno}`.
- `kontroly`: souhrn `stats` (zdi, otvory, kóty použité a v rozporu, plochy).
- `znalosti`: témata znalostí MCP serveru, která má agent přečíst (`autocad/znalosti/`), např. `["postup"]`. Obecné znalosti se do modelu nekopírují.

## Nejistota a kontrola

### `uncertain[]` – nejistá místa k potvrzení
`{key, kind, text, x, y, level, confirmed}`
- Před exportem je musí uživatel potvrdit nebo opravit.
- `key` je stabilní (např. `meritko`, `zed:3:tloustka`, `rozpor:…`, `rozpor_mekky:v:…`). Potvrzené klíče se ukládají ve čtení jako seznam `ai.confirmed`.
- `kind`:
  - `scale`: měřítko
  - `dim`: nečitelná nebo nejistá kóta
  - `dim_conflict`: rozpor kót, tvrdý i měkký
  - `wall`: zeď bez opory ve skenu, šikmá, bez tloušťky nebo bez kóty; co přesně, říká přípona `key`
  - `unreadable`: nečitelná oblast
  - `text`: nejistý text
  - `room`: plocha nesedí
  - `unexplained`: nevysvětlené čáry
  - `ai`: varování ze čtení
- `level`: `warn` (nutno potvrdit) nebo `info`.
- `x`/`y` jsou v pixelech listu.

Ostatní položky:
- **`unreadable[]`:** nečitelné oblasti `{box, what, note}`; `box` je v mm stavby.
- **`warnings[]`:** všechna upozornění `{level, text, x, y, kind}` (do protokolu).
- **`stats`:** souhrnná čísla (`walls`, `walls_with_evidence`, `openings`, `dims`, `dims_used`, `dims_conflict`, `axes`, `uncertain`, …).

## Podklad (sken) – volitelné
Tyto položky nejsou součástí výkresu. Nikdy se netisknou, slouží jen pro vypnuté hladiny PODKLAD a SKEN.
- **`mm_per_px`, `dpi`:** převod skenu.
- **`px_affine`:** `{x0, kx, y0, ky}`, vztah X = x0 + kx·px, Y = y0 + ky·py.
  - Sken (obrázek listu `sheet.px`) se vloží s levým dolním rohem v `[x0 + kx·0, y0 + ky·H]`.
  - Velikost pixelu je `kx` × `|ky|`.
- **`podklad[]`:** úsečky obtažené ze skenu `[p1, p2]`, do vypnuté hladiny PODKLAD.
- **`unexplained[]`:** čáry skenu, které čtení nevysvětlilo.

`dumps(model, underlay=False)` položky `podklad` a `unexplained` vynechá. U IMG_3255 tím soubor klesne ze 75 kB na 35 kB.

## Pravidla pro kresliče
1. Kreslit **jen** z modelu. Nic nedohledávat ve skenu a neobtahovat.
2. Tisknou se hladiny výkresu:
   - ZDIVO_*, šrafy, OKNA, DVERE, KOTY, KOTY_VYSKOVE, TEXT
   - OSY (CENTER), OSY_ZNACKY, OZNACENI, HRANY_*, OTVORY_PROSTUPY, LEGENDA

   Netisknou se KONTROLA, PODKLAD a SKEN (PODKLAD a SKEN jsou navíc vypnuté). Hladiny a barvy jsou v `dxfout.LAYERS`.
3. Rozvržení se volí jako nejmenší ISO list na šířku s okrajem 10 mm; výřez je v měřítku 1:`scale_den`.
4. Když `uncertain` obsahuje nepotvrzené položky s `level = "warn"`, výkres není hotový. Kreslič je vyznačí v hladině KONTROLA.

## Změny formátu
Přidání nového nepovinného klíče verzi nemění. Změna významu nebo tvaru existujícího klíče zvyšuje `VERSION` v `model.py` a mění tento popis. Doladění formátu se domlouvá přes hlavní session.

> Pro kreslení přímo v AutoCADu (DWG) se tento model převede na formát `vykresy-acad` – viz [`model-acad.md`](model-acad.md) a `autocad/vykresy_acad/z_appky.py`.
