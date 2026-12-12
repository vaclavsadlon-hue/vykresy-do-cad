---
verze: 1
generator: ">=0.3.0"
oblast: obecne
pro: kresleni
---
# Model z vektorového PDF (export z AutoCADu)

## Nástroje
- PyMuPDF (`pip install --target <dočasná složka mimo projekt> pymupdf`, spouštět `python -I` a `sys.path.insert`). Do projektu ani do Pyodide se nedává – jen pomůcka na PC.
- Skripty: `autocad/priklady/uloha1_z_pdf/` – `prehled.py` (cesty podle indexu: tloušťka, výplň, rozsah v mm), `slova.py` (texty s polohou, otočením, výškou), `koty.py` (řetězce kót → JSON), `stavba.py` (celý model).
- Na Windows `sys.stdout.reconfigure(encoding="utf-8")` (jinak UnicodeEncodeError cp1250; `-I` ignoruje PYTHONIOENCODING).

## Souřadnice
- Najdi dvě známé čáry (líce zdí s kótou, např. 7500) → měřítko `K = mm / pt` (1:50 na A3: ≈ 17,64 mm/pt) a počátek. PDF má y dolů → `y_mm = (y0_pt − y_pt) · K`.
- Počátek zvol na význačném bodě (ostění, vnější líc), body zaokrouhli na 5 mm.

## Kóty
- AutoCAD exportuje kóty jako čáry: kótovací čára (vodorovná/svislá) + značky ARCHTICK = úsečky cca 100 × 100 mm (pozor: u svislých kót jdou opačným směrem – neomezovat znaménko dx·dy).
- Značky na jedné čáře → body řetězce; slouč řetězce na stejné čáře; text těsně nad čarou = hodnota, text pod čarou (−80 až −135 mm) = druhý řádek `<>\X…`.
- Ověř každý úsek proti textu. Falešné řetězce (odkazové čáry, hrany) vyřaď: úseky < 20 mm, řetězce s < 2 body, body bez textu.

## Kresba, kterou generátor neumí
- Zařízení, obklady, překlady, výškové kóty, prahy, značky dveří, odkazové čáry → převzít cesty z PDF jako `cary` s `vrstva`/`druh`.
- Obecné pravidlo podle tloušťky čáry **nefunguje** (kóty, šrafy i zařízení mají stejnou tloušťku 0,36). Vyber cesty **podle indexů** – AutoCAD je exportuje po entitách, souvislé skupiny indexů = jeden prvek. Indexy najdi přes `prehled.py` + rozsah v mm.
- Převzatou značku, která sedí o pár mm vedle, posuň tak, aby navazující kóty vyšly přesně.
- Texty převezmi s polohou a otočením jako `pevne` (nepřesouvat), tabulky jako vlevo zarovnané.

## Co z PDF nebrat
- Razítko školy se znakem (generátor má vlastní razítko; údaje akce/výkres/datum/autor přepiš do `razitko`).
- Šrafy (výplně) – nahradit asociativní šrafou zdi (`vzor`), ne čarami.
