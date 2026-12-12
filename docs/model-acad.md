# Model výkresu pro AutoCAD (`vykresy-acad`, verze 1)

Model je **čisté porozumění výkresu**, ne obtažená kresba. Říká, *co* na výkresu je (osy, zdi, otvory, kóty, místnosti, texty, nejistá místa) se skutečnými rozměry z kót. Z modelu kreslí:
- AutoCAD sám svými příkazy, a vznikne nativní DWG (`autocad/`, zápis 26),
- případně `dxfout.py` v telefonu (DXF bez AutoCADu).

Návrh vznikl v session `autocad-mcp`. S výstupem `reconstruct.py` z `ciste-prekresleni` se sladí přes hlavní session (viz *Napojení na appku*).

## Zásady
- Jednotky jsou **mm ve skutečnosti** (model 1:1). Osa **y vede nahoru** (jako v AutoCADu). Počátek je libovolný, doporučeně levý dolní roh stavby.
- Rozměry se berou **z kót**, ne z kresby. Kde kóta chybí, jde o odhad a prvek dostane `"nejiste": true`.
- **Nic nepřidávat**: do modelu patří jen to, co je na papíře. Co nejde přečíst, patří do `nejista`.
- Texty se píšou **česky s diakritikou** v UTF-8. Generátor je do AutoCADu předá jako `\U+XXXX`.
- Úhly jsou ve stupních proti směru hodinových ručiček, 0° vede doprava.

## Struktura
```json
{
  "format": "vykresy-acad", "verze": 1,
  "nazev": "Půdorys 1.NP", "druh": "pudorys", "meritko": 100,
  "list": {"format": "A3"},   // volitelně "okno": [x0,y0,x1,y1] mm papíru a "stred": [x,y] modelu ve středu výřezu
  "razitko": {"akce": "...", "vykres": "...", "datum": "...", "cislo": "...", "zdroj": "..."},
  "osy": [], "zdi": [], "otvory": [], "koty": [], "mistnosti": [],
  "texty": [], "cary": [], "schodiste": [], "srafy": [], "nejista": []
}
```

### `zdi[]`: zeď jako osa a tloušťka
| klíč | typ | význam |
|---|---|---|
| `id` | text | identifikátor (na něj se odkazují otvory), např. `"Z1"` |
| `osa` | `[[x,y],[x,y]]` | **střednice** zdi od průsečíku os po průsečík os (rohy se dotáhnou samy) |
| `tloustka` | mm | tloušťka zdi z kót, např. 450, 300, 150 |
| `material` | text | `cihla`, `tvarnice`, `kamen`, `beton`, `zelezobeton`, `drevo`, `izolace`, `nezname` |
| `nosna` | bool | nosná zeď (`ZDIVO_NOSNE` 0,70) / příčka (`ZDIVO_PRICKY` 0,35). Výchozí: tloušťka ≥ 250 |
| `presah` | `[a,b]` | volitelně: o kolik zeď přesahuje konce osy (výchozí tloušťka/2 na obou koncích; volný konec zdi = `0`) |
| `vzor` | `[[vzor, měřítko, úhel], ...]` | volitelně: vlastní šrafa zdi (měřítko na 1 mm papíru), `[]` = bez šrafy (příčky v půdorysu); zdi se stejným vzorem tvoří jednu skupinu (zápis 37) |
| `nejiste`, `poznamka` | | nejistá zeď → značka v hladině `KONTROLA` |

AutoCAD zdi sjednotí: nejdřív nosné, příčky se k nim napojí (odečtou se). Pak vyřízne otvory. Každá skupina (nosné/příčky × materiál) dá uzavřené polylinie obrysu a asociativní šrafu.

### `otvory[]`: okna a dveře vztažené ke zdi
| klíč | typ | význam |
|---|---|---|
| `id` | text | např. `"O1"`, `"D1"` |
| `druh` | text | `okno`, `dvere`, `dvere_dvojite`, `otvor` (prázdný otvor bez výplně) |
| `zed` | id | zeď, ve které otvor je |
| `od` | mm | vzdálenost od začátku osy zdi (`osa[0]`) k bližšímu ostění |
| `sirka` | mm | šířka otvoru (stavební) |
| `vyska`, `parapet` | mm | z popisu `120/150`, parapet, když je uveden |
| `popis` | text | popis z výkresu, např. `"120/150"`, `"80/197 L"` |
| `pant` | `od`/`do` | dveře: pant u ostění blíž začátku (`od`) nebo konci (`do`) osy |
| `strana` | `vlevo`/`vpravo` | dveře: na kterou stranu od osy (ve směru `osa[0]→osa[1]`) se křídlo otevírá |
| `popis_strana` | `vlevo`/`vpravo` | volitelně: kam dát popis (výchozí: okno ven z domu, dveře na stranu proti otevírání) |
| `ram` | `{"sirka": 50, "posun": -50, "pricka": 100}` | okno: rám v půdorysu (šířka, posun středu od osy zdi, + ven, příčky od ostění); blok `OKNO_…_R…` (zápis 37) |
| `zarubne` | mm | dveře: zárubeň u obou ostění, křídlo = šířka − 2 × zárubeň (otvor 800, křídlo 700) |

### `koty[]`: řetězce kót
| klíč | typ | význam |
|---|---|---|
| `smer` | `h`/`v`/`sikma` | vodorovný / svislý / šikmý řetězec |
| `body` | `[[x,y],...]` | počátky pomocných čar **na kresbě** (roh zdi, ostění, osa), v pořadí řetězce |
| `cara` | mm | poloha kótovací čáry: `y` (h), `x` (v), odsazení (sikma) |
| `texty` | `[text\|null,...]` | volitelně: text na papíře, když se liší od skutečného rozměru (jinak AutoCAD píše změřenou hodnotu) |
| `nejiste`, `poznamka` | | |

Počátek pomocné čáry se hledá mezi nakreslenými vrcholy se **stejnou** souřadnicí podél kóty (do 0,01 mm); vrchol do 3 mm vedle jen určí, kam vede pomocná čára. Kóta tak vždy měří přesně souřadnice z modelu (zápis 28). Leží-li bod na rohu kresby (vrchol obrysu zdi), AutoCAD kótu na roh **naváže** (asociativní kóta, `DIMASSOC 2`). Když se zeď protáhne, kóta se přepočítá.

### `mistnosti[]`
`{"cislo": "101", "nazev": "Obývací pokoj", "plocha": 27.47, "podlaha": "parkety", "p": [x,y]}`: blok `MISTNOST` s atributy. `p` je střed popisu, plocha je v m², tak jak je na výkresu.

### `osy[]`
`{"oznaceni": "A", "p1": [x,y], "p2": [x,y], "znacka": "p1|p2|obe"}`: čára `OSY` (čerchovaná) a blok `OSA` (kroužek s písmenem) na zvoleném konci.

### `texty[]`, `cary[]`, `schodiste[]`, `srafy[]`, `nejista[]`
- `texty`: `{"text", "p": [x,y], "vyska": 2.5 (mm na papíře), "rot": 0, "vrstva": "TEXT"}`. Značky prvků mají `"vrstva": "OZNACENI"`, volitelně `"ramecek": "kruh|obdelnik"` a `"odkaz": [x,y]` (konec odkazové čáry). `"pevne": true` = popisek se při rozmisťování nepřesouvá, `"zarovnani": "vlevo"` = `p` je levý konec účaří (tabulky, legenda).
- `vyskove`: `{"text": "+5,600", "p": [x,y]}` – výšková kóta: trojúhelník s hrotem v `p`, čárka a text (hladina `KOTY_VYSKOVE`).

**Rozmístění popisků (zápis 28):** generátor před kreslením rozmístí značky, výškové kóty a texty krátkých kót tak, aby se nepřekrývaly (`py/vykresy/popisky.py`, stejný algoritmus jako v `dxfout.py`). Posunutý popisek dostane odkazovou čáru ke svému místu, text kóty se posune příkazem `DIMTEDIT`. Pevné jsou texty dlouhých kót, bubliny os, místnosti, popisy otvorů a obyčejné texty.
- `cary`: `{"druh": "hrana_skryta|hrana_nad|pohled|izolace_tepelna|izolace_hydro|schody|ostatni", "body": [[x,y],...], "uzavrena": false}`; druhy `preklad`, `zarizeni`, `obklad` jdou do hladin `PREKLADY`, `ZARIZENI`, `OBKLAD`; volitelně `"vrstva"` (jen standardní hladiny) přebije druh
- `schodiste`: `{"cary": [[[x,y],[x,y]], ...], "sipka": [[x,y],...], "popis": "17×170/280", "p": [x,y]}`
- `srafy`: `{"material": "beton", "obrys": [[x,y],...]}`: plochy mimo zdi (podlahy v řezu, základy)
- `nejista`: `{"p": [x,y]}` nebo `{"box": [x0,y0,x1,y1]}`, `"co"`, `"poznamka"`: rámeček a text v netisknuté hladině `KONTROLA`

## `popis` – informace o výkresu (zápis 39)
Volitelný blok převzatý z modelu appky (`docs/model-vykresu.md`): zdroj, styl (`pricky_srafa: false` → příčky `vzor: []`), co se nečetlo (`necteno`), nejistá místa, kontroly a seznam témat `znalosti`. Generátor ho jen nese ve `x.vk.json`; agent ho čte **před kreslením** a nedokresluje nic z `necteno`.

## id prvků a model vedle výkresu (MCP server, zápis 35)
Každý prvek (`zdi`, `otvory`, `koty`, `osy`, `mistnosti`, `texty`, `cary`, `srafy`, `schodiste`, `vyskove`, `nejista`) má `id`. Chybějící id doplní generátor (`K1`, `M2`, `OS1` …). MCP server ukládá model vedle výkresu jako `x.vk.json`. Entity v DWG nesou v XDATA aplikace `VYKRESY` skupinu a id:
- `STAVBA`: sjednocené zdi (id `ZDI`), otvory (id otvoru), řetězce kót (id kóty),
- `PRVEK`: osy, texty, místnosti, šrafy ploch, čáry …,
- `LIST`: razítko.

## Co z modelu udělá AutoCAD (`autocad/`)
| prvek | objekt v DWG | hladina |
|---|---|---|
| zdi | uzavřené `LWPOLYLINE` (sjednocené, otvory vyříznuté) + **asociativní** `HATCH` | `ZDIVO_NOSNE` / `ZDIVO_PRICKY`, `SRAFA_<materiál>` |
| okno | blok `OKNO_<šířka>x<tloušťka>` (líce + sklo), atributy OZNACENI, SIRKA, VYSKA, PARAPET | `OKNA` |
| dveře | blok `DVERE_<šířka>` (křídlo + oblouk), zrcadlení podle pantu a strany, atributy | `DVERE` |
| kóty | `DIMLINEAR` + `DIMCONTINUE`, styl `KOTY` (ARCHTICK, text 2,5 mm, DIMSCALE = měřítko), asociativní | `KOTY` |
| místnosti | blok `MISTNOST` s atributy | `MISTNOSTI` |
| osy | čára CENTER + blok `OSA` | `OSY`, `OSY_ZNACKY` |
| list | rozvržení `A3 1-100`, zamčený výřez 1:S, DWG To PDF, monochrome.ctb, rámeček a razítko | `VYREZY` (netiskne se), `RAZITKO` |

## Napojení na appku
`reconstruct.py` dnes vrací zdi jako obrysové smyčky (`walls[mat]` loops) a `outlines`. Pro model je potřeba **osa a tloušťka** každé zdi: to je přesně to, co AI čte (`walls[]` s `x1..y2`, `thickness_mm`) a co `snap_walls` zpřesní. Převod:
- `walls[i]` po `snap_walls`: `osa` = střednice v mm (přes `X()`, `Y()`, y otočit nahoru), `tloustka` = `thickness_mm` z kót, `material` přes `MAT_ALIAS` v `autocad/vykresy_acad/generator.py`
- `op_geom`: `zed` = index zdi, `od` = vzdálenost ostění od začátku osy, `sirka` = délka otvoru
- `dims` (h/v): `body` = body řetězce, `cara` = `line`
- `rooms`, `texts`, `stairs`, `unreadable`: přímo (`unreadable` → `nejista`)
