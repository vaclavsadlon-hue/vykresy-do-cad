# AutoCAD kreslí výkres sám → DWG

Appka přečte ruční výkres a vytvoří **model výkresu**: osy, zdi s tloušťkou, okna, dveře, kóty, místnosti, texty a nejistá místa. Tady ho **AutoCAD nakreslí svými vlastními příkazy**, stejně jako by to udělal projektant, a sám uloží DWG.

Výsledek jsou nativní objekty:
- zdi jako uzavřené polylinie s **asociativní šrafou**, nosné zdi 0,70, příčky 0,35,
- okna a dveře jako **bloky** s atributy (OZNACENI, SIRKA, VYSKA, PARAPET),
- **asociativní kóty** stylem KOTY: po protažení zdi se samy přepočítají,
- popisy místností jako blok, osy čerchovaně s kroužkem,
- rozvržení **A3 1:100** se zamčeným výřezem a nastavením tisku (DWG To PDF, monochrome.ctb) a razítko,
- hladiny podle `docs/pravidla-vykresu.md` s českými popisy. Pomocné hladiny (`KONTROLA`, `VYREZY`) se netisknou.

Nic se neinstaluje. Stačí AutoCAD 2027 na tomto PC (`C:\terezka\AutoCAD 2027`, jinou cestu nastaví proměnná `VYKRESY_ACAD_DIR`) a Python 3.12 bez dalších balíčků.

## 1. Nakreslit DWG bez otevírání AutoCADu (doporučeno)
V PowerShellu ve složce projektu:
```powershell
python autocad\nakresli.py autocad\priklady\synteticky_model.json C:\Users\Sadli\Desktop\pudorys.dwg --kontrola
```
- Trvá asi 4 s. AutoCAD běží na pozadí (`accoreconsole.exe`) a nezobrazí žádné okno ani dialog.
- Vstupem může být model pro AutoCAD (`"format": "vykresy-acad"`, viz [`docs/model-vykresu.md`](../docs/model-vykresu.md)) i **model přímo z appky** (`"format": "vykresy-model"` z `reconstruct.py`). Ten se převede sám.
- `--kontrola` DWG znovu otevře a vypíše, z čeho se skládá: hladiny, bloky, kolik kót a šraf je asociativních, výsledek AUDIT.

Pak DWG otevřít v AutoCADu dvojklikem a pracovat dál.

Náhled tisku do PDF nebo PNG (z rozvržení, podle uloženého nastavení stránky):
```powershell
python -c "import sys; sys.path.insert(0,'autocad'); from vykresy_acad import kontrola; print(kontrola.plot_pdf(r'C:\Users\Sadli\Desktop\pudorys.dwg', r'C:\Users\Sadli\Desktop\pudorys.pdf'))"
```

## 2. Claude kreslí v AutoCADu přes MCP server
MCP server je jeden soubor v čistém Pythonu (`autocad/mcp_server.py`), bez SDK a bez instalace. Zaregistruje se jednou:
```powershell
claude mcp add vykresy-autocad -- python "C:\Users\Sadli\Desktop\Terky mamka appka\autocad\mcp_server.py"
```
Pak stačí Claudovi napsat třeba „nakresli tenhle model do DWG a zkontroluj ho“. Nástroje:

| nástroj | co dělá |
|---|---|
| `popis_modelu` | formát modelu výkresu |
| `nakresli_dwg` | model → DWG bez okna, s kontrolou |
| `kontrola_dwg` | hladiny, bloky, asociativní kóty a šrafy, AUDIT |
| `tisk_pdf` | rozvržení → PDF |
| `autocad_stav` | běží AutoCAD? co má otevřené |
| `otevri_v_autocadu` | otevře DWG v běžícím AutoCADu (bez dialogu Otevřít) |
| `nakresli_zive` | založí nový výkres v běžícím AutoCADu a nakreslí ho před očima |
| `prikaz_autocadu` | libovolný příkaz do aktivního výkresu, **vypnuto**, dokud uživatel nenastaví `VYKRESY_MCP_PRIKAZY=1` |

## 3. Kreslení v otevřeném AutoCADu
`python autocad\nakresli.py model.json --jen-lisp program.lsp` uloží program v AutoLISPu. V AutoCADu ho načte příkaz `APPLOAD` (nebo přetažení souboru do okna) a výkres se nakreslí do aktuálního výkresu. Proměnné prostředí uživatele (FILEDIA, OSMODE …) program na konci vrátí.

## Soubory
| soubor | obsah |
|---|---|
| `lisp/vk_knihovna.lsp` | knihovna v AutoLISPu: hladiny, styly, bloky, zdi (REGION/UNION/SUBTRACT → PEDIT → -HATCH), kóty (DIMLINEAR/DIMCONTINUE s uchopením), rozvržení (-PLOT, MVIEW), razítko |
| `vykresy_acad/generator.py` | model → volání knihovny (obdélníky zdí z osy, vložení bloků, popisy) |
| `vykresy_acad/z_appky.py` | model z appky (`reconstruct.py`) → model pro AutoCAD |
| `vykresy_acad/accore.py` | spuštění `accoreconsole.exe` |
| `vykresy_acad/kresli.py` | model → DWG |
| `vykresy_acad/kontrola.py` | kontrola DWG, tisk do PDF a PNG |
| `vykresy_acad/zive.py` | běžící AutoCAD přes COM z PowerShellu (bez pywin32) |
| `mcp_server.py` | MCP server |
| `nakresli.py` | příkazový řádek |
| `priklady/` | syntetický model (stejný dům jako `tests/make_synthetic.py`) |

## Co je dobré vědět
- `accoreconsole` musí mít přesměrovaný standardní vstup ze souboru, jinak visí po třetím „Příkaz:“. To byl důvod, proč dřív „nešel DXFIN“ (zápis 23).
- Příkazy se píšou s podtržítkem (`_.LINE`), proto fungují v české i anglické verzi. Formát papíru se zadává kanonickým jménem (`ISO_full_bleed_A3_(420.00_x_297.00_MM)`), které nezávisí na jazyku.
- Čeština jde do AutoLISPu jako `\U+XXXX`, skript je čistě ASCII.
- `.lsp` se nenačítá příkazem `load`, celý program je přímo ve skriptu `.scr`. Proto není potřeba měnit SECURELOAD ani důvěryhodné cesty.
- Typy čar jsou v mm papíru, `LTSCALE` = měřítko a `PSLTSCALE 0`. Při `PSLTSCALE 1` (jako dnes v DXF z appky) se měřítko ve výřezu uplatní dvakrát a čerchovaná osa se vytiskne plnou čarou.
