# 39 – Znalosti z `autocad/znalosti/` v appce a v MCP na jiných počítačích (analýza a návrh)

Vedlejší session. Zapisuje jen do tohoto souboru. Kód ani sdílené zápisy nemění a nic necommituje.

**Cíl:** posoudit, jak zjištění z Úlohy 1 (zápis 37, `autocad/znalosti/*.md`) využít
1. v MCP serveru `vykresy-autocad` na jiném počítači s jiným AutoCADem (přenositelnost),
2. v appce (PWA) u naskenovaných výkresů, které čte Claude: co patří do čtení a co do jádra a generátoru,
3. a zda má appka spolu s DXF a modelem generovat i `.md` soubory pro MCP na zařízení uživatele.

Výstupem je doporučení a plán kroků. Nic se neimplementuje bez souhlasu uživatele.

## Co jsem prošel
`CLAUDE.md`, `autocad/znalosti/*.md` (6 souborů, ~120 řádků), `autocad/mcp_server.py` (nástroj `znalosti`, `initialize`), `docs/model-acad.md`, `autocad/README.md`, `.mcp.json`, `py/vykresy/api.py` (export), `py/vykresy/dxfout.py`, `autocad/vykresy_acad/z_appky.py` (převod modelu appky na model pro AutoCAD), `js/ai.js` (SCHEMA, SYSTEM, few-shot), `docs/knowhow/`, `DALSI_PRACE.md`, `ROZHODNUTI.md` a zápisy 36–38.

## Zjištění

### Z1. V repu jsou dvě znalostní báze a nevědí o sobě
| | `docs/knowhow/` (zápisy 19, 20) | `autocad/znalosti/` (zápis 37) |
|---|---|---|
| účel | jak výkres **číst** a poznat nesmysl (ČSN, jednotky, šrafy, projekční minimum, typické chyby) | jak výkres **nakreslit** přes MCP (postup, konvence půdorysu, PDF → model, chyby, příklad) |
| rozsah | ~134 kB, 20 souborů | ~6 kB, 6 souborů |
| spotřebitel | ručně vytažený výtah v `SYSTEM` (`js/ai.js`), `kontrola.py` | nástroj `znalosti` MCP serveru (čte soubory za běhu) |
| vazba na kód | žádná automatická | žádná (soubory se jen vracejí) |

Některé poznatky jsou v obou bázích. Například zápis okna `šířka` nad čarou a `výška(parapet)` pod čarou je v `03_koty-a-jednotky.md`, v promptu (oddíl OTVORY) i v `konvence-pudorysu.md` (okno).

### Z2. Server hledá znalosti napevno vedle sebe
`ZNALOSTI = os.path.join(HERE, "znalosti")`. Nástroj vrací seznam témat nebo text jednoho tématu a nepovolí cestu mimo složku (dobře). Chybí:
- verze báze a vazba na verzi generátoru. Znalosti odkazují na klíče modelu (`zdi[].vzor`, `otvory[].ram`, …), které starší generátor nezná.
- další složka, kam by si kancelář na jiném PC psala vlastní poznatky bez úprav složky serveru.
- MCP **resources** (`capabilities` hlásí jen `tools`).

Část obsahu je vázaná na tento počítač: `uloha1.md` obsahuje cesty `Documents\Vykresy\uloha1_v2.dwg`, `postup.md` obsahuje `C:\Users\<uživatel>\Documents\Vykresy` a scratchpad s PyMuPDF. Na jiném PC jsou tyto informace k ničemu nebo matou.

### Z3. Konvence z Úlohy 1 jsou **styl předlohy**, ne obecné pravidlo
`konvence-pudorysu.md` říká sama o sobě, že je „podle školní předlohy 124 PSI1, Porotherm“. Rám okna 50/−50/100, zárubeň 50, šrafa 500 = ANSI31 + DASH 135° a nešrafované příčky jsou zvyklosti této předlohy a tohoto materiálu. Starý ruční výkres je může kreslit jinak, například s plně šrafovanými příčkami, okny jako dvěma čarami a bez překladů.

Proti tomu stojí zásada appky „**nic nepřidávat, nic nevynechat**“ (`docs/pravidla-vykresu.md`, `docs/model-acad.md`). Appka proto **nesmí** dokreslit rám okna, zárubně ani překlady jen proto, že je měla Úloha 1. Smí je nakreslit, když je **přečetla** na papíře, nebo když si uživatel zvolí výstupní styl (viz styl kanceláře ze zápisu 36, `nastroje/uceni/styl.py`), který je výslovně požaduje.

### Z4. Co appka dnes umí a co chybí
Na straně čtení (schéma `SCHEMA` v `js/ai.js`):
- **Okno, druhý řádek kóty:** prompt už říká, že údaj pod čarou je `výška(parapet)` a patří do `height_mm` a `note`. Chybí samostatné pole pro parapet a doslovný text pod čarou. Výstup ho nekreslí jako druhý řádek kóty.
- **Rám okna, zárubně, práh, symbol N:** schéma je nezná. `openings` má jen `kind`, obdélník, `label`, `width_mm`, `height_mm` a pant.
- **Překlady:** `element_marks` přečte značku P1 v kroužku. Čáry překladu nemají vlastní `lines.kind` (padnou do `other` nebo `outline`) a otvor nemá vazbu na překlad.
- **Značka dveří D1/P (dělený kroužek):** `element_marks.frame` nemá `split_circle`. Spodní text (P/L) se ztratí nebo skončí jako druhá značka.
- **Výšková kóta se šipkou:** `levels` mají jen text a bod. Tvar značky (trojúhelník, šipka na odkazové čáře, rámeček ±0,00) chybí.
- **Zařízení:** `symbols.kind` má `sanitary` a `kitchen` jen jako obdélník a popis. Skříně ani konkrétní předměty (vana, WC, umyvadlo) v něm nejsou.
- **Obklad:** schéma ho nezná.
- **Šrafa zdi:** `walls.material` je jen jedna hodnota. Schéma neříká, jestli je zeď na papíře šrafovaná, ani jakým vzorem (obvodová 500 s čárkovanou 135° ≠ cihla 45°).

Na straně výstupu:
- `dxfout.py` šrafuje i příčky (`HATCH["partition"] = ANSI31 0,25`). Generátor AutoCADu má `zdi[].vzor`, ale `z_appky.convert` ho nikdy nevyplní. Ani `ram`, `zarubne`, druhy čar `preklad/zarizeni/obklad` ani `pevne/zarovnani` převod z appky nepoužívá.
- `z_appky.convert` převádí **každý** `symbol` na uzavřený obdélník druhu `prostup`. Umyvadlo nebo vana z appky tak v DWG skončí v hladině prostupů. Je to malá chyba, kterou stojí za to opravit při první implementační etapě.
- Výšková kóta je v `dxfout` blok `VYSKOVA_KOTA` (trojúhelník). Šipku na odkazové čáře nekreslí.

### Z5. Export appky už model nese
`c_export_package` přidává `<nazev>_model.json` (`vykresy-model`) do ZIP a ke stažení. `autocad/nakresli.py` ho umí převést sám (zápis 34). Na PC tedy už existuje cesta „model z appky → DWG“. Chybí jen to, aby model nesl i **informace o výkresu** (zdroj, styl, nejistá místa s důvodem, co se nečetlo) v podobě, kterou MCP agent přečte dřív, než začne kreslit.

## Otázka 1 – přenositelnost znalostí pro MCP

### Varianty
| varianta | výhody | nevýhody |
|---|---|---|
| **a) složka vedle serveru (dnes)** | jednoduché, verzuje se s generátorem v gitu, nic se nekonfiguruje | lokální poznatky kanceláře se míchají se sdílenými a při aktualizaci serveru se přepíšou; cesty z tohoto PC v textu |
| **b) a) + konfigurovatelné další složky** (`VYKRESY_MCP_ZNALOSTI`, víc složek přes `;`, jako `VYKRESY_MCP_SLOZKY`) | základ jde se serverem, vlastní poznatky kanceláře žijí jinde (např. `Dokumenty\Vykresy\znalosti`), přežijí aktualizaci; jiný MCP klient na stejném PC sdílí stejné složky | potřeba pravidla, co přebije co (stejné téma ve dvou složkách) |
| **c) samostatný balíček** (pip/zip „vykresy-znalosti“) | čistě oddělené vydávání | znalosti jsou svázané s klíči generátoru, takže by se musely verzovat dvakrát; server je záměrně jen standardní knihovna bez instalace |
| **d) MCP resources** (`resources/list`, `resources/read`, URI `znalosti://konvence-pudorysu`) | standard MCP, jiný klient (Claude Desktop, IDE) je ukáže uživateli k připojení, jde je odebírat | resources si klient obvykle nečte sám (v Claude Desktop je připojuje uživatel). Nástroj `znalosti` proto musí zůstat. Jde o způsob doručení, ne o místo uložení. |

### Doporučení k 1
**b) + d), bez balíčku:**
- **Základ** zůstane v `autocad/znalosti/` a verzuje se v gitu spolu s generátorem. Jde s celým adresářem `autocad/` (stejně jako generátor a LISP). Na jiný PC se tedy přenáší **celá složka `autocad/`** (git clone, nebo ZIP vydání se stejnou verzí `VERSION` serveru).
- Každý soubor dostane krátkou hlavičku (YAML front matter): `verze`, `generator: ">=0.2.0"`, `oblast: obecne|styl|priklad`, `pro: kresleni|cteni|oboji`. Server porovná `generator` se svou `VERSION` a téma pro novější generátor vrátí s varováním.
- **Lokální vrstva:** nová proměnná `VYKRESY_MCP_ZNALOSTI` (výchozí `Dokumenty\Vykresy\znalosti`, když existuje). Nástroj `znalosti` vrátí sjednocený seznam s původem (`zaklad` / `mistni`). Místní téma stejného jména se **přidá za** základní text (nepřebije ho), aby se po aktualizaci neztratila oprava v základu. Zápis ze strany Claude zůstane jen ruční (soubor upraví uživatel nebo Claude Code), server žádný nástroj pro zápis nemá (bezpečnost, viz `bezpecnost.py`).
- **Přesunout obsah vázaný na tento PC:** `uloha1.md` → `autocad/priklady/uloha1_z_pdf/README.md` (příklad, cesty relativní k repu). Ze `postup.md` odstranit `<scratchpad>` a nahradit ho „dočasná složka mimo projekt“.
- **Resources navíc:** `capabilities.resources` a `resources/list` + `resources/read` se stejnými soubory (malá změna, ~40 řádků, testy). Nástroj `znalosti` zůstane, protože Claude ho volá sám podle instrukcí serveru.
- **Jiný MCP server** (jiný autor, jiný AutoCAD): znalosti jsou čistý Markdown bez závislosti na kódu, kromě míst, kde jmenují klíče modelu `vykresy-acad`. Přenositelná je **obecná** část (konvence půdorysu, PDF → model, chyby). Část „jak to zapsat do modelu“ platí jen s naším generátorem. Proto v souborech oddělit pravidlo (co má výkres obsahovat) od zápisu (jaký klíč to v modelu dělá), například dvěma sloupci tabulky. Jiný server pak převezme první sloupec.

## Otázka 2 – co patří do čtení a co do jádra a generátoru

Platí zásada ze Z3: **čtení** hlásí, co je na papíře (fakta), **jádro** odvodí, co z faktů plyne (zárubeň z otvoru a křídla), **výstup** kreslí podle přečtených faktů a zvoleného stylu. Nic se nedokresluje jen podle Úlohy 1.

| poznatek (`konvence-pudorysu.md`) | čtení (`js/ai.js`: SCHEMA + SYSTEM) | jádro (`reconstruct.py`, model) | výstup (`dxfout.py`, `pdfout.py`, `z_appky.py` → generátor) |
|---|---|---|---|
| obvodové zdivo se šrafou, **příčky bez šrafy** | `walls.hatch`: `none/diagonal/double/cross/legend` + `hatch_note`; prompt: „šrafa zdi = jak je na papíře, příčka bez šrafy = none“ | přenést do `wall_items` | `dxfout`: zeď `hatch:none` bez HATCH (dnes šrafuje vždy); `z_appky`: `none` → `vzor: []`, vzor z legendy → `vzor` |
| šrafa 500 = 45° plné + 135° čárkované | legenda: `notes.kind=legend` už je; doplnit vazbu vzor → materiál z legendy | tabulka legenda → vzor | mapování vzorů v jednom místě pro `dxfout` i `generator` (dnes dvě různé tabulky `HATCH` a `MATERIALS`) |
| **rám okna** (pás 50 mm) | `openings.frame_drawn: bool` (na papíře jsou u okna 2–3 souběžné čáry uvnitř zdi) | kopírovat | blok okna s rámem, jen když `frame_drawn`; rozměry rámu ze **stylu** (výchozí 50/−50/100) |
| **druhý řádek kóty okna** `<>\X1750 (850)` | `openings.sill_mm` + `openings.below_text` (doslova, např. „1750(850)“); dnes jen `height_mm` + `note` | najít úsek řetězce, který odpovídá otvoru (už se dělá v `z_appky._chains`) | text kóty `<>\X` + `below_text` v `dxfout._dims` i `z_appky` (čistě výstupní změna, bez nové informace z čtení jde už dnes z `height_mm`) |
| **zárubně** (otvor 800, křídlo 700) | nic nového: `label` „700/1970“ + kóta otvoru 800 už se čtou | `zarubne = (otvor − křídlo)/2`, když vyjde 30–60 mm (věcná kontrola), jinak nic | blok dveří s užším křídlem; `z_appky` → `zarubne` |
| **práh + symbol N** | `openings.threshold: bool` (obdélníček v otvoru) | kopírovat | malý blok `PRAH` v hladině `DVERE` |
| **značka dveří D1/P** | `element_marks.frame += split_circle`, `text_lower` | kopírovat | blok dělený kroužek (dxfout + nový prvek generátoru, nebo `texty` se 2 řádky) |
| **překlady** (pásy, uložení, symbol, P1…) | `lines.kind += lintel`, `element_marks.refers_to` → id otvoru; výpis překladů = `notes.kind=table` (už je) | vazba překlad ↔ otvor | hladina `PREKLADY` v `dxfout` (v generátoru už je); prvek `preklady[]` až po druhém výkresu, který je má (jinak se navrhuje podle jediné předlohy) |
| **výšková kóta se šipkou**, ±0,00 v rámečku | `levels.style: triangle/leader_arrow/box` + `leader` (body lomené čáry) | kopírovat | `dxfout._levels` + generátor `vyskove.styl` |
| **zařízení** (skříně, vana, WC, umyvadla, spotřebiče) | `symbols.kind += wardrobe, bathtub, wc, washbasin, sink, stove…` (nebo `sanitary` + `label`) a obrys | kopírovat | hladina `ZARIZENI` v `dxfout`; **opravit `z_appky`** (dnes vše → `prostup`) |
| **obklad** | `lines.kind += tiling` | kopírovat | hladina `OBKLAD` |
| krátké kóty vyvedené odkazem | nic nového | už řeší `popisky.py` (stejný algoritmus v `dxfout` i generátoru) | hotovo |
| čísla místností bez bloku, když předloha nemá plochu u čísla | `rooms` už má číslo a polohu | — | volba stylu „místnost jako text“ |
| list: legenda, výpisy, tabulka místností vlevo zarovnané, výřez listu | `notes` (tabulky) už jsou | — | `texty.zarovnani` z `notes.kind=table`; `list.okno/stred` je pro DWG z PDF, appka list kreslí sama (`pdfout`) |

Body, které jsou čistě **pro MCP na PC** a do appky nepatří: `vektorove-pdf.md` (PyMuPDF jen na PC), restart serveru a „nakresli_dwg nepřepisuje“ z `chyby.md`, výřez listu z předlohy.

### Jak to dostat do promptu
- Rozšíření schématu stojí tokeny: každé nové pole je ve šabloně `TEMPLATE` u každého průchodu. Odhad je +300–500 znaků SYSTEM a +150 znaků šablony, s cache čtení to dělá řádově +0,1 % ceny čtení. Rozhodující je přesnost, ne cena.
- **Měřit** proti `nastroje/test_cteni_pravda.json` a s few-shot (zápis 36). Změnu promptu pustit, až bude ostré čtení s klíčem (balík A). Do té doby jde udělat výstupní stranu (druhý řádek kóty, zárubně z popisu, šrafa podle `hatch`, oprava `z_appky`), protože nepotřebuje nové čtení.
- Few-shot ukázky z projektů kanceláře (zápis 36) jsou lepší místo pro styl konkrétní kanceláře než pevný text v SYSTEM.

## Otázka 3 – mají appka generovat `.md` pro MCP?

### Varianty
| varianta | výhody | nevýhody |
|---|---|---|
| **A) znalosti jen u serveru** | jedna kopie obecných znalostí, verze sedí s generátorem | o konkrétním výkresu agent na PC neví nic kromě modelu (zdroj, styl, proč je co nejisté) |
| **B) informace o výkresu uvnitř modelu** (`x_model.json` / `x.vk.json`) | jeden soubor jde s DWG, strojově čitelné, validuje se, MCP ho už čte (`model_vykresu`), generátor podle něj může rovnou kreslit (styl) | člověk ho nečte; volný text v JSON je nepohodlný |
| **C) appka generuje `.md` se znalostmi + popisem výkresu** | člověk i jakýkoli agent ho přečte, nezávislé na serveru | **obecné znalosti by se kopírovaly** do každého exportu a zastarávaly by (appka v telefonu má jinou verzi než server na PC). Dvě kopie jedné pravdy se rozejdou. Popis výkresu v md se při úpravě modelu na PC nepřepíše. |
| **D) MCP resources** | standardní doručení | jen doručení, neřeší, kde informace vzniká |

### Doporučení k 3
**Informace o výkresu ukládat do modelu (B). Obecné znalosti ponechat jen u serveru (A + vrstvy z otázky 1). `.md` generovat jen jako čitelný výpis z modelu, ne jako zdroj.**
- **Do modelu** (`vykresy-model` i `vykresy-acad`) přidat blok `popis`: `zdroj` (sken / foto / PDF, datum, appka verze, model a průchody čtení), `styl` (název profilu: `predloha` / `kancelar-…` + parametry rámu, zárubně, šraf), `necteno` (co appka záměrně nečte, např. zařízení), `nejista` (už jsou, doplnit `duvod` a `potvrzeno`), `kontroly` (výsledek `kontrola.py`: řetězce, součty, věrohodnost), `znalosti` (seznam témat a verze báze, podle které se četlo, např. `["konvence-pudorysu@1"]`).
- **MCP server:** `popis_modelu` a `model_vykresu` blok `popis` vrátí. Instrukce serveru řeknou: „nejdřív přečti `popis` modelu, pak `znalosti` jmenovaná v `popis.znalosti`“. Tak agent na jiném PC dostane obecné znalosti ze svého serveru (aktuální k jeho generátoru) a fakta o výkresu z modelu.
- **Do exportu** přidat `<nazev>_README.md` **vygenerovaný z bloku `popis`** (≈ 1–2 kB: odkud výkres je, styl, nejistá místa se souřadnicemi, co nekreslit/nedokreslovat, jak ho nakreslit: `python autocad/nakresli.py <nazev>_model.json …` nebo MCP). Je to pro člověka a pro agenta bez našeho serveru. Neobsahuje kopii znalostí, jen jejich jména a verze. Ruční úpravy dělat v modelu, md je vždy jen výpis.

Proč ne C: hlavní riziko je rozjetí verzí. Telefon může mít appku v24 a PC server 0.3 s jinými klíči. Md se znalostmi by agentovi radil klíče, které jeho generátor nezná, nebo by chybělo, co server už umí. Druhé riziko je, že md je volný text: agent ho může číst jako pokyn („nakresli překlady“), který nemá oporu v papíru. To je v rozporu se zásadou „nic nepřidávat“. Informace o výkresu v modelu jsou data se strukturou a generátor je umí rovnou použít.

## Návrh kroků (pořadí a odhad)
Každý krok je samostatná session nebo etapa. Testy a ověření podle CLAUDE.md (DXF audit + PNG, `tests/run_all.py`, `tests/test_autocad_mcp.py`).

| # | krok | kde | odhad | závislost |
|---|---|---|---|---|
| 1 | Úklid znalostí: hlavičky (`verze`, `generator`, `oblast`, `pro`), `uloha1.md` → `autocad/priklady/uloha1_z_pdf/README.md`, odstranit cesty z PC, v `konvence-pudorysu.md` oddělit „pravidlo“ od „zápisu v modelu“ | `autocad/znalosti/` | 1 h | — |
| 2 | Server: vrstvy znalostí (`VYKRESY_MCP_ZNALOSTI`, místní za základem), kontrola verze, `resources/list` + `resources/read`; testy | `mcp_server.py`, `tests/test_autocad_mcp.py`, `autocad/README.md` | 2–3 h | 1 |
| 3 | Výstup bez změny čtení: druhý řádek kóty okna z `height_mm`/parapetu, zárubně z popisu dveří, šrafa zdi podle materiálu příčky (styl), oprava `z_appky` (symboly → `zarizeni`, ne `prostup`), `z_appky` předává `vzor/zarubne` | `reconstruct.py`, `dxfout.py`, `pdfout.py`, `z_appky.py`, testy | 0,5–1 den | — |
| 4 | Blok `popis` v modelu (`docs/model-vykresu.md`, `docs/model-acad.md`, `model.py`, `z_appky.py`) + `<nazev>_README.md` v exportu (`api.c_export_package`, ZIP) + server ho vrací | jádro, export, server | 0,5–1 den | 2 |
| 5 | Výstupní styl (profil): `predloha` (výchozí = jen přečtené) a profil kanceláře ze `styl_kancelare.json` (zápis 36), který zapne rám/zárubně/šrafy podle kanceláře | `dxfout`, generátor, UI volba v exportu | 1 den | 3, styl z učení |
| 6 | Rozšíření schématu čtení (`walls.hatch`, `openings.frame_drawn/sill_mm/below_text/threshold`, `element_marks.split_circle/text_lower`, `levels.style/leader`, `lines.kind lintel/tiling`, druhy zařízení) + SYSTEM + `reconstruct` + výstup | `js/ai.js`, `reconstruct.py`, `dxfout.py`, `z_appky.py` | 1–2 dny + měření | **ostré čtení s klíčem** (balík A), koordinace s rozšířením schématu ze zápisů 19/20 (stejné místo v `js/ai.js`) |
| 7 | Jedna mapa znalostí: v `autocad/znalosti/README.md` i `docs/knowhow/cteni/README.md` tabulka „poznatek → kde je pokryt (prompt / schéma / jádro / generátor)“, nebo test, který hlídá, že každé pravidlo z `konvence-pudorysu` má vlastníka | dokumentace + malý test | 2 h | 3, 6 |

Kroky 1–4 jdou udělat hned a nezávisí na ostrém čtení. Krok 6 má smysl až s ostrým čtením, aby šel změřit přínos.

## Rozhodnutí k zápisu do ROZHODNUTI.md (návrh pro hlavní session, čeká na uživatele)
- 2026-12-12 · Obecné znalosti pro kreslení žijí jen u MCP serveru (`autocad/znalosti/`, verzované s generátorem) + volitelná místní složka `VYKRESY_MCP_ZNALOSTI`. Informace o konkrétním výkresu nese model (blok `popis`), export k němu přidá čitelný `<nazev>_README.md` vygenerovaný z modelu. Appka znalosti do exportu nekopíruje. · Důvod: jedna kopie znalostí sedí s verzí generátoru, fakta o výkresu jsou strojově čitelná a nepřidávají nic, co na papíře není.
- 2026-12-12 · Konvence z Úlohy 1 (rám okna, zárubně, překlady, šrafy) jsou styl předlohy. Appka je kreslí jen, když je přečte na papíře, nebo když je zapne zvolený styl kanceláře. · Důvod: zásada „nic nepřidávat“.

## Pro budoucí práci
- Krok 3 obsahuje malou chybu z převodu `z_appky.convert`: všechny `symbols` → `cary` druhu `prostup`. Do opravy jdou zařizovací předměty z appky v DWG do hladiny prostupů.
- `dxfout.HATCH["partition"]` šrafuje příčky vždy. Úloha 1 i řada projektů je nešrafuje. Bez změny čtení jde výchozí chování řídit stylem.
- Tabulky (výpis překladů, místností) jako prvek modelu (AutoCAD TABLE) jsou kandidát ze zápisu 37. Do kroku 5 nebo později.

---

## Provedení kroků 1–4 (hlavní session, uživatel schválil 2026-12-12)
Rozhodnutí z oddílu výše jsou zapsaná v `ROZHODNUTI.md`.

### Krok 1 – úklid znalostí
- Každý soubor v `autocad/znalosti/` má hlavičku `verze`, `generator`, `oblast` (`obecne`/`styl`), `pro`.
- `uloha1.md` přesunut do `autocad/priklady/uloha1_z_pdf/README.md` (bez cest z tohoto PC); z `postup.md` a `vektorove-pdf.md` odstraněny cesty ke scratchpadu a k uživatelské složce.
- `konvence-pudorysu.md` přepsán do tabulek **pravidlo | zápis v modelu** a označen jako styl (kreslit jen, když je na papíře nebo ho zapne `popis.styl`).
- `postup.md`: krok 0 „model z appky → nejdřív blok `popis`“.

### Krok 2 – server (`autocad/mcp_server.py`, verze 0.3.0)
- Vrstvy: základ vedle serveru + místní složky (`VYKRESY_MCP_ZNALOSTI`, víc přes `;`, výchozí `Dokumenty\Vykresy\znalosti`, když existuje). Místní téma stejného jména se přidá za základ jako „Místní doplněk“, nová místní témata se objeví v seznamu.
- Kontrola verze: hlavička `generator: ">=X"` novější než server → `varovani` v odpovědi.
- MCP resources: `capabilities.resources`, `resources/list` (`znalosti://README`, `znalosti://<tema>`), `resources/read` (text bez hlavičky; jiné URI → chyba). Nástroj `znalosti` zůstává.
- Instrukce serveru: nejdřív blok `popis` modelu, `konvence-pudorysu` je styl.

### Krok 3 – výstup podle přečtených faktů
- `reconstruct.opening_output_facts`: okno s „pod čarou X“ v `note` → `below` u otvoru i u úseku kóty, který otvor měří; dveře → `frame_mm` = (otvor − šířka z popisu)/2, jen 25–60 mm. Bez přečteného údaje nic.
- `dxfout`: text kóty `<>\X` + `below` (v bloku kóty zalomeno `\P`, ezdxf `\X` v MTEXT nezpracuje); dveře se zárubní = užší křídlo a posunutý pant; `popis.styl.pricky_srafa: false` → příčky bez šrafy i prázdný vzorek v legendě.
- `z_appky`: symboly podle druhu (`sanitary/kitchen/heating` → `zarizeni`, `penetration` → `prostup`, komín/šachta/sloup → `ostatni`, značky os a výškových kót bez obdélníku) – **oprava chyby**, kdy vše šlo do prostupů; `frame_mm` → `zarubne`; `below` → `<>\X…`; styl → `vzor: []` u příček; blok `popis` se předá.

### Krok 4 – blok `popis` a README
- `model.popis()`: `zdroj`, `styl` (výchozí `predloha`), `necteno`, `nejista` (mm), `kontroly`, `znalosti: ["postup"]`; klíč `popis` v `model.KEYS`.
- `api._popis()` ho doplní při `c_model_json` i `c_export_package` (nový volitelný parametr `styl`); export přidá `<nazev>_README.md` (`model.readme`) do ZIP a stáhne ho spolu s modelem (`js/app.js`). Verze: sw v25-2026-12-12-znalosti (`nastroje/zvys_verze.py`).
- Dokumentace: `docs/model-vykresu.md` (openings `note/below/frame_mm`, dims `below`, oddíl `popis`), `docs/model-acad.md` (oddíl `popis`).

### Ověření
- `tests/test_vystup_fakta.py` (nový): 17/17 – druhý řádek kóty, zárubeň 50 (otvor 900 → křídlo 800), bez popisu nic, příčky šrafa 1 → 0 se stylem, DXF audit 0, převod do AutoCADu (WC → zarizeni, značka bez obdélníku, `zarubne`, `<>\X1750(850)`, `popis`, `vzor []`), generátor bez varování, README.
- `tests/test_autocad_mcp.py`: + místní vrstva, varování verze, resources – vše prošlo.
- Syntetický model s fakty nakreslen v AutoCADu (`nakresli.py --kontrola`): AUDIT 0, 20/20 kót asociativních, bez varování; DXF audit 0, náhled PNG zkontrolován (dva řádky kóty okna, příčky bez šrafy).
- Testy jádra spuštěny v dočasném venv se shodnými verzemi (systémový Python neměl opencv/ezdxf): run_all 6/6, test_export_velke 8/8 (očekávání doplněna o README), test_pdf 6/6, test_vecnost ok, test_tile_content 16/16. Nový test přidán do CI (`.github/workflows/testy.yml`). Testy appky v prohlížeči (`nastroje/ci_appka.py`, Playwright) nespuštěny.
