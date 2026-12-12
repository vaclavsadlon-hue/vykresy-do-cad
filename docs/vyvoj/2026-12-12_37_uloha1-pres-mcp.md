# 37 – Úloha č. 1 (PDF) → DWG přes MCP server

**Cíl:** z vektorového PDF `ULOHA1..pdf` (školní půdorys A3 1:50, 124 PSI1) postavit model v AutoCADu nástroji serveru `vykresy-autocad`.

## Postup
- PDF přečteno jako obrázek; detaily (koupelna, chodba, dveře D3) z výřezů vyrenderovaných PyMuPDF do scratchpadu (balík jen dočasně, ne do projektu).
- Souřadnice: x = 0 levé ostění okna O1, y = 0 vnější líc dolní zdi, vnější pravý líc x = 10000, horní y = 7500. Vlevo je výkres utržený (zlom), obvodové zdi tam končí volným čelem v x = −305 (10055 + 250 − 10000).
- Model ručně jako `vykresy-acad` (`Dokumenty\Vykresy\uloha1_model.json`): 3 obvodové zdi 500, příčky 140 a 5× 115, okna O1–O5, dveře D1–D3, 17 řetězců kót, 4 místnosti, výškové kóty, značky překladů P1–P4, legenda a tabulky jako texty, zlomová čára a vana.
- `nakresli_dwg` bez okna → `tisk_pdf` → kontrola obrázkem. První verze: legenda přetékala list, popisy 1.8 a 1.9 přes kóty → posunuto, překresleno, otevřeno v běžícím AutoCADu (`otevri_v_autocadu`).

## Výsledek
- `Dokumenty\Vykresy\uloha1.dwg` (+ `uloha1.vk.json`, `uloha1.pdf`).
- AUDIT 0 chyb; kontrola_kot: 47 kót, všechny měří přesně hodnotu z PDF, 46 asociativních (neasociativní jen 7000 mezi osami obvodových zdí – osa není roh kresby).

## Nejistá místa (v hladině KONTROLA)
- Spodní řetězec 9920 začíná na PDF o 80 mm vpravo proti hornímu 10000 → spodní okna posunutá o 80 mm, jak je nakresleno.
- Dveře D3 v příčce 140: otvor 900 od líce +250 odměřen z kresby (popis 800/1970).
- Plochy místností převzaty z tabulky (1.9 = 71,06 m² neodpovídá kresbě – chyba zadání, nic se nepočítá).

## Pro budoucí práci
- Tabulky (místností, překladů) jsou jen řádky textu; model nemá prvek „tabulka“ – kandidát na rozšíření generátoru (AutoCAD TABLE).
- Texty se v modelu umisťují středem – při delších řádcích počítat s šířkou.
- Vektorové PDF by šlo číst přímo z cest (PyMuPDF `get_drawings`) místo z obrázku – přesnější souřadnice.

---

## Druhé kolo: připomínky uživatele (2026-12-12)
Připomínky: špatné šrafy; chybí čáry; výškové kóty špatně; chybí prahy a značky dveří (D1/P); chybí rámy oken; okenní kóty nejsou jako v předloze; chybí skříně v 1.7, překlady (osy i značení) u oken a dveří, zařizovací předměty a obklad v 1.8.

### Postup
- Předloha je vektorové PDF z AutoCADu. Z cest PDF (PyMuPDF, jen ve scratchpadu) se dal přečíst každý prvek. Převod pt → mm: 1 pt = 17,638 mm (1:50), počátek x = 0 v levém ostění O1, y = 0 na vnějším líci dolní zdi.
- Kóty se z PDF poskládaly automaticky: značky ARCHTICK (úsečky 100 × 100 mm) na kótovacích čarách → řetězce, texty pod čarou → druhý řádek (`<>\X2280`). Skript `autocad/priklady/uloha1_z_pdf/koty.py`.
- Zjištěno z vektorů: příčky 115 a 140 nejsou v půdorysu šrafované (vzor mají jen v legendě), obvodové zdivo má souvislé čáry 45° a k nim čárkované pod 135°. Okno má rám 50 mm se středem 50 mm od osy zdi dovnitř a příčky 100 mm od ostění. Dveře mají zárubeň 50 mm (otvor 800, křídlo 700, D3 900/800). Překlady KP 7 jsou pásy po 70 mm s uložením 125/250 mm a se symbolem v otvoru. P4 je ohraničený čarami 225 mm za ostěním.
- Slepá ulička: rozpoznat podrobnou kresbu obecným pravidlem (tloušťka čáry, poloha) nešlo, protože kóty, šrafy a zařizovací předměty mají stejnou tloušťku 0,36. Proto výběr podle indexů cest (AutoCAD je exportuje po entitách).

### Změny v generátoru (obecné, zdokumentované v `docs/model-acad.md`)
- `zdi[].vzor`: vlastní šrafa, `[]` = bez šrafy.
- `otvory[].ram` (okno s rámem, nový LISP blok `vk:blok-okno-ram`), `otvory[].zarubne` (křídlo užší o 2× zárubeň).
- `cary[].vrstva` a druhy `preklad`, `zarizeni`, `obklad` → nové hladiny `PREKLADY`, `ZARIZENI`, `OBKLAD`.
- `texty[].pevne` (nepřesouvat), `texty[].zarovnani: "vlevo"`.
- `list.okno` + `list.stred`: výřez listu jako na předloze.

### Výsledek
- `Dokumenty\Vykresy\uloha1_v2.dwg` (+ `uloha1_v2_model.json`, `uloha1_v2.vk.json`, `uloha1_v2.pdf`). Kreslila se přes `autocad/nakresli.py`, protože běžící MCP server měl načtený starý generátor. Otevřeno v AutoCADu přes MCP (`otevri_v_autocadu`).
- AUDIT 0 chyb; `kontrola_kot`: 67 kót, všechny měří přesně, 66 asociativních (7000 mezi osami nejde navázat). 6 asociativních šraf. Hladiny: PREKLADY 104, DVERE 45, ZARIZENI 30, OBKLAD 7, KOTY_VYSKOVE 28, OZNACENI 56 entit.
- `tests/test_autocad_mcp.py`: 31/31.

### Omezení a příprava
- 20 krátkých kót (115/140/150/250/500) má text skrytý (`" "`) a pevný text s odkazovou čarou z předlohy. Při úpravě zdi se tento text nepřepočítá (kóta sama ano).
- Razítko je razítko generátoru (předloha má vlastní razítko se znakem školy, to se nepřebíralo).
- Výšková kóta s odkazovou šipkou je zatím jen převzatá kresba. Kandidát na nový prvek modelu (`vyskove` se stylem „odkaz“). Stejně tak značka dveří D1/P (dělený kroužek) a překlad jako prvek (`preklady[]`), aby je uměla i appka.
- MCP server je potřeba restartovat, aby používal nový generátor.

## Znalosti pro MCP (na přání uživatele)
- Všechna zjištění uložena do `autocad/znalosti/`: `postup.md`, `konvence-pudorysu.md` (kontrolní seznam půdorysu: šrafy, okna s rámem, překlady, dveře se zárubní, prahem a značkou D1/P, kóty s druhým řádkem a vyvedenými texty, výškové kóty se šipkou, zařízení, obklad, list), `vektorove-pdf.md`, `chyby.md`, `uloha1.md`, přehled v `README.md`.
- MCP server má nový nástroj `znalosti` (bez tématu = seznam, `tema` = text souboru; jen soubory ze složky, žádné cesty). V instrukcích serveru je teď postup „znalosti a popis_modelu → kreslení“.
- Pomocné skripty pro čtení PDF (`prehled.py`, `slova.py`, `koty.py`, `stavba.py`) jsou v `autocad/priklady/uloha1_z_pdf/`.
- `tests/test_autocad_mcp.py`: +3 kontroly (seznam, text, odmítnutí `../`), vše prošlo.
- Nástroj bude vidět po restartu MCP serveru.
