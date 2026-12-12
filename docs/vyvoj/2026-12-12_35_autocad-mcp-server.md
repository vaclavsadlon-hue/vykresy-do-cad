# 35: MCP server pro AutoCAD – Claude projektuje po krocích

Session `autocad-mcp-server`, větev `claude/autocad-mcp-server-633db3`. Navazuje na zápis 26 (AutoCAD kreslí sám) a 28 (přesné kóty).

## Cíl
Uživatel chce, aby Claude přes MCP server projektoval a kreslil přímo v AutoCADu 2027 na tomto PC jako člověk, ne jen poslal celý model najednou. Zadání mělo pět částí:
1. ověřit stávající server,
2. přidat kreslení po krocích, úpravy, dotazy, rozvržení a tisk,
3. zabezpečit server,
4. připravit registraci,
5. projít celý scénář ve skutečném AutoCADu.

## 1. Ověření výchozího stavu
- `initialize`, `tools/list` a nástroje `popis_modelu`, `nakresli_dwg` (4,3 s, AUDIT 0, kóty 20/20, šrafy 2/2) a `tisk_pdf` prošly.
- `autocad_stav` vracel zkomolenou češtinu. PowerShell psal výstup v kódové stránce konzole. Oprava: `[Console]::OutputEncoding = UTF8`.
- `prikaz_autocadu` poslal libovolný text do příkazové řádky, tedy i libovolný AutoLISP (jen za proměnnou prostředí). Podle zadání **odstraněn** i s `zive.posli_prikaz`.
- `nakresli_zive` (COM) dřív nebyl ověřený. Nahradila ho obecná cesta kroků přes COM (níže), která je ověřená.

## 2. Návrh krokových nástrojů
**Problém:** zdi se kreslí sjednocením (REGION/UNION/SUBTRACT, zápis 26). Jedna zeď proto v DWG nemá vlastní entitu a sama o sobě se upravit nedá.

**Řešení:**
- **Model vedle výkresu** `x.vk.json` (formát vykresy-acad) je zdroj pravdy o stavebních prvcích a jejich id.
- **Značky v DWG:** každá entita nese v XDATA aplikace `VYKRESY` skupinu a id:
  - `STAVBA`: zdi (`ZDI`), otvory, řetězce kót,
  - `PRVEK`: osy, texty, místnosti, šrafy …,
  - `LIST`: razítko.

  Generátor značí podle značky `entlast` před a po kreslení prvku (`vk:oznac-od`). Ověřeno: XDATA na asociativní šrafě asociativitu neruší.
- **Kreslení:** osa, text, místnost, šrafa a kóta se kreslí samostatně. Přidání, změna nebo smazání zdi či otvoru znovu sestaví skupinu `STAVBA`: smaže ji podle značek a nakreslí zdi, otvory a kóty z modelu. Kóty se navážou na nové rohy.
- **Úpravy jako projektant:** `posun_zed` a `protahni_zed` dělá AutoCAD příkazem **STRETCH s křížovým oknem**. Asociativní kóty a šrafy pak přepočítá sám. Model se posune stejně (body v okně o stejný vektor, otvory přepočítají `od`):
  - Kótovací čára rovnoběžné kóty, jejíž body všechny leží v okně, jde do okna také. Bez toho by zůstala uvnitř posunuté zdi. Tak to dělá projektant.
  - Popisy oken v posunuté zdi se posunou s ní (MOVE podle id).
- **Tloušťka zdi:** změní se model a STAVBA se sestaví znovu. Čela zdi zůstanou (explicitní `presah`), aby se roh nepřetáhl přes sousední zeď. Body kót na posunutém líci se posunou s ním.
- **Úprava otvoru:** kóty na ostěních (bod na líci zdi se stejnou souřadnicí podél osy) se posunou s ostěním. Při smazání otvoru server varuje, které kóty měřily jeho ostění.
- **Výstup kroku:** AutoLISP píše řádky `VK|…` do souboru v UTF-8 (`(open f "w" "utf8")`, ověřeno i v accoreconsole). COM `SendCommand` totiž nic nevrací.

**Kudy krok jde** (`beh.py`):
- Je-li výkres otevřený v běžícím AutoCADu, jde krok přes COM. Bez okna by accoreconsole zamčený soubor neuložil.
- Jinak jde bez okna: accoreconsole otevře DWG, provede krok a uloží ho přes `SAVEAS 2018`. Před krokem se dělá záloha. Když krok nedoběhne nebo LISP ohlásí chybu, výkres se vrátí.
- COM (`zive.spust`):
  - Pracuje jen v dokumentu podle cesty.
  - Když má uživatel rozpracovaný příkaz (`CMDACTIVE` bit 1), krok se nespustí.
  - Knihovnu pošle jen jednou na výkres. Pozná to podle `USERS5` = otisk knihovny.
  - Krok je jedna skupina ZPĚT (`_.UNDO _BE/_E`).
  - Po řádku `VK|KONEC` zavolá `Document.Save()`.
  - Opakování při `RPC_E_CALL_REJECTED` a `RPC_E_SERVERCALL_RETRYLATER`.

### Slepé uličky a chyby po cestě
- **`vk:styl-kot` na existujícím výkresu:** `-DIMSTYLE _S KOTY _Y`. AutoCAD se na předefinování ptá jen tehdy, když se styl liší. Jinak bylo `_Y` neznámý příkaz a skript se zastavil, takže každý druhý krok selhal. Oprava: `_Y` se pošle jen dokud příkaz běží.
- **Hladiny:** `vk:vrstva` v krocích přepisovala vlastnosti existujících hladin, takže by zrušila změny z `nastav_hladinu`. Nově v kroku (`vk:*jen-nove*`) vytváří jen chybějící hladiny. `vk:vrstva-nastav` mění vždy.
- **`entnext` prochází i podentity** (ATTRIB, SEQEND). Ty se neznačí.
- **Výběr křížovým oknem:** v okně AutoCADu najde jen to, co je vidět. Před STRETCH proto přijde `ZOOM _W` s rezervou.
- **Kóta po rozšíření okna:** v prvním pokusu zůstala na starém ostění (1200 místo 1800). Proto vzniklo posouvání kót na ostěních.

## Výsledné řešení
| soubor | obsah |
|---|---|
| `autocad/mcp_server.py` | MCP 2025-06-18 přes stdio, 29 nástrojů. Celý výkres: `popis_modelu`, `novy_vykres`, `nakresli_dwg`, `model_vykresu`. Kroky: `nakresli_osu`, `nakresli_zed`, `vloz_otvor`, `kotuj_retez`, `napis_text`, `popis_mistnosti`, `srafuj_plochu`, `nakresli_caru`, `nastav_hladinu`. Úpravy: `posun_zed`, `protahni_zed`, `zmen_tloustku_zdi`, `uprav_otvor`, `vymen_blok`, `smaz_prvek`. Dotazy: `seznam_objektu`, `seznam_hladin`, `seznam_bloku`, `rozmery`, `kontrola_kot`, `kontrola_dwg`. List a tisk: `rozvrzeni`, `tisk_pdf`. AutoCAD: `autocad_stav`, `otevri_v_autocadu` |
| `autocad/vykresy_acad/kroky.py` | model `x.vk.json`, ověření vstupů (`prvek`), programy kroků, geometrie úprav (`natahni_model`, `posun_zdi`, `protahni_zed`, `tloustka_zdi`, `uprav_otvor`, `smaz`), zpracování dotazů (`objekty`, `hladiny`, `bloky`, `kontrola_kot`, `rozmery`) |
| `autocad/vykresy_acad/beh.py` | jeden krok bez okna nebo přes COM, výsledky ze souboru, záloha a návrat |
| `autocad/vykresy_acad/zive.py` | COM z PowerShellu: `stav`, `otevri`, `novy`, `spust` (knihovna jednou, UNDO skupina, kontrola rozpracovaného příkazu, čekání na konec, uložení) |
| `autocad/vykresy_acad/bezpecnost.py` | povolené složky (`VYKRESY_MCP_SLOZKY`, výchozí `Dokumenty\Vykresy`, + `%TEMP%\vykresy-mcp`; čtení i z `autocad\priklady`), přípony, jména hladin a bloků, id |
| `autocad/vykresy_acad/generator.py` | `doplnit_id`, značky prvků, kreslení jen vybraných prvků (`only`), `body()` bez uložení, `library_for_session` (otisk v USERS5) |
| `autocad/lisp/vk_knihovna.lsp` | výstup do souboru, `vk:oznac*`, `vk:smaz-oznacene`, `vk:krok-zacni/konec`, `vk:uloz`, `vk:natahni` (STRETCH), `vk:posun-oznacene`, `vk:vymen-blok`, dotazy `vk:dotaz-objekty/hladiny/bloky/koty/rozsah`. Oprava `vk:styl-kot` |
| `.mcp.json` | registrace pro Claude Code: `python autocad/mcp_server.py` (relativní cesta, bez závislostí) |
| `autocad/README.md` | nástroje, registrace v Claude Desktop krok za krokem (uživatelův config jsem neměnil), bezpečnost |
| `tests/test_autocad_mcp.py` | protokol, bezpečnost, úpravy modelu (bez AutoCADu, přidáno do CI). Scénář `--autocad` (bez okna) a `--zive` (COM) |

## Bezpečnost
- Žádný nástroj pro libovolný příkaz, AutoLISP ani shell. AutoCAD dostává jen program z generátoru. Texty prochází `lstr` (escapované `"` a `\`, mimo ASCII jako `\U+XXXX`). Jména hladin a bloků jen `A–Z 0–9 _ -`. Čísla se převádí přes `float` s kontrolou rozsahu.
- Cesty jen v povolených složkách (realpath, `..` i síťové cesty odmítnuty) a jen s danou příponou. Existující výkres nástroje `novy_vykres` a `nakresli_dwg` nepřepíšou.
- SECURELOAD ani důvěryhodné cesty se nemění. Knihovna jde jako výrazy, ne přes `load`.
- PowerShell dostává cesty v jednoduchých uvozovkách se zdvojením `'`.
- Nic se neinstalovalo. Uživatelův globální config Claude Desktop jsem neměnil, kroky jsou jen popsané.

## Naměřené výsledky
**Testy bez AutoCADu** (`python tests/test_autocad_mcp.py`, systémový Python 3.12 bez balíčků): 31/31.

**Scénář přes MCP** (nový výkres → 4 zdi → okno → 2 řetězce kót → posun zdi Z2 o +1 000 mm → tloušťka Z3 450→600 → okno O1 1200→1800 → rozvržení A3 → PDF → kontrola):

| | bez okna (accoreconsole) | běžící AutoCAD 2027 (COM) |
|---|---|---|
| všechny kroky | 17/17 OK | 17/17 OK |
| kóta po posunu zdi | 3525 → **4525** (STRETCH, AutoCAD přepočítal sám) | 3525 → **4525** |
| asociativní kóty | 4/4, shoda s modelem, 0 problémů | 4/4, 0 problémů |
| po tloušťce a úpravě okna | okno 1800, výška 4600, 0 problémů | stejné |
| AUDIT | 0 chyb | 0 chyb |
| doba kroku | ~3 s | ~2 s (knihovna jen napoprvé) |

**Celý syntetický model** (`nakresli_dwg`):
- bez okna: 8,0 s, kóty 20/20 asociativní, šrafy 2/2, AUDIT 0,
- přes COM do běžícího AutoCADu: 12,5 s, kóty 20/20.

Po `posun_zed` Z4 o +1 m přes COM vyšla **stejná čísla jako ruční STRETCH v zápisu 26**: 12450 → 13450, 3150 → 4150, 3250 → 4250. Kóty zůstaly 20/20 asociativní a kótovací čára K6 se posunula se zdí.

Ostatní nástroje (bez okna, ruční výkres v scratchpadu):
- `protahni_zed`: příčka P1 +500 mm, kóta 2550 → 3050.
- `vymen_blok`: DVERE_900 → DVERE_800, blok vytvořen.
- `smaz_prvek`, `nastav_hladinu`, `seznam_*` a `rozmery` vrátily očekávané hodnoty.
- `kontrola_dwg`: kóty 6/6, šrafy 3/3, AUDIT 0.

Snímky:
- [`snimky/35_mcp_zive_po_upravach.jpg`](snimky/35_mcp_zive_po_upravach.jpg): okno AutoCADu 2027 po scénáři přes COM. Zdi se šrafou, okno 180/150 rozšířené na 1800, kóty 1725 / 1800 / 3925 a 4600.
- [`snimky/35_mcp_kroky_rozvrzeni.png`](snimky/35_mcp_kroky_rozvrzeni.png): rozvržení A3 výkresu kresleného po krocích bez okna (zdi, okno, dveře, příčka, osa, místnost, šrafa, kóty, razítko). Ve snímku je stav **před** opravou kót na ostěních (kóta 1200 u okna 1800) a výška 4600 se kryje se zdí (kótovací čára 7300 v testu, před doplněním posunu kótovací čáry).

AutoCAD jsem pro ověření spustil sám (běžel bez výkresů). Testovací výkresy byly v dočasných složkách, zavřel jsem je bez uložení. AutoCAD nechávám běžet.

## Příprava pro další práci
- **Zpět v AutoCADu:** skupina ZPĚT je nastavená, ale ruční `U` jsem neověřoval. Po ručním Zpět by se rozešel model `x.vk.json` s výkresem. Řešením je nástroj „načti model z výkresu“, který čte XDATA a polohy, nebo uložení modelu do výkresu (slovník NOD) místo vedle něj.
- **Ruční úpravy v AutoCADu** model nezná. Znovusestavení STAVBA by je přepsalo. Ručně přidané kóty bez značky zůstanou, ale ztratí asociativitu ke smazaným obrysům.
- **Šikmé zdi:** posun neumí (okno je obdélník v osách). Šlo by přes `STRETCH _CP` s mnohoúhelníkem.
- **Dynamické bloky** oken a dveří (zápis 26) a čtení skutečného výkresu Claudem přímo do kroků zůstávají otevřené.
- `vymen_blok` mění jen vzhled. Výřez ve zdi a model se nemění, na to je `uprav_otvor`.
- `tisk_pdf` a `kontrola_dwg` čtou DWG přes accoreconsole i tehdy, když je otevřený v AutoCADu (čte poslední uloženou verzi, kroky ukládají vždy). Ověřeno ve scénáři `--zive`.
- **Rozhodnutí (návrh pro ROZHODNUTI.md):**
  - MCP server kreslí po krocích s modelem `x.vk.json` vedle výkresu a značkami `VYKRESY` v XDATA.
  - Úpravy zdí dělá STRETCH (asociativní přepočet kót), změny struktury dělá znovusestavení skupiny STAVBA.
  - Žádný volný příkaz. Soubory jen v povolených složkách.
- **Pro DALSI_PRACE.md:** zaregistrovat server u uživatele (`.mcp.json` schválit v Claude Code, nebo kroky v `autocad/README.md` pro Claude Desktop) a vyzkoušet ostré překreslení skutečného výkresu po krocích.
