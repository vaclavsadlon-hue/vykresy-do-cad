# 21 – Export velkých projektů e-mailem

**Datum:** 2026-12-09 · **Větev:** `claude/export-velke-8ab35f` · **Stav:** hotovo a otestováno na PC, čeká na test v telefonu

## Cíl
Export z appky musí jít poslat e-mailem i u velkých výkresů (A1/A0, sken 600 DPI) a schránka ho musí přijmout.
Oprava ze zápisu 07 („e-mail bez příloh“) zůstává: soubory se připraví při otevření obrazovky Export,
`navigator.share()` se volá hned po klepnutí, DXF jako `application/octet-stream`, bez `title`/`text`.

## Limity (ověřeno na webu 2026-12-09)

| Služba | Limit | Pozn. |
|---|---|---|
| Gmail (osobní) | odeslat 25 MB, přijmout 50 MB | nad 25 MB vloží odkaz na Disk; Enterprise Plus od 2/2026 50/70 MB |
| Outlook.com / Hotmail | 25 MB | celá zpráva; odkazy z OneDrive do 2 GB se nepočítají |
| iCloud Mail | 20 MB | s Mail Drop až 5 GB (odkaz platí 30 dní) |
| Exchange Online (Microsoft 365) | odeslat 35 MB, přijmout 36 MB | správce může zvýšit až na 150 MB |
| Exchange on-premise (firemní) | výchozí 10 MB | limit je **včetně base64** |
| Seznam Email | 15–25 MB | oficiální údaj v nápovědě (o-seznam.cz/napoveda/email) nenalezen; zdroje 2005–2018 uvádějí 13, 15 a 25 MB |
| base64 | +33 % | + zalomení řádků po 76 znacích; 10 MB souboru ≈ 13,7 MB zprávy |

**Web Share API** (zdrojový kód Chromia, `share_service_impl.h/.cc`, Android `ShareServiceImpl.java`):
- max. **10 souborů**, max. **50 MiB** (Blink součet, Android na soubor),
- povolené přípony jen obrázky, audio, video, PDF, text, HTML, CSV (41 položek). **`.dxf` ani `.zip` nejsou povolené**,
- povolené MIME: 28 typů, **`application/octet-stream` ani `application/zip` mezi nimi nejsou**. Musí projít přípona i typ,
- odmítnutí = `NotAllowedError`.
→ Android Chrome DXF ani ZIP nesdílí nikdy; jediná cesta je stažení do zařízení (nebo odkaz).

**iOS Safari:** veřejný seznam typů ani limit velikosti neexistuje (W3C: prohlížeč smí odmítnout podle velikosti).
Ze zápisu 07: DXF jako `application/octet-stream` iPhone přijme. ZIP na iPhonu zatím neověřený (kód zkusí `application/zip`, pak `application/octet-stream`).

## Naměřené velikosti

DXF a komprese (zlib úroveň 6 v ZIP):

| Soubor | DXF | v ZIP | poměr |
|---|---|---|---|
| syntetický výkres (testy) | 0,51–0,64 MB | 0,10–0,12 MB | 18–20 % |
| reálný výkres A3 | 1,68 MB | 0,30 MB | 18 % |
| odhad A1 (4× plocha A3) | ~6,7 MB | ~1,2 MB | |
| odhad A0 (8× plocha A3) | ~13 MB | ~2,4 MB | |

Vyčištěný sken (šedotón, `normalize`); PNG se v ZIP už nezmenší (~100 %):

| List | Rozměr px | PNG | JPEG q85 | JPEG q70 | JPEG 200 DPI q80 |
|---|---|---|---|---|---|
| syntetický A3 300 DPI | 4961×3508 | 6,9 MB | 1,6 MB | 0,9 MB | 0,5 MB |
| reálný A3 300 DPI | 4620×3267 | 7,7 MB | 2,3 MB | 1,5 MB | 0,9 MB |
| reálný A3 více fotek 300 DPI | 4961×3508 | 9,5 MB | 2,0 MB | 1,1 MB | 0,5 MB |
| reálný A3 více fotek 400 DPI | 6614×4677 | 16,1 MB | 3,6 MB | 2,0 MB | 0,5 MB |
| reálný A3 více fotek 600 DPI | 9921×7016 | **31,6 MB** | 7,9 MB | 4,8 MB | 0,5 MB |
| syntetický A1 600 DPI (test) | 19840×14028 | 27,8 MB | 32,5 MB* | | 1,7 MB (300 DPI: 7,5 MB) |

\* syntetický list zvětšený bez vyhlazení – ostré hrany JPEGu nesvědčí; reálné skeny dávají JPEG ~4× menší než PNG.

Záloha projektu (`_zaloha.json`): srovnaný list PNG v base64 (+33 %) + JSON → u A3 300 DPI ~9–10 MB, u 600 DPI ~40 MB.
Do e-mailu se nehodí; je to soubor pro přenos do jiného zařízení (stahuje se, nesdílí). Beze změny.

Před změnou: export = DXF + PNG v plném rozlišení. U skenu 600 DPI přes 33 MB → neprošel by nikam kromě iCloud Mail Drop.

## Řešení

### Python – `py/vykresy/balik.py` (nový, čisté funkce)
- `SAFE_B = 7 MB` (projde všude, i Exchange 10 MB po base64), `MAX_B = 14 MB` (iCloud 20 MB po base64; Gmail, Outlook, Seznam 25 MB).
- `mail_size()` (base64 + zalomení + hlavičky), `verdict()` → `ok` / `big` / `too_big`.
- `encode_image()` PNG/JPEG s volitelným zmenšením na cílové DPI (vrací přesný rozměr v px).
- `choose_image(mode)`: `png`, `jpg` (q85), `jpg_small` (200 DPI, q80), `none`, `auto` = PNG → JPEG plné rozlišení → JPEG 300 DPI (sken nad 300 DPI) → JPEG 200 DPI, první, který se vejde do rozpočtu.
- `make_zip()`: DXF a protokol komprimované, PNG/JPEG jen uložené (`ZIP_STORED`, šetří čas a paměť).
- `split_parts()`: rozdělení do co nejméně e-mailů pod `MAX_B`, DXF vždy v první části.

### Python – `py/vykresy/api.py`
- Nový příkaz `c_export_package(name, image, pack, budget_b)`: DXF + obrázek + protokol (+ ZIP) najednou. Binární výstup = soubory za sebou, offsety v `files`. Vrací i `share` (co se sdílí), `total`, `mail`, `verdict`, `parts`.
- DXF dostane název a **skutečný rozměr** přiloženého obrázku → podklad v AutoCADu má stejnou velikost i u zmenšeného JPEGu (ezdxf přepočítá velikost pixelu; ověřeno testem, odchylka < 1 %).
- `_protocol()` uvádí skutečný název obrázku (nebo že je export bez obrázku). `c_export` a `c_sheet_png` zůstávají.

### JS
- `js/app.js` (jen blok exportu):
  - volby **Obrázek skenu** a **Balení** (uloží se do `localStorage` `vykresy.export`), po změně se export hned znovu připraví (do cloudu se znovu neukládá, model je stejný),
  - rámeček s velikostí přílohy, velikostí v e-mailu a verdiktem (zelená / oranžová / červená) **před odesláním**; velikost je i na tlačítku Sdílet,
  - `share()`: sdílí aktuální část; u více částí každé klepnutí = další e-mail („část 1 z 2“). Co telefon sdílet neumí (Android: `.dxf`, `.zip`), se stáhne a zbytek se sdílí. Zachováno: žádné čekání mezi klepnutím a `share()`, `application/octet-stream`, bez `title`,
  - **Stáhnout vše jako ZIP**,
  - **Poslat odkazem ke stažení (platí 7 dní)** – jen s účtem: ZIP se nahraje, vznikne podepsaný odkaz, pak „Sdílet odkaz“ (text s odkazem, bez souborů → funguje i na Androidu) nebo „Kopírovat“. Dvě klepnutí kvůli user gesture na iOS (nahrávání trvá).
- `js/cloud.js`: `shareLink(p, file, days)` – nahraje do `<user>/<projekt>/odkazy/…` (soukromý bucket `vykresy`, limit 50 MB) a vrátí `createSignedUrl` s expirací a `download` názvem; testovací backend vrací `blob:` URL. `saveExport` přeskočí chybějící obrázek.
- `js/worker.js`: `balik.py` v `PY_FILES`, `PY_VERSION`, `export_package` čeká na ezdxf.
- `index.html`, `css/style.css`: volby, rámeček velikosti, box odkazu.
- **Knihovna ZIP:** žádná nová – použitý `zipfile` ze standardní knihovny Pythonu v Pyodide (offline, bez CDN). fflate tedy není potřeba.
- Verze (po sloučení s main 2026-12-10, kde už byla stejná čísla): `sw.js` `v15-2026-12-10-export-velke` + `py/vykresy/balik.py` v `APP_FILES`; `PY_VERSION` `2026-12-10-export-velke`; `app.js?v=10`, `cloud.js?v=3`, `pyrt.js?v=8`, `worker.js?v=13`, `style.css?v=5`.
- `NAVOD.md`: odstavec o velkých výkresech.

### Slepé uličky
- ZIP pro Android nepomůže – Chrome `.zip` sdílet nedovolí stejně jako `.dxf`. Přejmenování na `.txt` by prošlo, ale příjemce by musel soubor přejmenovat → zamítnuto.
- `confirm()` před velkým sdílením zamítnut – na iOS by spotřeboval user gesture a sdílení by zase přišlo bez příloh. Upozornění je proto stále vidět nad tlačítkem.
- JPEG vždy menší než PNG neplatí (syntetický list zvětšený bez vyhlazení) → `auto` zkouší postupně a bere první, co se vejde.

## Testy
- `tests/test_export_velke.py` – **8/8**: čisté funkce; PNG export (DXF audit 0 chyb, IMAGE odkazuje na správný soubor a rozměr); ZIP jde otevřít (`testzip`), obsahuje 3 soubory, DXF z něj audit 0 chyb, DXF v ZIP < 30 %; JPEG 200 DPI má stejnou velikost podkladu ve výkrese; bez obrázku; `auto` pod 7 MB; A1 600 DPI pod limitem; rozdělení.

  | obrázek | balení | skutečně | přílohy | v e-mailu | verdikt |
  |---|---|---|---|---|---|
  | png | soubory | PNG 300 DPI | 10,78 MB | 14,76 MB | big |
  | png | zip | PNG 300 DPI | 10,37 MB | 14,20 MB | big |
  | jpg | soubory | JPEG 300 DPI | 2,38 MB | 3,26 MB | ok |
  | jpg | zip | JPEG 300 DPI | 1,97 MB | 2,70 MB | ok |
  | jpg_small | zip | JPEG 200 DPI | 0,52 MB | 0,72 MB | ok |
  | auto | auto | JPEG 300 DPI | 2,38 MB | 3,26 MB | ok |

  (syntetický list má zašuměné pozadí, PNG je proto větší než u reálného skenu.)
- **Prohlížeč** (`?cloud=fake`, testovací režim, dočasná konfigurace v `launch.json` na portu 8775 – 8765 držela jiná session; konfigurace vrácena): testovací fotka → srovnání → testovací čtení → Export. Soubory se připravily samy, `auto` = PNG 229 DPI, 4,5 MB, zelená.
  - simulace iPhonu: jedno klepnutí → 3 soubory (`.dxf` octet-stream 525 670 B, `.png` 3 976 438 B, `.txt`), bez title,
  - simulace Androidu (pravidla z Chromia): DXF stažen, PNG + TXT sdíleny, hláška s nabídkou odkazu,
  - ZIP: iPhone sdílí `application/zip` 4 080 205 B, Android stáhne; ZIP rozebrán v prohlížeči (DXF deflate 102 kB z 526 kB, PNG uložený, TXT), DXF z něj přes `check_dxf` – audit 0 chyb, 0 oprav, 1 IMAGE,
  - odkaz: nahrání do testovacího cloudu, odkaz vrací 4 080 205 B, „Sdílet odkaz“ předá text s odkazem a datem platnosti,
  - JPEG 200 DPI: 1,0 MB; bez obrázku: 0,5 MB a tlačítko obrázku zakázané; simulované 2 části: tlačítko „část 1 z 2“ → DXF + TXT, „část 2 z 2“ → sken,
  - konzole bez chyb.
- `tests/run_all.py`: **PASS 6/6** (před sloučením; DXF 549 kB, audit 0). Testovací data `tests/data` (mimo git) zkopírována z hlavní složky.
- **Po sloučení s main** (povinné přihlášení, know-how čtení): konflikty jen ve verzích a v exportu `cloud.js` (`requestAccess` + `shareLink`). Znovu: `test_export_velke.py` 8/8, prohlížeč (port 8791, přihlášený testovací účet) – iPhone 3 soubory, Android DXF stažen + zbytek sdílen, ZIP 4 080 425 B, odkaz vrací stejný ZIP, konzole bez chyb; `run_all` viz commit.

## Co musí uživatel ověřit v telefonu
1. **iPhone, Mail:** Export → Sdílet → Mail → poslat sobě. Přijdou 3 přílohy (nebo ZIP), velikost odpovídá rámečku.
2. **iPhone, Balení = ZIP:** sdílí se `.zip`? Pokud ne, napsat – kód pak zkusí jiný typ.
3. **Android, Chrome:** DXF/ZIP se uloží do Stažených, sken a protokol jdou do Gmailu; přiložit DXF ze Stažených.
4. **Odkaz ke stažení** (s účtem): Poslat odkazem → Sdílet odkaz → e-mail; odkaz otevřít na PC a stáhnout ZIP. Ověřit, že ve skutečném Supabase funguje `createSignedUrl` (testovací cloud ho jen napodobuje).
5. Velký sken (více fotek 600 DPI): rámeček je zelený s volbou Automaticky, e-mail dorazí; s volbou PNG se ukáže červené upozornění a rozdělení na části.
6. Rozbalit ZIP na PC do jedné složky a otevřít DXF v AutoCADu – podklad SKEN musí sedět s kresbou (i u JPEG 200 DPI).

## Pro hlavní session (sdílené soubory jsem neupravoval)
- **ROZHODNUTI.md:** výchozí export = „Automaticky“ (nejlepší obrázek do 7 MB, ZIP jen nad 7 MB) místo vždy PNG; ZIP přes Python `zipfile`, ne fflate; velké exporty odkazem ze Supabase (7 dní).
- **DALSI_PRACE.md:** test v telefonu (body výše); staré odkazy v `…/odkazy/` se nemažou samy (zvážit úklid po 7 dnech, např. Supabase cron); případně volba platnosti odkazu.
- **README.md:** řádek 21 – Export velkých projektů e-mailem.
- Možné konflikty při slučování: `js/worker.js` (`PY_VERSION`, `PY_FILES`), `sw.js` (`VERSION`, `APP_FILES`), `?v=` v `index.html` – vzít vyšší verze a sjednotit.
