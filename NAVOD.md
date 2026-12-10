# Výkresy do CAD – návod

Aplikace v telefonu (iPhone i Android) a na počítači, která ze starého ručně kresleného stavebního výkresu
udělá výkres pro AutoCAD (DXF) – se zdmi a šrafami, okny, dveřmi, kótami, texty, místnostmi a razítkem.
Skener není potřeba, stačí fotoaparát telefonu.

## Jak to funguje

| Krok | Co se děje | Kdo |
|---|---|---|
| 1. Sken | fotka listu nebo „průjezd“ telefonem nad výkresem → srovnaný sken v přesném měřítku papíru | telefon (počítačové vidění) |
| 2. Čtení | Claude přečte zdi a materiál podle šrafy, okna a dveře (pant, směr otevírání), kóty (cm, horní index), texty, místnosti, razítko, měřítko a nahlásí nečitelná místa | **Claude AI** |
| 3. Rekonstrukce | zdi a otvory se přichytí na čáry ve skenu, rozměry se dopočítají z kót, ověří se plochy místností | telefon |
| 4. Kontrola | seznam upozornění (klepnutí = přiblížení na místo), oprava textů a kót, přepočítání | **člověk** |
| 5. Export | DXF (AutoCAD 2013+), vyčištěný sken (PNG/JPEG), protokol, volitelně ZIP – sdílení e-mailem, na Disk, WhatsApp…, u velkých odkaz ke stažení | telefon |

Výpočty běží přímo v telefonu (Python v prohlížeči – Pyodide). Na internet jde jen obrázek výkresu
do Anthropic (Claude). Projekty se ukládají v telefonu.

## Instalace do telefonu

Aplikace je webová (PWA) – **neinstaluje se z App Store / Google Play**, ale musí běžet na adrese **https://**
(kvůli kameře). Jednorázově ji nahrajte na bezplatný hosting, např.:

- **GitHub Pages** – nahrát celou složku do repozitáře → Settings → Pages, nebo
- **Netlify Drop** (app.netlify.com/drop) – přetáhnout složku myší.

Nahrávat stačí: `index.html`, `manifest.webmanifest`, `sw.js`, složky `css/`, `js/`, `py/`, `ikony/`
(a `nastroje/test_ai_300dpi.json` pro testovací režim). Složka `tests/` není potřeba.

Pak v telefonu otevřete adresu a:
- **iPhone (Safari):** tlačítko Sdílet → **Přidat na plochu**.
- **Android (Chrome):** menu ⋮ → **Přidat na plochu / Nainstalovat aplikaci**.

**První spuštění** stáhne výpočetní jádro (~30 MB, chvíli trvá – nahoře „jádro: načítám“).
Potom aplikace startuje rychle a skenovat a exportovat jde i bez internetu (čtení Claudem internet potřebuje).

### API klíč (jednorázově)

1. Na <https://console.anthropic.com> → *API Keys* → *Create Key*. Účet musí mít kredit.
2. V aplikaci **Nastavení → API klíč** vložte klíč (`sk-ant-…`) a dejte **Ověřit klíč**.
   Klíč zůstává jen v tom telefonu.

Cena: jeden list A3 = přehled + ~6 výřezů = 7 požadavků; s Claude Opus 5.5 odhadem desítky Kč za list
(levnější je Sonnet 5.5 v Nastavení). Skutečnou spotřebu tokenů ukáže Kontrola po přečtení.

## Skenování

**Vyfotit list** (rychlé, A4/A3): otevře nativní fotoaparát → vyfoťte celý list shora, ať jsou vidět všechny
4 rohy, papír co nejvíc přes celý záběr, bez stínu telefonu. Aplikace najde rohy, vy je případně dotáhnete prstem
(pod prstem je lupa), zvolíte velikost papíru a **Srovnat**.

**Průjezd zblízka** (nejostřejší, pro A3 a větší, drobné kóty):
1. Vyfoťte **celý list** (tlačítko spouště) a potvrďte rohy.
2. Přibližte telefon na zhruba čtvrtinu listu a **pomalu** přejíždějte po kresbě řádek po řádku.
   Velký nápis radí: **Dobře** (zeleně) / **Trochu pomaleji, Přibližte, Oddalte** (žlutě) / **Zpomalte!, Rozmazané** (červeně).
   Telefon držte rovnoběžně s výkresem (při náklonu se ukáže varování). Ostré snímky se ukládají samy (bliknutí).
3. Minimapa vpravo dole ukazuje list: oranžová = kresba ještě nenasnímaná zblízka, zelená = hotovo.
4. **Hotovo – složit** → snímky se složí do jednoho skenu 300 DPI.

Tipy: rovnoměrné denní světlo, list vyrovnat (zatížit rohy), u tmavé místnosti 🔦 Světlo (Android).

**Z galerie / PDF / zálohy:** fotka nebo hotový sken (u skenu tlačítko *Už je srovnaný*), PDF (první strana),
nebo záloha projektu z jiného zařízení.

## Čtení výkresu a když se něco pokazí

- **🔍 Přečíst výkres** pošle list Claudovi po částech (A3 výchozí „důkladné“ = 25 částí). Nechte appku otevřenou
  se zapnutou obrazovkou. **Každá hotová část se hned uloží do telefonu.**
- Když se čtení přeruší (chyba, zhasnutí obrazovky, zavření appky), tlačítko ukáže **⏯ Dokončit čtení (zbývá N)** –
  pošlou se jen chybějící části, hotové se znovu neplatí. Při limitu API (429) appka sama počká a zpomalí.
- Když spadne až výpočet modelu, přečtená data zůstanou – stačí **↻ Přepočítat**. Po pádu kvůli paměti
  (starší iPhone) se příště počítá v úsporném režimu bez vektorizace celé kresby (vypnout jde i v Nastavení).
- Chybové hlášky nezmizí samy. **Nastavení → Protokol chyb → 📤 Poslat / kopírovat** pošle záznam chyb
  (čas, krok, zpráva, HTTP status, request id) e-mailem nebo zprávou – API klíč v něm není.

## Kontrola a oprava

V záložce **Kontrola** je sken s vrstvami (zdi červeně, okna modře, dveře oranžově s pantem, kóty zeleně,
nejisté věci růžově, nečitelná místa vyšrafovaná). Prsty posun a zoom, *Vrstvy* zapínají/vypínají.

- **Upozornění** – co je potřeba zkontrolovat: rozpory v kótách, nečitelná místa, nezařazené čáry, nesedící plochy.
  Klepnutí přiblíží místo na výkrese.
- **Kóty** – nejisté nahoře. Opravte text (např. `31⁵` nebo `315`), hodnota v mm se dopočítá sama, nebo ji zadejte.
- **Texty**, **Místnosti** – oprava přepisu, čísel, ploch.
- Po opravách **↻ Přepočítat**.

## Export do AutoCADu

**Export → Sdílet** pošle 3 soubory: `název.dxf`, `název_sken.png` (nebo `.jpg`), `název_protokol.txt` – nebo jeden `název.zip`.
(Na Androidu Chrome neumí sdílet .dxf ani .zip – ty se uloží do *Stažených souborů*, zbytek se sdílí.)

**Velké výkresy a e-mail.** Nad tlačítkem Sdílet je vidět, jak velká bude příloha a jestli ji schránka přijme
(zelená = projde všude, i do firemní pošty; oranžová = Gmail, Seznam, Outlook, iCloud ano, firemní pošta možná ne;
červená = na jeden e-mail moc). Volby:
- **Obrázek skenu:** *Automaticky* (doporučeno) vybere nejlepší kvalitu, která se vejde do 7 MB. *PNG* = nejlepší kvalita,
  *JPEG* = asi 4× menší, *JPEG 200 DPI* = nejmenší, *Bez obrázku* = jen DXF a protokol.
- **Balení:** *ZIP* zmenší DXF asi 5× a drží DXF a sken pohromadě (rozbalte vše do jedné složky).
- Když je export pořád moc velký, odešle se **po částech** (každé klepnutí na Sdílet = další e-mail),
  nebo s účtem **Poslat odkazem ke stažení** – ZIP se nahraje do vašeho soukromého úložiště a do e-mailu
  se vloží odkaz, který platí 7 dní.

V AutoCADu: obrázek skenu dejte **do stejné složky** jako DXF. Výkres je v mm v měřítku 1:1, kóty a texty jsou nastavené
pro tisk v měřítku výkresu. Hladiny:

| Hladina | Obsah |
|---|---|
| ZDIVO, ZDIVO_SRAFA | obrysy zdí a šrafy podle materiálu |
| OKNA, DVERE | okna, dveře s obloukem otevírání |
| KOTY | skutečné kóty (DIMENSION) |
| TEXT, MISTNOSTI, RAZITKO | texty, popisy místností s plochou, razítko |
| SCHODY, SYMBOLY, OSY, SKRYTE, CARY_OSTATNI | ostatní kresba |
| **KONTROLA** | značky míst ke kontrole (vypněte po kontrole) |
| PODKLAD_NEZARAZENO, PODKLAD_CARY | čáry ze skenu, které nic nevysvětlilo / všechny (vypnuté) |
| SKEN | sken jako podklad |

## Na počítači

Dvakrát klikněte na **`Spustit aplikaci.bat`** (běží na http://localhost:8765, okno nechte otevřené).
Kamera na počítači není potřeba – použijte *Z galerie / PDF*.

## Pro vývoj / testy

- `Nastavení → Testovací režim` použije místo Claude uložený vzorový výstup (`nastroje/test_ai_300dpi.json`,
  vyrobí `python nastroje/vyrob_test_ai.py` z `tests/fake_ai.py`).
- `Nastavení → Simulace průjezdu` přehraje snímky z `tests/data/sweep/`, `Testovací fotka` načte `tests/data/foto.jpg`.
- Jádro: `py/vykresy/` (scan, linework, reconstruct, dxfout); rozhraní pro appku `py/vykresy/api.py`.
  Při změně `.py` zvyšte `PY_VERSION` v `js/worker.js` a `VERSION` v `sw.js`.
- Ikony: `python nastroje/vyrob_ikony.py`.
- Testy čtení bez API v prohlížeči: `nastroje/test_cteni.html` (slučování výřezů), `nastroje/test_odolnost.html`
  (429/529, výpadky, neplatný JSON, přerušení a navázání), `nastroje/test_tok.js` (celý tok se skutečným Pyodide –
  spustit v otevřené appce, viz hlavička souboru).
