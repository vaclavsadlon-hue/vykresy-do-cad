# Návod: DWG nakreslené přímo AutoCADem (pro projektanta)

Technický popis pro vývoj je v [README.md](README.md). Tady je jen to, co potřebujete u počítače.

## Co to umí
AutoCAD si výkres **nakreslí sám svými příkazy**, jako by ho kreslil člověk, a uloží DWG:
- zdi jako uzavřené obrysy se šrafou, která drží se zdí,
- okna a dveře jako bloky s označením a rozměry,
- **kóty, které se po úpravě zdi samy přepočítají**,
- popisy místností, osy s kroužky,
- list s rámem, razítkem a výřezem připravený k tisku (rozvržení „A3 1-100“ apod.).

## Čím se liší od DXF z telefonu

| | DXF z telefonu | DWG nakreslené AutoCADem |
|---|---|---|
| kde vzniká | v telefonu | na počítači s AutoCADem |
| kóty se po protažení zdi přepočítají | ne | ano |
| zdi, šrafy, bloky, rozvržení | ano | ano |
| co potřebujete | nic navíc | AutoCAD a jednorázovou přípravu |

> **Odkud vzít model výkresu.** V appce v telefonu otevřete **Export** a stiskněte **Stáhnout model pro AutoCAD (JSON)**
> (model je i v ZIPu jako `…_model.json`). Soubor si pošlete do počítače a nechte z něj AutoCAD nakreslit DWG
> (postup níže: `python autocad\nakresli.py model.json vystup.dwg --kontrola`).
> Nejistá místa, která jste v appce potvrdili, mohou být v modelu zatím ještě vedená jako nepotvrzená – v DWG je pak uvidíte
> ve vypnuté hladině KONTROLA.

## Co je potřeba (jednou)
- Počítač s Windows a **AutoCADem 2027**.
- **Python 3.12** (zdarma, nic dalšího se do něj neinstaluje).
- Složka s tímto projektem v počítači.

Appka hledá AutoCAD ve složce `C:\terezka\AutoCAD 2027`. Pokud ho máte jinde, řekněte jí to před kreslením
(upravte cestu):
```powershell
$env:VYKRESY_ACAD_DIR = "C:\Program Files\Autodesk\AutoCAD 2027"
```

## Nakreslit ukázkový výkres
1. Otevřete složku projektu, klikněte pravým tlačítkem do prázdného místa a zvolte **Otevřít v terminálu**.
2. Vložte a spusťte:
```powershell
python autocad\nakresli.py autocad\priklady\synteticky_model.json "$HOME\Desktop\pudorys.dwg" --kontrola
```
3. Počkejte pár sekund. AutoCAD běží na pozadí, neukáže žádné okno.
4. Na ploše bude `pudorys.dwg`. Otevřete ho dvojklikem.

Pro vlastní model nahraďte cestu k ukázce cestou ke svému souboru.

Na konci výpisu je kontrola: kolik kót a šraf je „asociativních“ (to znamená, že se hýbou spolu se zdí) a zda
AutoCAD v souboru našel chyby (správně 0).

### Ve stylu kanceláře
Přidejte `--styl` a cestu ke stylu kanceláře (vytvoří ho `python nastroje\uceni\uceni.py styl`):

```powershell
python autocad\nakresli.py model.json "$HOME\Desktop\pudorys.dwg" --kontrola --styl projekty-uceni\_knihovna\styl_kancelare.json
```

Výkres pak má hladiny kanceláře (názvy, barvy, typy a tloušťky čar), kótovací styl podle měřítka (M50 pro 1:50,
M100 pro 1:100) a písmo ISOCPEUR. Model z telefonu, kde byl styl nahraný v Nastavení, ho nese s sebou a `--styl`
pak není potřeba (`--styl ""` ho vypne). V MCP serveru: parametr `styl` u `novy_vykres` a `nakresli_dwg`
(`true` = styl z `projekty-uceni\_knihovna`); další kroky do výkresu ho drží samy.

## Co po otevření zkontrolovat
- Záložka **rozvržení** dole (například „A3 1-100“): vypadá list, jak čekáte?
- Několik kót porovnejte s původním výkresem. Kóta ukazuje to, co je opravdu nakreslené, takže se od zapsaného
  čísla může o pár milimetrů lišit (například 9631 místo 9630).
- Výškové kóty a popisy se někdy překrývají, posuňte je.
- Kóty, které neleží na rohu zdi, se při protažení nepřepočítají.
- Hladiny `KONTROLA` a `VYREZY` se netisknou.

## Obrázek původního výkresu pod DWG
DWG od AutoCADu obrázek neobsahuje. Chcete-li ho pod výkresem mít, použijte pomocníka `název_sken_pripojit.scr`
z exportu z telefonu, nebo příkaz **IMAGEATTACH** (viz hlavní návod).

## Úpravy v hotovém výkresu
- **Posunout zeď:** příkaz `STRETCH` (protáhnout), vyberte konec zdi oknem zprava doleva. Kóty se přepočítají.
- **Jiné okno:** vyměňte blok okna za jiný (například `OKNO_1200x450` za `OKNO_1800x450`).
- **Tisk:** přepněte na rozvržení a dejte tisk. Papír a styl (černobíle) jsou nastavené.

## Když něco nejde
- Hláška, že se nenašel AutoCAD: nastavte cestu (viz výše).
- Příkaz `python` neexistuje: nainstalujte Python 3.12 a terminál otevřete znovu.
- Jiný problém: pošlete vývojáři celý text, který se v terminálu vypsal.

## Pro pokročilé
Claude v počítači umí kreslit a kontrolovat DWG i sám (takzvaný MCP server) a kreslit přímo v otevřeném
AutoCADu. Postup je v [README.md](README.md).
