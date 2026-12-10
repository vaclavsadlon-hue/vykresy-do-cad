# Záznam rozhodnutí

Každý řádek: datum · rozhodnutí · důvod · kdo rozhodl · odkaz na zápis.

| Datum | Rozhodnutí | Důvod | Kdo | Zápis |
|---|---|---|---|---|
| 2026-12-07 | Appka v prohlížeči bez instalace | na PC nebyl Python ani Node | Claude (zadání nechal uživatel na mně) | [01](2026-12-07_01_prvni-verze-desktop.md) |
| 2026-12-07 | Skenování telefonem včetně režimu „panorama“ | skenery nejsou, výkresy A3 | uživatel | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | Mobilní appka jako **PWA** | iPhone i Android, bez App Store a Macu | uživatel | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | API klíč Anthropic **v telefonu** (nastavení) | jednoduché, bez serveru | uživatel | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | Výpočty v **Pythonu přes Pyodide 0.28.3** (opencv 4.11, numpy 2.2.5, ezdxf 1.4.5) | stejný kód testovatelný na PC; ezdxf umí HATCH a DIMENSION s bloky | Claude | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | Geometrie se vyrovnává **podle napsaných kót** (nejmenší čtverce) | papír se sráží, ruční kresba je nepřesná | Claude | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | DXF **R2013** místo R12 | R12 neumí šrafy | Claude | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | Nainstalován Python 3.12.10 (winget, uživatelsky) | původní Python 3.14 byl smazaný | uživatel povolil („nainstaluj sám“) | [02](2026-12-07_02_mobilni-architektura-a-jadro.md) |
| 2026-12-07 | Další části běží v samostatných sessions | přání uživatele | uživatel | [README](README.md) |
| 2026-12-07 | Vývojové zápisy se vedou automaticky v `docs/vyvoj/` | přání uživatele | uživatel | [README](README.md) |
| 2026-12-07 | Zápisy jen jako věcný changelog (bez popisu úvah modelu) | pokyn „co jsi zkoušel a proč“ zastavil obě sessions filtrem API `reasoning_extraction` | Claude | [README](README.md) |
| 2026-12-07 | Závazná pravidla čtení, kótování a výstupu v `docs/pravidla-vykresu.md` (ČSN 01 3420, 01 3406, ISO 129-1, 128, 8560; osa zdi uprostřed, ARCHTICK, řetězce musí sedět, nic nevynechat ani nepřidat) | požadavek uživatele na smysluplný a přesný výstup | uživatel / Claude | [pravidla](../pravidla-vykresu.md) |
| 2026-12-07 | Skutečné výkresy uživatele v `testovaci-vykresy/`, mimo git | repozitář je veřejný | Claude | — |
| 2026-12-07 | Detailní čtení, vektorizace 1:1 a skenování ve třech sessions v git worktree | rozsah práce, přání uživatele | uživatel | [README](README.md) |
| 2026-12-07 | Čtení Claudem bez structured outputs: šablona JSON v promptu + kontrola a doplnění v kódu | API odmítlo schéma („compiled grammar is too large“) | Claude | [06](2026-12-07_06_oprava-schematu-ai.md) |
| 2026-12-07 | Nasazení na **GitHub Pages**, veřejné repo `vaclavsadlon-hue/vykresy-do-cad`, e-mail v commitech nahrazen adresou noreply | HTTPS pro kameru v telefonu; uživatel nechtěl zveřejnit e-mail | uživatel | [05](2026-12-07_05_nasazeni-github-pages.md) |
| 2026-12-07 | Projekt pod gitem (`main`), `tests/data/` a výstupy exportu v `.gitignore` | uživatel nainstaloval git; worktree pro paralelní sessions, historie změn | uživatel / Claude | [03](2026-12-07_03_presnost-jadra.md) |
| 2026-12-09 | Účty a cloud přes **Supabase** (Auth, Postgres s RLS, privátní Storage), projekt v EU (eu-west-1), Free plán; přihlášení jménem (`jmeno@vykresy.local`), v appce jen publishable klíč | požadavek uživatele ukládat každý sken a operaci k účtu; bez vlastního serveru | uživatel / Claude | [14](2026-12-08_14_ucty-cloud.md) |
| 2026-12-09 | Účet `terkymamka` zakládá uživatel sám v appce; Claude nezadává hesla ani nevytváří účty | bezpečnost | Claude | [14](2026-12-08_14_ucty-cloud.md) |
| 2026-12-09 | Výchozí čtení zůstává nejpřesnější (Opus 5.5, effort high, důkladné); do výchozího jen bezztrátové úspory (prázdné výřezy, 1 zápis cache, kompaktní JSON, oprava JSON v kódu); dávka, úsporný výstup a střední pečlivost jen volitelně | uživatel: levněji, ale nejpřesnější čtení | uživatel / Claude | [16](2026-12-09_16_levnejsi-cteni.md) |
| 2026-12-10 | Appka jen po přihlášení, jediný účet `terkymamka`; registrace vypnuta, místo ní žádost o přístup se schválením majitelem (Supabase → Add user) a upozorněním e-mailem (Edge Function + Resend, adresa jen v secrets) | požadavek uživatele | uživatel | [18](2026-12-09_18_jeden-ucet.md) |
| 2026-12-10 | Výchozí 1 čtení „důkladné“; po něm nabídka „Dočíst nejistá místa“ (≈ +$0,8), pro důležité výkresy „Přečíst podruhé a sloučit“ | simulace: dočtení −49 % tichých chyb, 2 čtení + dočtení −72 % chyb za 2,3× cenu | Claude | [24](2026-12-09_24_historie-cteni.md) |
| 2026-12-10 | Hlavní cesta focení zůstává nativní fotoaparát (`<input capture>`); stacking z videa ani kalibrace šachovnicí se nedělá | nativní fotka (HDR, vícesnímkové skládání v ISP) je kvalitnější než cokoli z videa; zkreslení se odhadne z okrajů listu | Claude | [22](2026-12-09_22_sken-nejlepsi.md) |
| 2026-12-10 | Výstup DXF = **čisté překreslení podle porozumění** (osy a zdi z řetězců kót, ortogonálně, bloky, skutečné kóty, standardní písmo, šrafy podle materiálu); obtažené tahy ze skenu jen ve vypnuté hladině, sken jako rastrový podklad; nejistá místa potvrzuje uživatel před exportem | výstup obtažením je pro projektanty nepoužitelný (uživatel v AutoCADu) | uživatel | [25](2026-12-10_25_ciste-prekresleni.md) |
