# 2026-12-09 · 15 · Vzhled appky (design systém, světlý/tmavý režim, ikony)

Vedlejší session, větev `claude/vzhled-appky-5e47fa`. Sdílené soubory (`ROZHODNUTI.md`, `DALSI_PRACE.md`, `README.md`) jsem neupravoval – podklady pro ně jsou na konci.

## Cíl
Mobilní PWA má vypadat moderně, čistě a příjemně na oči: jednotný design systém, světlý i tmavý režim, velké dotykové plochy, jednotné ikony místo emoji. Žádná změna logiky, všechna `id` zůstávají.

## Výsledné řešení

### Motiv
Modrotisk a kreslicí fólie. Jediný výrazný prvek je navy „modrotiskový“ pruh s milimetrovou mřížkou (horní lišta a hlavní dlaždice „Vyfotit list“ / „Sdílet“). Všechno ostatní je klidné: světle chladná plocha, bílé karty, jedna modrá pro akce. Značka v liště = výkresový rám s razítkem vpravo dole (čisté CSS).

### Soubory
| Soubor | Změna |
|---|---|
| `css/style.css` | Přepsán. Design systém v CSS proměnných: barvy s rolemi (`--c-bg`, `--c-surface`, `--c-ink`, `--c-muted`, `--c-line`, `--c-brand`, `--c-primary`, `--c-accent`, `--c-ok/warn/bad/info` + `-soft`), typografie (`--fs-*`, `--fw-*`, systémová písma – offline), rozestupy (`--sp-*`, mřížka 4 px), zaoblení (`--r-*`), stíny (`--sh-1..3`), pohyb (`--ease`, `--t-*`), `--tap: 44px`, safe-area (`--safe-*`, `--gutter`). Stavy hover / active / focus-visible / disabled u tlačítek, polí, dlaždic, záložek. |
| `css/ikony.css` | Nový, generovaný. 36 ikon jako inline SVG v CSS masce (`data-icon="…"`), kreslí se barvou textu. |
| `nastroje/vyrob_ikony_ui.py` | Nový. Zdroj ikon (mřížka 24×24, tah 1,8 px, kulaté konce) → `css/ikony.css`. Ikonu přidat = doplnit do `ICONS` a spustit skript. |
| `index.html` | Emoji → `data-icon`. Domů: hlavní dlaždice `.bigbtn.hero` + ostatní způsoby skenování ve skupině `.group` (řádky s šipkou). Export: Sdílet jako hero, stahování ve skupině. Nastavení: hlavičky karet s ikonou. Účet: úvod s ikonou, avatar. Detailní sken: číslované kroky `.step-n`. `theme-color` pro světlý i tmavý režim, `color-scheme`. Toast má `role="status"`. Odkaz na `css/ikony.css?v=1`, `style.css?v=2`. |
| `js/app.js` | Jen UI: ikona tlačítka Přečíst (`search` / `resume`), akce v chybových dialozích dostávají `icon`, ikonová tlačítka v seznamech (`target`, `x`, `trash`, `cloud-up`) s `aria-label`, štítky projektů a čip cloudu s ikonou (`user` / `cloud-up` / `cloud-off` / `cloud-check`), prázdný stav projektů. Texty bez emoji (testy hledají slova regexem, např. `/Přepočítat/`, `/Dokončit čtení/` – zůstávají). |
| `js/errlog.js` | Akce dialogu: `a.icon` → `data-icon`; Kopírovat → po úspěchu ikona `check`. |
| `js/multishot.js`, `js/sweep.js` | Texty tlačítek bez emoji, ikona se přepíná přes `dataset.icon` (Pauza ↔ Pokračovat, Vyfotit část ↔ Všechny části nafoceny). Z toastů pryč `⚠`. |
| `sw.js` | `VERSION = 'v10-2026-12-09-vzhled'`, do `APP_FILES` přidán `css/ikony.css`. |

### Ikony – proč CSS maska, ne `<svg>` v HTML
JS na řadě míst přepisuje `textContent` tlačítek (Přečíst, Pauza, Vyfotit část, Kopírovat). Vložené `<svg>` by se tím smazalo. Ikona jako `::before` s `mask: url("data:image/svg+xml,…")` přepsání textu přežije, barví se `currentColor` (sedí ve světlém i tmavém režimu i na barevných tlačítkách) a nepotřebuje žádný soubor ani CDN.

### Režimy
- Výchozí podle `prefers-color-scheme`. Vynutit jde `<html data-theme="light">` nebo `"dark"` (tmavé hodnoty jsou v CSS dvakrát – v media query a pro `data-theme`).
- Kamera, průjezd a rohy jsou vždy tmavé (nad obrazem).
- `prefers-reduced-motion`: animace a přechody se vypnou; spinner se jen zpomalí (je to informace, že práce běží).
- Safe-area: lišta nahoře, spodní navigace, celoobrazovkové režimy, dialogy i boční okraje (`--gutter` = max(16 px, inset)).

### Dotykové plochy
Tlačítka min. 44 px (`--tap`), ikonová tlačítka v seznamech 44×44, ovládání průjezdu 52 px, spoušť 78 px, položky spodní navigace 62 px vysoké.

### Opravy, na které jsem při tom narazil (CSS)
- **Horní lišta při delším posunu odjížděla.** `html, body { height: 100% }` utínalo `position: sticky`. Teď `body { min-height: 100% }`. Ověřeno: po posunu o 806 px má lišta `top = 0` (předtím −48).
- **`.warn` kolidovalo.** Třída `warn` je na položce upozornění i na čipu a ukazateli rychlosti; styl karty upozornění se lepil i na čip. Teď je karta jen `#listWarn > li.warn`.
- **Text čipu stavu jádra byl zelený na zeleném** (`.ok` barvilo text). Čipy mají vlastní barvy a tečku stavu.
- Dlouhý stav jádra („Načítám numpy a OpenCV“) roztahoval lištu a lámal název; čipy mají max. šířku s výpustkou, pod 400 px ukazuje čip cloudu jen ikonu.

## Ověření
- **Server:** port 8765 držel server jiné session (jiná složka), proto jsem si do `.claude/launch.json` dočasně přidal `app-vzhled` na 8766 – **necommitováno**, vráceno.
- **Snímky:** vlastní CDP klient v PowerShellu (`ClientWebSocket` → headless Chrome, `Emulation.setDeviceMetricsOverride` + `setEmulatedMedia prefers-color-scheme`) a pomocná stránka `_snimky.html` (necommitovaná, v `.git/info/exclude`), která v iframe naplní ukázkové projekty, otevře obrazovku, dialog nebo průběh. 32 snímků před i po: 12 obrazovek × mobil 375×812 × světlý/tmavý + 4 obrazovky × tablet 820×1180 × světlý/tmavý. Obrazovky: domů (s projekty, s účtem i bez), přihlášení, účet přihlášený, kontrola s upozorněními, export, nastavení, detailní sken, průjezd – přehled i sledování se šipkou, chybový dialog, průběh čtení, toast.
- **Živý tok v prohlížeči (mobil 375×812, `?cloud=fake`, testovací režim):** testovací fotka → rohy → srovnání → čtení (simulovaný výstup AI) → kontrola: 5 upozornění, 20 kót, 5 textů, 4 místnosti → export: DXF 1 397 entit, kontrola souboru 0 chyb. Simulace průjezdu: přehled → rohy → sledování („Zpomalte!“, „Rozmazané…“, minimapa, pokrytí 21 %), Pauza ↔ Pokračovat přepíná text i ikonu, zrušení vrací domů. Testovací data (`tests/data/`, gitignorovaná) jsem na test zkopíroval z hlavní složky a pak smazal.
- **Konzole:** po čistém načtení a projití všech obrazovek bez chyb. Během testu se objevily jen chyby testovacích dat (404 na `tests/data/foto.jpg` před zkopírováním, 404 na volitelný `tests/data/real/list_realny.jpg`, na který simulace průjezdu nejdřív zkouší sáhnout) a `navigator.vibrate` blokované kvůli skriptovaným klikům bez gesta – nic z toho nesouvisí se vzhledem.
- **ID:** seznam všech `id` v `index.html` před a po je shodný (142).
- **Python:** nezměněn, `tests/run_all.py` proto nespouštěn (podle zadání).

## Podklady pro hlavní session
- **ROZHODNUTI.md:** ikony jako CSS maska s inline SVG (`data-icon`), generované `nastroje/vyrob_ikony_ui.py`; žádné emoji v UI. Motiv modrotisk, systémová písma (offline, bez stahování fontů). Režim podle systému + `data-theme` pro vynucení.
- **DALSI_PRACE.md:**
  - Přepínač režimu (Systém / Světlý / Tmavý) v Nastavení – stačí nastavit `document.documentElement.dataset.theme` a uložit do `settings`.
  - Barvy kreslení v kanvasu (`review.js`, minimapa, schéma v `multishot.js`) zůstaly původní; v tmavém režimu by šly sladit s tokeny.
  - `#expSummary` je v HTML s třídou `muted` napevno; vzhled se teď řídí přes `:has(b)` (iOS 15.4+). Čistší by bylo, kdyby `renderExport()` třídu přepínal.
  - Supabase SDK se dál načítá z CDN (`index.html`) – mimo rozsah této session.

## Doplněk hlavní session při sloučení (2026-12-09)
- Horní lišta: název „Výkresy do CAD“ se na 375 px zkracoval na „Výkresy d…“. `css/style.css`: `.topbar h1` má `flex: 1 0 auto` (nezkracuje se), čipy `flex: 0 1 auto; min-width: 0`; do 480 px je čip účtu jen ikona a čip jádra po načtení jen tečka (text v `title`); pod 340 px se název smí zkrátit. Předchozí pravidlo `font-size: 0` pro čip účtu nefungovalo, protože ho přebíjelo pozdější `.chip`.
- Ověřeno v prohlížeči 375×812, světlý i tmavý režim, konzole bez chyb. `sw.js` v11, `style.css?v=3`.
