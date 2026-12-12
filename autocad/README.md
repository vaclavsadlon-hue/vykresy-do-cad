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
- Vstupem může být model pro AutoCAD (`"format": "vykresy-acad"`, viz [`docs/model-acad.md`](../docs/model-acad.md)) i **model přímo z appky** (`"format": "vykresy-model"` z `reconstruct.py`). Ten se převede sám.
- `--kontrola` DWG znovu otevře a vypíše, z čeho se skládá: hladiny, bloky, kolik kót a šraf je asociativních, výsledek AUDIT.

Pak DWG otevřít v AutoCADu dvojklikem a pracovat dál.

Náhled tisku do PDF nebo PNG (z rozvržení, podle uloženého nastavení stránky):
```powershell
python -c "import sys; sys.path.insert(0,'autocad'); from vykresy_acad import kontrola; print(kontrola.plot_pdf(r'C:\Users\Sadli\Desktop\pudorys.dwg', r'C:\Users\Sadli\Desktop\pudorys.pdf'))"
```

## 2. Claude projektuje v AutoCADu přes MCP server
MCP server je čistý Python (`autocad/mcp_server.py`, jen standardní knihovna), nic se neinstaluje. Claude přes něj kreslí výkres **po krocích jako projektant**: osy, zdi, okna a dveře, řetězce kót, popisy místností, šrafy. Pak výkres upravuje (posun a protažení zdi, tloušťka, otvor, výměna bloku, smazání), ptá se na objekty, hladiny, bloky a rozměry, kontroluje kóty a tiskne do PDF.

**Kam se kreslí:**
- Když je výkres otevřený v běžícím AutoCADu, krok jde tam přes COM. Uživatel kreslení vidí a celý krok vrátí jedním **Zpět** (`U`). Když má v AutoCADu rozpracovaný příkaz, server nic nepošle a ohlásí to.
- Jinak bez okna přes `accoreconsole`: výkres se otevře, změní, uloží (asi 3 s na krok). Když krok nedoběhne, výkres se vrátí do původního stavu.
- Parametr `zive: true` výkres v běžícím AutoCADu otevře nebo založí (bez dialogu Otevřít).

**Model vedle výkresu:** ke každému `x.dwg` server vede `x.vk.json` (formát [`docs/model-acad.md`](../docs/model-acad.md)) se všemi prvky a jejich id (Z1, O2, K3 …). Entity v DWG nesou stejné id v XDATA aplikace `VYKRESY`, takže je nástroje najdou. Úpravy udělané v AutoCADu ručně model nezná. Ruční **Zpět** po kroku serveru vrátí jen výkres, model ne.

### Registrace v Claude Code
V kořeni projektu je [`.mcp.json`](../.mcp.json). Claude Code ho po otevření projektu nabídne ke schválení (server `vykresy-autocad`, příkaz `python autocad/mcp_server.py`, cesta relativní ke kořeni projektu). Nic dalšího není potřeba.

### Registrace v Claude Desktop (ruční kroky)
1. Claude Desktop → **Nastavení → Vývojář → Upravit konfiguraci**. Otevře se soubor `%APPDATA%\Claude\claude_desktop_config.json`.
2. Do objektu `"mcpServers"` přidej (cestu uprav podle umístění projektu, zpětná lomítka zdvojit):
```json
"vykresy-autocad": {
  "command": "python",
  "args": ["C:\\Users\\Sadli\\Desktop\\Terky mamka appka\\autocad\\mcp_server.py"],
  "env": { "PYTHONUTF8": "1", "VYKRESY_MCP_SLOZKY": "C:\\Users\\Sadli\\Documents\\Vykresy" }
}
```
   Když soubor ještě nic neobsahuje, celý obsah bude `{"mcpServers": { …výše… }}`.
3. Claude Desktop úplně ukonči (i ikonu v oznamovací oblasti) a spusť znovu. V okně zprávy se pod ikonou nástrojů objeví `vykresy-autocad` se 29 nástroji.
4. Když se server nespustí: příkaz `python --version` v PowerShellu musí vypsat Python 3.12. Případně do `"command"` napiš plnou cestu, např. `C:\\Users\\Sadli\\AppData\\Local\\Programs\\Python\\Python312\\python.exe`. Log je v `%APPDATA%\Claude\logs\mcp-server-vykresy-autocad.log`.

### Bezpečnost
- Soubory (DWG, PDF, model JSON) jen v **povolených složkách**: výchozí `Dokumenty\Vykresy`, jinak podle proměnné `VYKRESY_MCP_SLOZKY` (víc složek oddělených `;`). Číst jde navíc z `autocad\priklady`. Síťové cesty a `..` mimo složku server odmítne.
- **Žádný nástroj pro libovolný příkaz, AutoLISP ani shell.** AutoCAD dostává jen program, který sestaví generátor z čísel a textů. Texty jsou escapované a čeština jde jako `\U+XXXX`. Jména hladin a bloků smějí obsahovat jen `A–Z 0–9 _ -`.
- Bezpečnostní nastavení AutoCADu (SECURELOAD, důvěryhodné cesty) se nemění. Knihovna se nenačítá příkazem `load`, posílá se jako výrazy.
- Existující výkres `novy_vykres` ani `nakresli_dwg` nepřepíše.

### Nástroje
| skupina | nástroj | co dělá |
|---|---|---|
| znalosti | `znalosti` | zkušenosti z hotových výkresů (složka `autocad/znalosti/`: postup, konvence půdorysu, PDF → model, chyby, příklady) |
| celý výkres | `popis_modelu` | formát modelu výkresu |
| | `novy_vykres` | prázdný výkres ze šablony acadiso (hladiny, styly, bloky) a model |
| | `nakresli_dwg` | celý model najednou (bez okna, nebo `zive` do běžícího AutoCADu) |
| | `model_vykresu` | model s id všech prvků |
| po krocích | `nakresli_osu` | osa CENTER + kroužek s písmenem |
| | `nakresli_zed` | zeď (osa + tloušťka, materiál); zdi se sjednotí, šrafa asociativní |
| | `vloz_otvor` | okno / dveře / otvor: výřez ve zdi + blok s atributy + popis |
| | `kotuj_retez` | řetězec asociativních kót |
| | `napis_text`, `popis_mistnosti` | text, značka v rámečku; blok MISTNOST s atributy |
| | `srafuj_plochu`, `nakresli_caru` | šrafa plochy; čára podle druhu do správné hladiny |
| | `nastav_hladinu` | založí nebo změní hladinu |
| úpravy | `posun_zed` | STRETCH křížovým oknem kolmo na zeď; navazující zdi, okna a kótovací čáry jdou s ní |
| | `protahni_zed` | STRETCH kolem volného čela zdi |
| | `zmen_tloustku_zdi` | tloušťka (zachovat vnitřní líc / vnější / osu), kóty na posunutém líci jdou s ním |
| | `uprav_otvor` | šířka, poloha, druh; kóty na ostěních jdou s ostěním |
| | `vymen_blok` | jiný blok u vložení (OKNO_…, DVERE_… server umí vytvořit) |
| | `smaz_prvek` | smaže prvek podle id (zeď i s otvory) |
| dotazy | `seznam_objektu`, `seznam_hladin`, `seznam_bloku` | co je ve výkresu |
| | `rozmery` | rozsah výkresu, délky a tloušťky zdí, otvory, rozsah prvku |
| | `kontrola_kot` | každá kóta: měřená hodnota, text, asociativita, shoda s modelem |
| | `kontrola_dwg` | entity, hladiny, bloky, asociativní kóty a šrafy, AUDIT |
| list a tisk | `rozvrzeni` | list A4–A0, zamčený výřez 1:měřítko, nastavení tisku, razítko |
| | `tisk_pdf` | rozvržení → PDF |
| AutoCAD | `autocad_stav`, `otevri_v_autocadu` | co běží; otevřít DWG bez dialogu |

Ověření: `python tests/test_autocad_mcp.py` (bez AutoCADu), `--autocad` (scénář bez okna), `--zive` (scénář v běžícím AutoCADu).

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
| `vykresy_acad/zive.py` | běžící AutoCAD přes COM z PowerShellu (bez pywin32), opakování při RPC_E_CALL_REJECTED |
| `vykresy_acad/beh.py` | jeden krok: bez okna nebo přes COM, výsledky ze souboru v UTF-8 |
| `vykresy_acad/kroky.py` | kreslení po krocích, úpravy, dotazy, model `x.vk.json` |
| `vykresy_acad/bezpecnost.py` | povolené složky, jména hladin a bloků |
| `mcp_server.py` | MCP server |
| `nakresli.py` | příkazový řádek |
| `priklady/` | syntetický model (stejný dům jako `tests/make_synthetic.py`) |

## Co je dobré vědět
- `accoreconsole` musí mít přesměrovaný standardní vstup ze souboru, jinak visí po třetím „Příkaz:“. To byl důvod, proč dřív „nešel DXFIN“ (zápis 23).
- Příkazy se píšou s podtržítkem (`_.LINE`), proto fungují v české i anglické verzi. Formát papíru se zadává kanonickým jménem (`ISO_full_bleed_A3_(420.00_x_297.00_MM)`), které nezávisí na jazyku.
- Čeština jde do AutoLISPu jako `\U+XXXX`, skript je čistě ASCII.
- `.lsp` se nenačítá příkazem `load`, celý program je přímo ve skriptu `.scr`. Proto není potřeba měnit SECURELOAD ani důvěryhodné cesty.
- Typy čar jsou v mm papíru, `LTSCALE` = měřítko a `PSLTSCALE 0`. Při `PSLTSCALE 1` (jako dnes v DXF z appky) se měřítko ve výřezu uplatní dvakrát a čerchovaná osa se vytiskne plnou čarou.
