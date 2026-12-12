# 34 – Model výkresu (JSON) v Exportu appky

Datum: 2026-12-12 · větev `claude/vigorous-varahamihira-c54b72` · vedlejší session. Sdílené soubory (README, ROZHODNUTI, DALSI_PRACE) jsem neupravoval, sloučí je hlavní session.

## Cíl
Projektant z telefonu se nemohl dostat k DWG: AutoCAD kreslí z modelu výkresu (JSON), ale appka ho nenabízela. Přidat stažení modelu a jeho přibalení do ZIP; opravit podtitulek tlačítka Sdílet.

## Zjištění (kontrola před úpravou)
- `js/worker.js` pustí jakýkoli příkaz z `api.COMMANDS`, i `model_json`. Čekání na ezdxf se týká jen `export`, `export_package`, `check_dxf`; model ezdxf nepotřebuje. `model.py` je v `PY_FILES` i v `sw.js`.
- `autocad/vykresy_acad` soubor přijme: `generator.py` (řádek ~206) pozná `"format": "vykresy-model"` a převede ho přes `z_appky.convert`. Ověřeno na souboru z appky (viz níže).
- Podtitulek: regulární výraz v `renderSize()` neznal `.scr`, a tak `_sken_pripojit.scr` skončil jako druhé „DXF“.

## Řešení
- `py/vykresy/api.py`, `c_export_package`: model (`c_model_json()`, bez podkladu ze skenu) se přidá jako role `model`, soubor `<název>_model.json`. Je ve výstupu (ke stažení) a v ZIP. **Mezi samostatné přílohy e-mailu (`share`) nepatří** a nezapočítává se do rozhodování o automatickém ZIPu.
  - Volal jsem model přes `export_package` místo samostatného příkazu `model_json` ze JS: jeden zdroj, žádné další volání jádra, ZIP ho dostane sám. Příkaz `model_json` zůstává pro jiné použití.
- `index.html`: tlačítko „Stáhnout model pro AutoCAD (JSON)“ (`btnDlModel`).
- `js/app.js`: `lastExport.model`, povolení tlačítka s ostatními, `dl('model')`; nová funkce `shareLabel()` pro podtitulek (DXF / sken / skript pro sken / protokol / ZIP).
- Verze: `app.js?v=16`, `pyrt.js?v=14`, `worker.js?v=19`, `PY_VERSION 2026-12-10-model-json`, `sw.js` `v22-2026-12-10-model-json`.
- `tests/test_export_velke.py`: role `model` v souborech i v ZIPu, JSON má `format: vykresy-model`.

## Měření
- `tests/test_export_velke.py`: **8/8** (venv ze scratchpadu jiné session, opencv 4.11.0, ezdxf 1.4.5, numpy 2.2.5; předtím `tests/make_synthetic.py`).
- `?cloud=fake` v prohlížeči appky, testovací fotka a test režim čtení: tlačítko jde stáhnout (`Vykres_10_12_2026_model.json`, 24 488 B, `application/json`), ZIP obsahuje dxf, sken, scr, protokol a model. Podtitulek Sdílet: „DXF + sken + skript pro sken + protokol · 4,3 MB“. Samostatné sdílení model neobsahuje.
- Soubor z appky přes `python autocad/nakresli.py model.json --jen-lisp prog.lsp`: exit 0, bez varování, 29 246 B AutoLISP. Převod: 7 zdí, 9 otvorů, 20 kót → 6 řetězců, 5 textů, 8 nejistých míst.
- Skutečné DWG z toho samého souboru (accoreconsole): vzniklo, 56 513 B, hlavička AC1032. Přepínač `--kontrola` jsem nedokončil (příkaz jsem přerušil časovým limitem), takže AUDIT a počty asociativních kót tu nejsou změřené.
- Prohlížeč v appce pro stažení do složky Stažené nic neuložil; obsah jsem proto přijal lokálním přijímačem a porovnal velikost.

## Otevřené
- **Návod:** rámeček „Zatím omezené“ v `autocad/NAVOD_AUTOCAD.md` je jen na větvi `claude/navod-47422f` (zápis 33), tady soubor není. Po sloučení nahradit textem: model se stáhne v Exportu tlačítkem „Stáhnout model pro AutoCAD (JSON)“ nebo je v ZIPu jako `*_model.json`; pak `python autocad\nakresli.py model.json vystup.dwg --kontrola`. Také `NAVOD.md` část o exportu.
- **Potvrzená nejistá místa:** `confirmUncertain` v `js/app.js` nepřepočítá model, takže `S["model"].uncertain[].confirmed` zůstane `false`. V JSON (a v protokolu) jsou pak potvrzená místa vedená jako nepotvrzená a AutoCAD je označí jako nejistá. Ověřeno jen četbou kódu; na testovací fotce jsem nic nepotvrzoval. Návrh: předat `project.ai.confirmed` do `export_package` a označit v modelu.
- Souběh: `index.html`, `js/app.js`, `sw.js`, `js/worker.js`, `js/pyrt.js` mění i jiné sessions (první použití, výkon offline). Při slučování bude potřeba srovnat čísla verzí (`?v=`, `VERSION`).
- Mobilní prohlížeče: stažení `.json` přes `Img.download` není na telefonu zkoušené.
