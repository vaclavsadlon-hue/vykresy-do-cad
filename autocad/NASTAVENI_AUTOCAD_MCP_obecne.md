# Nastavení: Claude Code kreslí v AutoCADu (MCP server `vykresy-autocad`)

> **Obecná verze** (z appky Výkresy do CAD). Obsahuje celou instalaci, zkušenosti a učení, ale **bez stylu kanceláře**.
> Styl kanceláře (hladiny, kóty a písmo podle hotových výkresů kanceláře) je v plné verzi souboru pro zaplacené účty,
> nebo si ho vytvoříte sami (krok 6 b).
>
> **Pro uživatele:** tento soubor vložte do Claude Code (přetáhněte ho do okna a napište
> „postupuj podle tohoto souboru“). Claude pak sám:
> - zkontroluje počítač,
> - stáhne MCP server,
> - zaregistruje ho a připraví složku pro výkresy,
> - nahraje do ní základní zkušenosti a zapne učení,
> - všechno vyzkouší.
>
> Na co se vás zeptá:
> - Na souhlas s každým stažením a instalací.
> - Občas na cestu k AutoCADu, když ji nenajde sám.

---

## Pokyny pro Claude Code (proveď kroky 0–9 v tomto pořadí)

Komunikuj s uživatelem **česky** a jednoduše, je to projektant, ne programátor. Po každém kroku krátce řekni, co je hotové.
Postupuj **jen podle tohoto souboru**. Kdyby se podle něj něco nedalo udělat, zastav se a zeptej se.

### Pravidla (platí po celou dobu)
- **Před každým stažením nebo instalací se zeptej** a uveď, co, odkud a jak velké to je. Bez souhlasu nic nestahuj ani neinstaluj.
- **Neprohledávej celý disk.** Hledej jen ve standardních místech, která jsou uvedená níže. Když nic nenajdeš, zeptej se uživatele.
- **Neměň bezpečnostní nastavení AutoCADu** (SECURELOAD, důvěryhodné cesty) ani Windows. MCP server je nepotřebuje.
- **Dialogy AutoCADu** (Otevřít, Uložit jako, přihlášení k účtu Autodesk) ovládá uživatel, ne ty. Výkresy otevírej nástrojem `otevri_v_autocadu`, ten žádný dialog nepotřebuje.
- Nezadávej žádná hesla a nezakládej účty.
- Příkazy spouštěj v PowerShellu. Cesty s mezerami dávej do uvozovek.

### Krok 0 – co bude výsledkem (řekni uživateli)
- `vykresy-autocad` = MCP server s 30 nástroji. Claude přes něj kreslí výkres po krocích jako projektant: osy, zdi s asociativní šrafou, okna a dveře jako bloky, asociativní kóty, místnosti, rozvržení A4–A0, tisk do PDF. Výkres pak upravuje (posun zdi, tloušťka, otvory) a kontroluje kóty.
- Kreslí do **běžícího AutoCADu** (uživatel to vidí a krok vrátí jedním Zpět). Když AutoCAD neběží, kreslí **bez okna** přes `accoreconsole.exe`.
- **Učí se:** zkušenosti a opravy si zapisuje do místní složky znalostí a příště je čte (viz krok 6).
- Tato obecná verze kreslí standardními hladinami serveru. Styl kanceláře jde doplnit později (krok 6 b).
- Volitelně **Desktop Commander**: connector, který umí sám spustit AutoCAD (krok 8).

### Krok 1 – kontrola počítače
1. Systém musí být **Windows** (AutoCAD i COM jsou jen pro Windows). Na jiném systému skonči a vysvětli proč.
2. **Python 3.10 nebo novější:** `python --version`. Server používá jen standardní knihovnu, nic dalšího se neinstaluje.
   - Když Python chybí (nebo se otevře Microsoft Store), nabídni instalaci: `winget install -e --id Python.Python.3.12` (asi 25 MB, python.org). Až po souhlasu. Pak zavři a otevři PowerShell a zkontroluj znovu.
   - Zjisti **plnou cestu** k pythonu: `(Get-Command python).Source`. Když vede do `...\WindowsApps\python.exe`, je to jen zástupce Microsoft Store. Použij skutečnou instalaci, typicky `$env:LOCALAPPDATA\Programs\Python\Python312\python.exe`. Tuto plnou cestu použij v kroku 5.
3. **Git:** `git --version`. Když chybí, v kroku 3 použij variantu se ZIPem.

### Krok 2 – najdi AutoCAD
Potřebná je složka, ve které leží `accoreconsole.exe` (a `acad.exe`). Hledej **jen** tady, v tomto pořadí:
1. Registry: `Get-ItemProperty "HKLM:\SOFTWARE\Autodesk\AutoCAD\*\*" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty AcadLocation -ErrorAction SilentlyContinue | Select-Object -Unique`
2. `Get-ChildItem "C:\Program Files\Autodesk" -Directory -Filter "AutoCAD*" -ErrorAction SilentlyContinue`
3. Když nic nenajdeš, **zeptej se uživatele**. Ve vlastnostech zástupce AutoCADu na ploše je „Cíl“ a jeho složka je ta správná.

Ověř `Test-Path "<složka>\accoreconsole.exe"`. Jde to s AutoCADem 2021 a novějším, ověřeno je to s AutoCADem 2027. AutoCAD LT nemá `accoreconsole` ani AutoLISP, s ním server nefunguje. To uživateli řekni.
Složku si zapamatuj jako `ACAD_DIR`.

### Krok 3 – stáhni server
Cílová složka: **`$env:USERPROFILE\VykresyMCP`**. Nedávej ji do `AppData`. Repozitář je veřejný: `https://github.com/vaclavsadlon-hue/vykresy-do-cad` (asi 5 MB).
- Když složka už existuje, je to aktualizace: `git -C "$env:USERPROFILE\VykresyMCP" pull`. Místní znalosti v kroku 6 jsou jinde, aktualizace je nepřepíše.
- S gitem (po souhlasu): `git clone --depth 1 https://github.com/vaclavsadlon-hue/vykresy-do-cad "$env:USERPROFILE\VykresyMCP"`
- Bez gitu (po souhlasu): stáhni `https://github.com/vaclavsadlon-hue/vykresy-do-cad/archive/refs/heads/main.zip` přes `Invoke-WebRequest` do `$env:TEMP`, rozbal `Expand-Archive` a obsah složky `vykresy-do-cad-main` přesuň do `$env:USERPROFILE\VykresyMCP`.

Server potřebuje z repozitáře složky `autocad\`, `py\` a `docs\`, proto se stahuje celý. Ověř, že existuje `$env:USERPROFILE\VykresyMCP\autocad\mcp_server.py`.

### Krok 4 – složka pro výkresy
Server smí číst a zapisovat jen v povolených složkách. Založ:
```powershell
$V = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Vykresy'
New-Item -ItemType Directory -Force $V, "$V\znalosti" | Out-Null
```
Ověř, kam vede `MyDocuments`. Na některých PC je to OneDrive, i to je v pořádku. Zapamatuj si celou cestu `$V` jako `VYKRESY`.
Když uživatel chce mít výkresy i jinde (třeba složku zakázek na síťovém disku `Z:\Zakazky`), přidej ji v kroku 5 do `VYKRESY_MCP_SLOZKY`, oddělenou středníkem. Server síťové cesty `\\server\...` odmítá, namapované písmeno disku funguje.

### Krok 5 – zaregistruj MCP server
Do `<…>` dosaď skutečné cesty z kroků 1, 2 a 4.

**A) Vždy: soubor `<VYKRESY>\.mcp.json`.** Funguje v aplikaci Claude (záložka Code) i v terminálu. Claude Code server nabídne ke schválení, když se otevře ve složce `<VYKRESY>`. V JSON zdvoj zpětná lomítka a zapiš ho v UTF-8 bez BOM:
```json
{
  "mcpServers": {
    "vykresy-autocad": {
      "type": "stdio",
      "command": "<plná cesta k python.exe>",
      "args": ["<USERPROFILE>\\VykresyMCP\\autocad\\mcp_server.py"],
      "env": {
        "PYTHONUTF8": "1",
        "VYKRESY_ACAD_DIR": "<ACAD_DIR>",
        "VYKRESY_MCP_SLOZKY": "<VYKRESY>",
        "VYKRESY_MCP_ZNALOSTI": "<VYKRESY>\\znalosti"
      }
    }
  }
}
```
Když soubor už existuje a má jiné servery, server `vykresy-autocad` do něj jen přidej.

**B) Navíc, když existuje příkaz `claude`** (`Get-Command claude -ErrorAction SilentlyContinue`): registrace pro uživatele, aby server fungoval v každém projektu. Před spuštěním se zeptej:
```powershell
claude mcp add --scope user vykresy-autocad `
  -e PYTHONUTF8=1 `
  -e "VYKRESY_ACAD_DIR=<ACAD_DIR>" `
  -e "VYKRESY_MCP_SLOZKY=<VYKRESY>" `
  -e "VYKRESY_MCP_ZNALOSTI=<VYKRESY>\znalosti" `
  -- "<plná cesta k python.exe>" "$env:USERPROFILE\VykresyMCP\autocad\mcp_server.py"
```
Kontrola: `claude mcp get vykresy-autocad`. Když už server existuje, nejdřív `claude mcp remove --scope user vykresy-autocad`.

**C) Claude Desktop (chat, ne Code):** do `%APPDATA%\Claude\claude_desktop_config.json` přidej do `"mcpServers"` stejný blok `"vykresy-autocad"` jako v A), jen bez `"type"`. Pak Claude Desktop úplně ukonči i v oznamovací oblasti a spusť znovu. Úpravu souboru ukaž uživateli předem.

### Krok 6 – nahraj to, co už se server naučil, a zapni učení
Naučené věci jsou na dvou místech:
- **Základní znalosti** přišly se serverem v `VykresyMCP\autocad\znalosti\`: postup, konvence půdorysu, převod vektorového PDF, chyby, které se už staly. Nic nekopíruj, server je čte sám.
- **Styl kanceláře a místní zkušenosti** patří do `<VYKRESY>\znalosti`. Tuto vrstvu aktualizace serveru nikdy nepřepíše.

Vytvoř tyto soubory, pokud ještě neexistují. Existující nepřepisuj, jen doplň, co chybí.

**a) `<VYKRESY>\znalosti\zkusenosti.md`** (deník učení, zpočátku prázdný):
```markdown
---
verze: 1
generator: ">=0.3.0"
oblast: obecne
pro: kresleni
---
# Zkušenosti z práce (místní)

| datum | situace | co platí příště |
|---|---|---|
```

**b) Styl kanceláře – v této obecné verzi není.** Nic nevymýšlej a nevytvářej `styl_kancelare.json` ani `styl-kancelare.md` sám. Řekni uživateli, že styl jde doplnit dvěma způsoby:
- stáhnout plnou verzi tohoto souboru v appce Výkresy do CAD (Nastavení → AutoCAD přes Claude Code) s účtem, který má styl kanceláře, a nechat Claude Code udělat krok 6 znovu,
- nebo styl vytvořit z hotových DWG/DXF kanceláře nástrojem `VykresyMCP\nastroje\uceni\uceni.py styl` (potřebuje knihovnu projektů a Python balíček ezdxf, postup je v hlavičce skriptu). Vznikne `styl_kancelare.json`, který se uloží do `<VYKRESY>\znalosti`. Tohle dělej jen na výslovné přání uživatele a instalaci ezdxf nabídni jako ostatní instalace (po souhlasu).

Když už uživatel `styl_kancelare.json` má (třeba z jiného PC), stačí ho zkopírovat do `<VYKRESY>\znalosti`.

**c) `<VYKRESY>\CLAUDE.md`**: pravidla učení. Claude Code je čte, když se spustí v této složce:
```markdown
# Kreslení v AutoCADu přes MCP `vykresy-autocad`

Komunikace česky. Výkresy jsou v této složce, místní znalosti v `znalosti\`.

## Před kreslením
1. Nástroj `znalosti` bez tématu (seznam), pak `postup`, `chyby` a místní `zkusenosti` (a `styl-kancelare`, pokud existuje).
2. U modelu z appky nejdřív blok `popis` (co se nečetlo nedokreslovat).
3. Ve stylu kanceláře kreslit s parametrem `styl` = `znalosti\styl_kancelare.json` (jen když soubor existuje).

## Po práci se uč (povinné)
- Když tě uživatel opraví nebo něco nefungovalo napoprvé: přidej řádek do `znalosti\zkusenosti.md` (datum, situace, co platí příště). Krátce, obecně, bez jmen klientů a adres.
- Zvyklost kanceláře (hladina, kóta, písmo, razítko, umístění popisů) → doplň `znalosti\styl-kancelare.md` (když neexistuje, založ ho s hlavičkou jako `zkusenosti.md`, jen `oblast: styl`).
- Zvyš `verze` v hlavičce souboru, který jsi změnil. Soubory `VykresyMCP\autocad\znalosti\` neměň (přepíše je aktualizace).
- Na konci řekni uživateli jednou větou, co sis zapsal.

## Bezpečnost
- Dialogy AutoCADu ovládá uživatel; výkres otevírej `otevri_v_autocadu`.
- Bezpečnostní nastavení AutoCADu neměnit. Existující DWG nepřepisovat (nový název `_v2`).
```

Kódování všech souborů je UTF-8. V PowerShellu 5.1 zapisuj přes `[IO.File]::WriteAllText(cesta, text, (New-Object Text.UTF8Encoding $false))`, protože `Set-Content` by zapsal jiné kódování.

### Krok 7 – vyzkoušej
1. Řekni uživateli, ať Claude Code **ukončí a spustí znovu**, nejlépe ve složce `<VYKRESY>`: v PowerShellu `cd "<VYKRESY>"` a pak `claude`. Server se načte až v nové relaci. Pak ať napíše: „pokračuj krokem 7 z NASTAVENI_AUTOCAD_MCP.md“.
2. Server musí být připojený: v aplikaci příkaz `/mcp`, v terminálu `claude mcp list` (✓ Connected). Když není, spusť server ručně a přečti chybu:
   `& "<python.exe>" "$env:USERPROFILE\VykresyMCP\autocad\mcp_server.py"` (běží a čeká na vstup, ukonči Ctrl+C).
3. Zavolej nástroje (serveru je 30):
   - `autocad_stav` (jestli AutoCAD běží),
   - `znalosti` musí ukázat základní témata (`postup`, `chyby`, `konvence-pudorysu`, `vektorove-pdf`) i místní `zkusenosti`.
4. Zkušební výkres bez okna:
   - `nakresli_dwg` s modelem `<VykresyMCP>\autocad\priklady\synteticky_model.json`, výstup `<VYKRESY>\zkouska.dwg`;
   - pak `kontrola_dwg`: AUDIT musí být 0 chyb, kóty asociativní.
5. Jen když je v `<VYKRESY>\znalosti` soubor `styl_kancelare.json`: totéž se stylem, `styl` = `<VYKRESY>\znalosti\styl_kancelare.json`, výstup `zkouska_styl.dwg`. Pak `seznam_hladin` musí ukázat hladiny ze stylu.
6. `tisk_pdf` → `zkouska.pdf` (nebo `zkouska_styl.pdf`) a výsledek ukaž uživateli.
7. Když AutoCAD běží: `otevri_v_autocadu` se zkušebním výkresem, ať uživatel vidí výsledek.

Výsledek shrň čísly: AUDIT, počet kót a z toho asociativních, počet šraf. Na PC, kde se postup ověřoval, vyšlo: AUDIT „0 chyb, opraveno 0“, 20 kót, všechny asociativní, 2 asociativní šrafy, asi 5 s na výkres.

### Krok 8 – doporučení: Desktop Commander (spouští AutoCAD sám)
MCP `vykresy-autocad` kreslí do **běžícího** AutoCADu, ale sám ho nespustí. **Desktop Commander** je MCP connector, který umí spouštět programy a pracovat se soubory a terminálem. Claude pak AutoCAD spustí sám a výkres do něj otevře. Nabídni ho uživateli jako doporučení a vysvětli:
- Potřebuje **Node.js LTS**: `node --version`. Když chybí, po souhlasu `winget install -e --id OpenJS.NodeJS.LTS` (asi 30 MB).
- Instalace po souhlasu: `claude mcp add --scope user desktop-commander -- cmd /c npx -y @wonderwhy-er/desktop-commander@latest`. Na Windows je potřeba `cmd /c` před `npx`. Pro Claude Desktop jde nastavit i příkazem `npx @wonderwhy-er/desktop-commander@latest setup`.
- **Jak s ním spustit AutoCAD:** nástroj `start_process` s příkazem `"<ACAD_DIR>\acad.exe"`. Pak počkej, až `autocad_stav` hlásí, že AutoCAD běží (může to trvat i minutu). Teprve potom `otevri_v_autocadu`. Přihlášení k účtu Autodesk a případné dialogy dělá uživatel.
- **Bezpečnost (řekni to uživateli):** Desktop Commander má plný přístup k terminálu a souborům.
  - Doporuč omezit ho na pracovní složky: `set_config_value` s `allowedDirectories` = `["<VYKRESY>", "<ACAD_DIR>"]`.
  - Nech ho ptát se na každý příkaz, tedy nepovolovat mu vše automaticky.
  - Přes Desktop Commander se nikdy nemění nastavení AutoCADu ani Windows.

### Krok 9 – předej uživateli
Napiš krátce a česky:
- kde jsou výkresy (`<VYKRESY>`) a znalosti (`<VYKRESY>\znalosti`),
- jak začít: otevřít Claude Code ve složce `<VYKRESY>` (v aplikaci Claude záložka Code → vybrat složku, v terminálu `cd` a `claude`) a schválit server `vykresy-autocad` a napsat třeba „nakresli půdorys podle tohohle modelu“ (model JSON z appky Výkresy do CAD: Export → Stáhnout model pro AutoCAD),
- že se Claude po každé opravě učí a zapisuje do `znalosti\zkusenosti.md`. Ten soubor jde přenést na další PC,
- že styl kanceláře v této verzi není a jak ho doplnit (krok 6 b),
- jak aktualizovat: „aktualizuj MCP vykresy-autocad podle NASTAVENI_AUTOCAD_MCP.md“ (krok 3, `git pull`, místní znalosti zůstanou),
- výsledek zkoušky z kroku 7 čísly.

---

### Přenos naučeného na další PC
Na původním PC zkopírujte složku `Dokumenty\Vykresy\znalosti`. Na novém PC ji po kroku 4 vložte na stejné místo. Krok 6 existující soubory nepřepíše, takže zůstanou všechny zkušenosti (i styl, pokud ho máte).
