---
verze: 2
generator: ">=0.3.0"
oblast: obecne
pro: kresleni
---
# Postup kreslení přes MCP

0. **Model z appky?** Přečti jeho blok `popis` (zdroj, styl, nejistá místa, co se nečetlo) a nedokresluj nic, co v modelu není – konvence z `konvence-pudorysu` jen když je `popis.styl` zapíná.
1. **Zjisti zdroj.** Vektorové PDF z AutoCADu (texty jdou vybrat) → čti vektory (viz `vektorove-pdf`), ne obrázek. Sken/fotka → čti obraz a rozměry ber z kót.
2. **`popis_modelu`** – formát modelu. Nové klíče (od zápisu 37): `zdi[].vzor`, `otvory[].ram`, `otvory[].zarubne`, `cary[].vrstva` + druhy `preklad/zarizeni/obklad`, `texty[].pevne`, `texty[].zarovnani`, `list.okno`, `list.stred`.
3. **Model sestav skriptem**, ne ručně, když má výkres desítky kót a stovky čar (příklad `autocad/priklady/uloha1_z_pdf/stavba.py`). Ruční model je jen pro jednoduché půdorysy.
4. **`nakresli_dwg`** s celým modelem. Nástroj **nepřepisuje** existující DWG – starý `x.dwg`, `x.vk.json`, `x.pdf`, `x.bak` nejdřív smaž (nebo nový název, např. `_v2`).
5. **Kontroly** – vždy a s čísly:
   - `kontrola_dwg` / výstup `--kontrola`: AUDIT 0 chyb, počty kót (asociativní), šraf, entit v hladinách, bloky.
   - `kontrola_kot`: každá kóta `meri == model`. Potřebuje vedle DWG soubor `x.vk.json` (vznikne s `nakresli_dwg`; při kreslení přes CLI ho dopiš `generator.doplnit_id(model)` + uložit).
   - `tisk_pdf` a PDF **vykresli do obrázku a porovnej s předlohou** (výřez listu, ořezané tabulky, razítko přes kóty, překrývající se texty).
6. **`otevri_v_autocadu`** – otevře hotový DWG v běžícím AutoCADu (uživatel neovládá dialog Otevřít za tebe).
7. Zapiš nové obecné poznatky do `autocad/znalosti/` (zvyklosti jedné kanceláře do místní složky znalostí) a vývojový zápis do `docs/vyvoj/`.

## Pozor
- **Běžící MCP server má načtený generátor z doby svého startu.** Po změně `vykresy_acad/*.py` nebo `lisp/*.lsp` je nutné server restartovat (nová session Claude Code). Do té doby kresli stejným jádrem z příkazové řádky:
  `PYTHONUTF8=1 python autocad/nakresli.py model.json Dokumenty/Vykresy/x.dwg --kontrola`
- Výstup jen do povolených složek (výchozí `Dokumenty\Vykresy`, další v `VYKRESY_MCP_SLOZKY`).
- Hláška LISP „Funkce zrušena“ ve výstupu kreslení je známá a neškodná, rozhoduje `ok` a AUDIT.
- Uživatel chce výkres **stejný jako předloha** – nejen správné rozměry, ale i umístění kót, odkazů, textů a značek. Před odevzdáním projdi předlohu prvek po prvku (seznam v `konvence-pudorysu`).
