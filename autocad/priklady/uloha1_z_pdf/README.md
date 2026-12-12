# Příklad: Úloha č. 1 (124 PSI1, 1:50, A3)

- Předloha: vektorové PDF (studentská úloha), přízemí domu 10 × 7,5 m z Porotherm 50, příčky 115/140, místnosti 1.6 ložnice, 1.7 šatna, 1.8 koupelna, 1.9 obývací pokoj; okna O1–O5, dveře D1–D3, překlady P1–P4.
- Výsledek (mimo repozitář, ve složce výkresů uživatele): `uloha1_v2.dwg` (+ `_model.json`, `.vk.json`, `.pdf`). AUDIT 0, 67 kót (66 asociativních, 7000 mezi osami ne), 6 šraf; hladiny PREKLADY 104, DVERE 45, ZARIZENI 30, OBKLAD 7, KOTY_VYSKOVE 28, OZNACENI 56 entit.
- Sestavení: `python -I stavba.py <složka s PyMuPDF> <předloha.pdf> <koty.json> <model.json>`; `koty.json` dá `koty.py`, pomůcky `prehled.py` (cesty podle indexu) a `slova.py` (texty s polohou). Indexy cest platí jen pro tuto předlohu.
- Obecné poznatky z této úlohy jsou ve znalostech serveru: `konvence-pudorysu`, `vektorove-pdf`, `chyby`.
- Souřadnice: x = 0 levé ostění O1, y = 0 vnější líc dolní zdi; vnější líce x 10000, y 7500; zlom vlevo x −305. `K = 7500/(650.96−225.74)` mm/pt.
- Zjištění z předlohy: spodní řetězec začíná o 80 mm vpravo proti hornímu (okna dole posunutá); plocha 1.9 v tabulce (71,06 m²) neodpovídá kresbě – převzato tak, jak je; D3 otvor 900 / křídlo 800.
- Výřez listu: `"list": {"format": "A3", "okno": [20,5,415,292], "stred": [9200,3050]}`.
- Zápis: `docs/vyvoj/2026-12-12_37_uloha1-pres-mcp.md`.
