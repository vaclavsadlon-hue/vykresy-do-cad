# 41 – Instalační soubor: MCP pro AutoCAD na jiném PC jedním vložením do Claude Code

**Cíl:** jeden soubor `.md`, který uživatel vloží do libovolného Claude Code. Claude pak sám nastaví MCP server `vykresy-autocad` tak, jak běží na tomto PC: s místními znalostmi, se stylem kanceláře a s učením z práce. Součástí je i doporučení connectoru Desktop Commander, který umí spustit AutoCAD.

## Výsledek
- `NASTAVENI_AUTOCAD_MCP.md` v kořeni projektu, **mimo git** (`.gitignore`). Obsahuje kompaktní styl kanceláře naučený z projektů uživatele, takže nepatří do veřejného repa. Uživateli se předává přímo.
- Postup pro Claude, kroky 0–9:
  1. kontrola Windows a Pythonu (server potřebuje jen standardní knihovnu);
  2. hledání AutoCADu jen v registru (`AcadLocation`) a v `C:\Program Files\Autodesk`, jinak se zeptá uživatele (žádné prohledávání disku);
  3. `git clone --depth 1` veřejného repa do `%USERPROFILE%\VykresyMCP`, nebo varianta se ZIPem;
  4. složka `Dokumenty\Vykresy` + `znalosti`;
  5. registrace přes `<VYKRESY>\.mcp.json` (funguje i v aplikaci, kde chybí příkaz `claude`), volitelně `claude mcp add --scope user`, a pro Claude Desktop JSON;
  6. místní vrstva znalostí: `styl_kancelare.json` (kompaktní, `kancelar.Styl.kompaktni()`, 3,3 kB), `styl-kancelare.md`, `zkusenosti.md` (deník učení), `CLAUDE.md` s povinným zápisem oprav a zvyklostí po práci;
  7. zkouška: znalosti, dva výkresy (bez stylu a se stylem), hladiny, PDF;
  8. Desktop Commander: `cmd /c npx -y @wonderwhy-er/desktop-commander@latest`, spuštění `acad.exe` přes `start_process`, omezení `allowedDirectories`;
  9. předání uživateli.
- Bezpečnostní pravidla jsou přímo v souboru: souhlas s každým stažením a instalací, neměnit SECURELOAD, dialogy AutoCADu ovládá uživatel, žádná hesla.

## Ověření (2026-12-16, na tomto PC, čistá kopie z GitHubu ve scratchpadu)
- Bloky kódu ze souboru se vytáhly do zkušební složky `Vykresy\znalosti`. Server byl spuštěný s proměnnými z kroku 5, komunikace přes JSON-RPC (stdio).
- Výsledky:
  - 30 nástrojů;
  - témata: základní `chyby`, `konvence-pudorysu`, `postup`, `vektorove-pdf` + místní `styl-kancelare`, `zkusenosti`;
  - `nakresli_dwg` synteticky_model → `zkouska.dwg` (5,7 s) a se stylem `zkouska_styl.dwg` (4,2 s);
  - oba výkresy: AUDIT „0 chyb, opraveno 0“, kóty 20/20 asociativní, šrafy 2/2;
  - hladiny se stylem: `01 velmi tlustá plná`, `00 kóty`, `00 popis`, `00 osy`, `00 šrafy`, `DVERE_OKNA`;
  - `tisk_pdf` ok, PNG zkontrolováno (ISOCPEUR, šikmé čárky).
- Registrační dotaz vrátil `C:\terezka\AutoCAD 2027\` dvakrát, proto je v souboru doplněné `Select-Object -Unique`.
- **Neověřeno:** `claude mcp add`, protože tu není CLI `claude` (proto je hlavní cestou `.mcp.json`), a instalace Desktop Commanderu (přes plugin tu nejde připojit, „Connection closed“).

## Pro budoucí práci
- Kdyby uživatel chtěl soubor sdílet veřejně: verze bez stylu kanceláře může být v repu, styl by se pak předával zvlášť.
- MCP server by mohl mít nástroj `zapis_zkusenost` (zápis do místní vrstvy s kontrolou hlavičky). Teď to Claude dělá podle `CLAUDE.md` souborovými nástroji.
