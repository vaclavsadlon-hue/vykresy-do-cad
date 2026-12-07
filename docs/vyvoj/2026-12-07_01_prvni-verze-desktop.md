# 01 – První verze (desktopová webová appka, čisté JS)

**Datum:** 2026-12-07 · **Stav:** nahrazeno (viz [02](2026-12-07_02_mobilni-architektura-a-jadro.md)) · **Soubory:** `index.html`, `css/style.css`, `js/vectorize.js`, `js/ai.js`, `js/export.js`, `js/app.js`, `nastroje/server.ps1`, `Spustit aplikaci.bat`, `NAVOD.md`

## Zadání
Digitalizovat staré ručně kreslené stavební výkresy: naskenovat → přečíst celý projekt → připravit import do AutoCADu. Způsob řešení nechal uživatel na mně.

## Výchozí prostředí
- Prázdná složka, Windows 11, **žádný Python ani Node** (Python se hlásil jen jako odkaz na Microsoft Store).
- Rozhodnutí: appka v prohlížeči bez instalace. Knihovny se načítají z CDN, Claude SDK `@anthropic-ai/sdk@1.12.0` s `dangerouslyAllowBrowser`.

## Postup / pipeline
1. Načtení PDF (pdf.js 4.10.38) nebo obrázku.
2. Úprava skenu: narovnání (projekční profil), ořez, vyrovnání pozadí, práh.
3. Detekce čar: vlastní hledání vodorovných a svislých úseků po řádcích; silné čáry se označily jako zdi.
4. Claude vision se strukturovaným výstupem (`output_config.format` json_schema), dělení na výřezy.
5. Kalibrace měřítka třemi způsoby: z kót, z měřítka a DPI, nebo ručně.
6. Editor (canvas).
7. Export: DXF R12 psaný ručně, skript `.scr` se skutečnými kótami (`_DIMALIGNED`), CSV místností a protokol.

## Problémy během vývoje (vyřešené)
- Náhled prohlížeče neuměl načíst `file://` → vznikl lokální PowerShell server (HttpListener).
- CSS `display:flex` přebíjelo atribut `[hidden]`.
- Vyrovnání pozadí „vybělilo“ plné zdi, protože buňka byla menší než tloušťka zdi.
- Narovnání vždy hlásilo 0°: mřížka vzorkování zvýhodňovala úhel 0 (aliasing histogramu).
- Vodorovná zeď se „přelila“ do svislé, která z ní vycházela. Spojování úseků se teď posuzuje podle delšího z nich.
- Tahy písmen se vyhodnotily jako zdi. Přidal jsem filtr délky a mazání čar uvnitř textů.

## Proč byla tato verze nahrazena
Uživatel ji zkusil na skutečném výkresu a výstup v AutoCADu byl **nevěrohodný**: roztříštěné úseky, z písmen se staly malé obdélníky „zdí“, chyběla souvislost. Hlavní příčiny:
- čáry se zpracovávaly jednotlivě, bez porozumění (co je zeď, okno, kóta),
- rozměry se nevyrovnávaly podle napsaných kót,
- DXF R12 neumí šrafy (HATCH),
- appka nebyla do telefonu, přitom skenery nejsou k dispozici.

## Poučení
- Samotná detekce čar ze skenu na výkres nestačí. Musí se spojit s významem (AI) a s kótami.
- Testovat je potřeba na realistických ručních výkresech, ne na čistých syntetických čarách.
