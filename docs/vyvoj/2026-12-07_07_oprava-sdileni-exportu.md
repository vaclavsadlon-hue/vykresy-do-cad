# 07 – Oprava sdílení exportu (e-mail bez příloh)

**Datum:** 2026-12-07 · **Stav:** opraveno a nasazeno, čeká na test v telefonu

## Problém
Uživatel na iPhonu: Export → „Sdílet / odeslat“ → e-mail, v e-mailu nebyla žádná příloha.

## Příčiny (`js/app.js`, funkce `share`)
1. Mezi klepnutím a `navigator.share()` se několik sekund generoval DXF a PNG (Pyodide). iOS Safari povolí sdílení souborů jen bezprostředně po klepnutí uživatele (transient activation).
2. DXF měl typ `application/dxf`. Ten iOS i Android Chrome v `canShare({files})` odmítnou, takže kód spadl do náhradní větve (stažení přes `<a download>`, které v PWA na iPhonu nic neuloží).
3. Sdílelo se s `title`. Mail na iPhonu pak někdy vloží jen text bez souborů.

## Řešení
- `prepareExport()`: soubory se vygenerují hned při otvření obrazovky Export (`show('export')`). `exportFresh()` hlídá, že odpovídají aktuálnímu projektu a nejsou po úpravě (`dirty`).
- `share()`:
  - Mezi klepnutím a `navigator.share()` už nečeká. Když soubory ještě nejsou připravené, připraví je a požádá o druhé klepnutí.
  - DXF se sdílí jako `application/octet-stream`, záložně `text/plain`.
  - Pořadí pokusů je [DXF, PNG, TXT] → jen DXF.
  - Sdílí se bez `title`/`text`.
- Když telefon `.dxf` sdílet neumí (Android Chrome), DXF se stáhne do Stažených, PNG a protokol se sdílí a hláška řekne, kde DXF najít.
- Proti staré verzi z mezipaměti: `js/app.js?v=2`, `sw.js` `VERSION = 'v3-2026-12-07c'`.

## Ověření (náhled na localhost, testovací režim)
Na PC jsem simuloval iPhone (`canShare` a `share` přijmou vše a zaznamenají soubory). Tok: testovací fotka → rohy → testovací čtení → Export.
- Soubory se připravily automaticky: DXF 272 entit, audit 0 chyb.
- Jedno klepnutí na „Sdílet / odeslat“ předalo 3 soubory: `….dxf` (application/octet-stream, 146 539 B), `…_sken.png` (3 976 438 B), `…_protokol.txt` (1 437 B). Konzole bez chyb.
- Na skutečném iPhonu a Androidu netestováno.

## Otevřené / jak navázat
- Ověřit na iPhonu (Mail, Gmail, WhatsApp) a na Androidu (stažení DXF + sdílení zbytku).
- PNG skenu má ~4 MB. Kdyby některá pošta přílohy omezovala, zvážit JPEG nebo zmenšení.
