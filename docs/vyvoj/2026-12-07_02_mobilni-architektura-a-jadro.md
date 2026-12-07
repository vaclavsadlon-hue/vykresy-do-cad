# 02 – Mobilní architektura a Python jádro (sken, čáry, rekonstrukce podle kót, DXF)

**Datum:** 2026-12-07 · **Stav:** jádro funkční, ladí se přesnost ([03](2026-12-07_03_presnost-jadra.md)) a appka do telefonu ([04](2026-12-07_04_mobilni-pwa.md))

## Nové požadavky uživatele
- Skenery nejsou k dispozici, výkresy jsou většinou **A3**. Skenovat se musí **telefonem** (iPhone i Android).
- Režim „panorama“: telefonem se pomalu přejíždí nad výkresem, program průběžně ukládá a hlídá rychlost pohybu.
- Appka přečte celý projekt, **upozorní, co nejde přečíst**, a připraví výstup do AutoCADu se **správným šrafováním, kótami a vším z výkresu**.

## Rozhodnutí (odsouhlasená uživatelem)
| Otázka | Volba | Proč |
|---|---|---|
| Distribuce | **PWA** (webová appka na plochu) | funguje na iPhonu i Androidu, bez App Store a bez Macu; později lze zabalit (Capacitor) |
| API klíč | **v telefonu** (nastavení appky) | jednoduché pro pár uživatelů, bez serveru |
| Výpočty | **Python v prohlížeči přes Pyodide 0.28.3** (numpy, opencv 4.11, ezdxf 1.4.5) | stejný kód se dá testovat na PC v CPythonu; ezdxf je nejlepší zapisovač DXF (HATCH, DIMENSION s bloky, audit) |
| Formát DXF | R2013 (AC1027) přes ezdxf | R12 neumí šrafy |
| Princip přesnosti | **překreslení podle kót** | papír se sráží a ruční kresba je nepřesná, závazné jsou napsané kóty |

Varianty, které jsem zvažoval a zamítl:
- Nativní appka: potřebuje Mac a vývojářské účty.
- Knihovna `@tarikjabiri/dxf`: umí HATCH a DIMENSION, ale negeneruje bloky kót.
- Hosting přes Claude Artifact: vázaný na účet claude.ai.
- OpenCV.js zvlášť pro živé sledování: zbytečně dvě knihovny OpenCV v telefonu.

## Prostředí
- AutoCAD na tomto PC **není** (jen stopa v `AppData\Local\AMD\CN\GameReport\acad.exe`). Uživatel tvrdil opak, ale nenašel jsem ho. DXF proto ověřuji přes `ezdxf` (audit + vykreslení PNG).
- Původní Python 3.14 byl smazaný (venv v PyCharm projektech je nefunkční). Nainstaloval jsem **Python 3.12.10** přes `winget install -e --id Python.Python.3.12 --source winget --scope user` (zdroj msstore selhává na certifikátu).
- Testovací venv: scratchpad session (`...\scratchpad\venv`) s ezdxf 1.4.5, opencv-python-headless 4.11.0.86, numpy 2.2.5 a matplotlib, tedy stejné verze jako v Pyodide.

## Architektura
```
telefon (PWA)                         Python v Pyodide (py/vykresy/)
  kamera / fotka  ──────────────────▶ scan.py       detect_page, rectify, Tracker, composite
  Claude (js/ai.js) ─ JSON význam ─┐  linework.py   čáry ze skenu (důkazy přesné polohy)
                                   └▶ reconstruct.py spojení AI + čar, vyrovnání podle kót
  stažení / sdílení DXF  ◀────────── dxfout.py     DXF R2013 (ezdxf)
```

## Řešení po modulech

### `scan.py` – skenování telefonem
- **Detekce listu:** světlá oblast (Otsu) i hrany (Canny), výběr nejlepšího čtyřúhelníku. Pak přesné doladění v plném rozlišení (`refine_edges_fullres`): podél každé strany se hledá subpixelový přechod papír/podklad, proloží se přímka a rohy jsou průsečíky.
  Výsledek: chyba rohů klesla z 9–14 px na **< 1 px** a srovnaná fotka sedí s pravdou na **0,02–0,03 mm papíru**.
- **Srovnání:** výstup v přesném měřítku papíru (A4–A0), DPI je tedy známé.
- **Tracker (průjezd):** každý snímek (~640 px) se lícuje ORB + RANSAC na srovnaný přehledový snímek, takže je známá poloha na listu (mm), rychlost (šířky záběru za sekundu), velikost záběru a pokrytí. Rady pro uživatele: Zpomalte / Rozmazané / Přibližte / Oddalte / Prázdný papír.
  - Ostrost: `edge_sharpness` je poměr 2. a 1. derivace v nejsilnějších hranách, zvlášť ve 4 směrech, bere se minimum. Rozmazání pohybem je totiž směrové. Původní rozptyl Laplaciánu hlásil prázdný papír jako rozmazaný.
  - Prázdný papír se rozpozná podle podílu hran (`content_amount`), neplete se se ztrátou polohy.
- **Composite:** každý ostrý snímek se lícuje přímo na přehled. Postup: ORB na měřítku reference, pak zpřesnění ECC na 2× zvětšené referenci, kontrola korelace (NCC ≥ 0,35). Skládá se výběrem pixelu s nejvyšší váhou (prolnutí od okraje × ostrost). Díky tomu nevzniká drift jako u panoramatu.
  Výsledek: 7/8 snímků použito, posun **0,04–0,12 mm papíru**, ostrost 7,6× proti přehledu.

### `linework.py` – čáry ze skenu
- Vyrovnání pozadí dilatací (jádro 6 mm papíru).
- Dvouprahová binarizace: slabé čáry tužkou se ponechají, pokud navazují na tmavé.
- Vodorovné a svislé čáry: malé rozšíření napříč (ruční čára se vlní), pak morfologické otevření „pravítkem“ 4 mm. Z komponent se proloží osa a tloušťka. Kolineární kusy se spojí přes mezery do 1 mm, ne přes otvory.
- Šikmé čáry přes HoughLinesP na zbytku (šrafy, schody). Zbytek obrazu se zachová pro rozpoznání šrafy.

### `reconstruct.py` – rekonstrukce podle kót (hlavní zdroj přesnosti)
1. Měřítko: z napsaného měřítka a DPI, ověřené kótami. Pak `refine_scale` zvlášť pro X a Y z přichycených kót, protože papír se sráží nerovnoměrně.
2. **Zdi od AI se přichytí na čáry.** Pořadí možností: plná zeď, dvojice líců (skóre zvýhodňuje šrafu mezi líci), jeden líc, kdy stranu zdi určí šrafa. Okno hledání je ±(tloušťka + tolerance).
3. Konce zdí se dotáhnou na líce kolmých zdí (stejný materiál = vzdálený líc, roh se vyplní).
4. **Otvory:** ostění z krátkých kolmých čar a z profilu inkoustu přes tloušťku zdi (`_profile_edges`). Plná příčná čára znamená ostění, prázdné místo bez šrafy znamená otvor.
5. **Kóty:** konce se přichytí na pomocné čáry. Vybírá se dvojice, jejíž vzdálenost nejlépe odpovídá **hodnotě kóty**. Body řetězce kót se sjednotí (`_unify_chains`).
6. **Mřížka a vyrovnání:** polohy líců, konců a hran otvorů se shluknou (tolerance 0,35 mm papíru). Rovnice jsou tři druhy:
   - kóty `X_j − X_i = hodnota` (σ 3 mm),
   - tloušťky zdí na typické hodnoty (σ 15 mm),
   - vazba na sken pomocí **vzdáleností sousedních bodů** (σ 0,25 mm papíru + 1 % délky), nikoli absolutních poloh.
   Řeší se metodou nejmenších čtverců. Kóta v rozporu se vyřadí (vždy ta nejhorší) a nahlásí se.
7. Převodní funkce px → mm je po částech lineární a stejně se přepočte všechno ostatní (texty, schody, symboly).
8. **Sjednocení zdí na mřížce buněk:** obrysy (hranice zeď/nic a hranice dvou materiálů), smyčky pro šrafy, výřezy otvorů.
9. **Kontrola ploch místností:** flood fill z popisu místnosti (dveře se berou jako zavřené), porovnání s napsanou plochou, hranice 3 %.
10. Nezařazené dlouhé čáry ze skenu jdou do hladiny `PODKLAD_NEZARAZENO` s upozorněním, že může chybět zeď.

### `dxfout.py` – DXF R2013
Obsah: hladiny (ZDIVO, ZDIVO_SRAFA, OKNA, DVERE, KOTY, TEXT, MISTNOSTI, MISTNOSTI_OBRYS, SCHODY, SYMBOLY, RAZITKO, KONTROLA, PODKLAD_*, SKEN), HATCH podle materiálu (cihla ANSI31, tvárnice ANSI32, beton AR-CONC, ŽB ANSI31+AR-CONC…), kótovací styl `KOTY` (ARCHTICK, text 2,5, DIMSCALE = měřítko), DIMENSION s `render()`, okna (rám + sklo), dveře (křídlo + oblouk podle bodu pantu a bodu otevírání), popisy místností, legenda materiálů, sken jako IMAGE, značky upozornění v hladině KONTROLA a `doc.audit()`.

## Testovací sada (`tests/`)
- `make_synthetic.py` vytvoří realistický ruční půdorys A3 v M 1:100 při 300 DPI: šrafované zdi 450/300/150, okna, dveře, řetězce kót v cm s horním indexem, místnosti, razítko, přehyb papíru a kávovou skvrnu přes kótu „315“. Dále simulovanou fotku 4032×3024 (perspektiva, světlo, stůl) a průjezd 36 snímky 1920×1080 (4 rozmazané pohybem, několik na prázdném papíře). Přesná geometrie je v `ground_truth.json`.
- `fake_ai.py` simuluje výstup Claude se šumem souřadnic (σ v % šířky listu). Obsahuje záměrně špatnou kótu „345“ a nečitelné místo.
- `test_scan.py`, `test_linework.py`, `test_pipeline.py [foto|pruchod|dokonaly] [sigma]`.

## Výsledky na konci této etapy
| Varianta | Líce zdí X / Y (max) | Plochy místností | Kóta 345 |
|---|---|---|---|
| dokonalý sken, σ 0,3 % | 21 / 3 mm | 4/4 do 0,5 % | odhalena |
| fotka, σ 0,3 % | 22 / 7 mm | 4/4 do 0,4 % | odhalena |
| fotka, σ 0,6 % | **313** / 9 mm | 0/4 (±6 %) | neodhalena |
| průjezd, σ 0,3 % | 25 / **143** mm | 3/4 | odhalena |

DXF ve všech variantách: audit 0 chyb, 20 skutečných kót, šrafy, oblouky dveří.

## Slepé uličky (pro příště)
- Absolutní vazba „poloha = px × k“ způsobila posun neokótované nosné zdi o 46 mm. Pokus s relativními vazbami chybu nejdřív zvětšil na 160 mm. Skutečná příčina byla jinde: nepřichycený konec kóty vytvořil falešný bod v mřížce.
- Původní tolerance hledání líců (±t/2) byla při šumu AI malá. Program pak našel jen jeden líc a druhý dopočítal na špatnou stranu.
- Ostění v příčkách 15 cm (1,5 mm na papíře) je kratší než minimální délka čáry, takže se nenajde. Proto vznikl profil přes tloušťku zdi.

## Navazující práce
Rozděleno do dvou sessions (přání uživatele „další části v podsessions“):
- [03 Přesnost jádra](2026-12-07_03_presnost-jadra.md): robustnost pro σ 0,6 %, chyba Y u průjezdu, dveře v příčkách, vzhled DXF.
- [04 Mobilní PWA](2026-12-07_04_mobilni-pwa.md): appka do telefonu, kamera, most k Pyodide, čtení Claudem, export.
