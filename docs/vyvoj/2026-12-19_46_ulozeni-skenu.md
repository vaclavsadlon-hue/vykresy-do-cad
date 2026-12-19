# 46 – Stažení skenu hned po naskenování (bez čtení)

Datum: 2026-12-19 · větev `claude/ulozeni-skenu-666b50` · vedlejší session (sdílené soubory `ROZHODNUTI.md`, `DALSI_PRACE.md`, `README.md` slučuje hlavní session)

## Cíl
Uživatel chce stáhnout naskenovaný projekt v použitelném formátu ihned po naskenování, ještě před čtením Claudem.

## 1. Příčina (reprodukce)
Prohlížeč (vestavěný, `index.html?cloud=fake`, vlastní statický server `nastroje/ci_appka.py --jen-server --port 8793`, protože port 8765 držel server jiné session):
registrace testovacího účtu + `Cloud._debug.odemknout()`, syntetická fotka `tests/data/foto.jpg` → `load_photo` → `rectify` (A3) → `App._debug.onSheet`.
List 3791×2681 px, 229 DPI, 420×297 mm, `project.ai = null`.

Stav karty Export po skenu bez čtení:

| tlačítko | stav |
|---|---|
| Sdílet / odeslat, ZIP, PDF k tisku, DXF, model JSON, **Stáhnout vyčištěný sken**, protokol | **zakázané** (`disabled`) |
| Jen podklad k překreslení | viditelné, ale je to DXF s čarami ze skenu (potvrzovací dialog „není hotový výkres“), obrázek jen jako příloha DXF |
| Balík pro Claude Code | viditelné (ZIP s výřezy pro čtení na PC) |
| Záloha projektu | viditelné (JSON s PNG v base64 – jen pro tuto appku) |

Souhrn karty: „Výkres ještě není přečtený – jde jen uložit záloha.“

Příčina v kódu (`js/app.js`):
- `renderExport()`: `for (... 'btnDlPng' ...) $(id).disabled = !has || gate;` kde `has = !!(project && project.result)` → bez čtení (a rekonstrukce) je i stažení skenu zakázané.
- `dl('png')` → `buildExport()` hned na začátku `throw new Error('Nejdřív přečtěte výkres …')` – i kdyby tlačítko povolené bylo, hodí výjimku (ověřeno: `App._debug.buildExport()` → „Nejdřív přečtěte výkres (Kontrola → Přečíst výkres).“).
- Obrázek skenu vzniká jen jako součást exportního balíku `c_export_package`, který potřebuje model z rekonstrukce (`S["model"]`).
- Samostatný příkaz jádra na stažení skenu neexistoval; `c_sheet_png` vrací PNG bez DPI (jen pro uložení projektu).

Shrnutí: **tlačítko je zakázané a i jeho funkce by hodila výjimku**; žádný jiný export nedává samotný sken v běžném formátu.

## 2. Řešení

### Formát (rozhodnutí)
- **PDF, jedna strana ve skutečné velikosti listu** (`paper_mm` ze skenu, A3/A4/vlastní), obrázek přes celou stranu.
  Tisk „Skutečná velikost“ dá list 1:1, v AutoCADu jde vložit `PDFATTACH` v měřítku 1 (1 jednotka = 1 mm papíru)
  a appka ho umí znovu otevřít (pdf.js) – ověřeno testem. PDF je hlavní tlačítko, protože ho sdílí iPhone i Android
  (na rozdíl od `.dxf`/`.zip`) a nese rozměr papíru bez ohledu na program.
- Obrázek uvnitř PDF: **bezztrátově**, když se PDF vejde do 7 MB (`balik.SAFE_B`, projde e-mailem všude); jinak
  JPEG v plném rozlišení → 300 DPI (u skenu nad 330 DPI) → 200 DPI (stejný žebříček jako `balik.choose_image`).
  Bezztrátové = data IDAT z PNG vložená beze změny (`/FlateDecode` + `/Predictor 15`) – PDF je velké jako PNG
  a nic se nekóduje dvakrát.
- **PNG** v plném rozlišení s DPI v souboru (chunk `pHYs`); **JPEG** (s DPI v hlavičce JFIF) jen když by PNG bylo nad
  14 MB (`balik.MAX_B`, nad tím ho odmítne iCloud a s rezervou i Gmail/Outlook/Seznam).
- Obrázek je **vyčištěný** (`linework.normalize` – bílý papír, bez stínů), stejně jako „vyčištěný sken“ v exportu.

### Soubory a funkce
- `py/vykresy/pdfout.py`: `image_pdf(data, filt, w, h, page_mm, title)` – minimální PDF 1.4 s jedním šedým obrázkem
  (`png` = IDAT s prediktory, `dct` = JPEG), využívá `_n`, `_stream`, `_pdf_str`, `PT` z existujícího zápisu PDF.
- `py/vykresy/balik.py`: `sken_soubory(img, dpi, paper_mm, pdf, png, pdf_mode, …)` (každé kódování nejvýš jednou,
  sdílí ho PDF i obrázek), `png_dpi`, `png_idat`, `jpeg_dpi`, `SKEN_MODES`, `SKEN_PNG_LEVEL = 3`;
  `encode_image` dostal volitelný `png_level` (výchozí 6 = beze změny pro ostatní exporty).
- `py/vykresy/api.py`: příkaz `c_export_sken(name, pdf=True, png=True, pdf_mode="auto", clean=True)` – potřebuje jen
  list (`_need_sheet`), žádný model ani čtení; výstup jako `export_pdf` (soubory za sebou, offsety v `files`).
- `index.html` + `css/style.css`: karta **Sken listu** v Exportu hned pod souhrnem (Sdílet sken (PDF 1:1),
  Stáhnout sken – PDF 1:1, Stáhnout sken – obrázek PNG) a tlačítko **Stáhnout sken** na Kontrole vedle „Přečíst výkres“.
- `js/app.js`: `buildSken`, `prepareSken` (na pozadí při otevření Exportu, jen když je list v jádře), `skenDl`,
  `skenShare` (Web Share API se souborem PDF; iPhone – připravit a klepnout znovu jako u „Sdílet / odeslat“; když sdílet
  nejde → stažení), `renderSken`. Soubory se drží v paměti pro projekt + rozměr listu, jméno souboru se dosadí až při
  stažení (přejmenování projektu nic nepřepočítává). Toast po skenu a souhrn Exportu upozorní, že sken jde stáhnout.
  Záznam operace (`op`): `sken_stazeni`, `sken_sdileni`. `_debug`: `buildSken`, `skenDl`, `skenShare`, `skenCache`.
- `js/cloud.js` a `js/store.js` (souběžná session) **beze změny**.

### Slepá ulička: rychlost
První verze kódovala PDF i PNG zvlášť a PNG s kompresí 6: A1 7000×9900 trvalo **23,7 s** (CPython). Měření:
normalize 0,47 s, PNG úroveň 1 / 3 / 6 = 1,6 / 2,9 / 10,9 s (29,4 / 27,9 / 26,6 MB), JPEG q85 0,29 s.
Úroveň 3 + sdílené kódování → **3,7 s** (A1), 0,8 s (A3).

## 3. Výsledky testů (2026-12-19)
- `tests/test_sken_export.py` (nový, i v CI `testy.yml`): **8/8**. A3 300 DPI bezztrátově: PDF 10,70 MB, strana 420,00×297,00 mm, obrázek 4960×3507 = 300 DPI, pixely shodné s vyčištěným listem; auto → JPEG 300 DPI 2,24 MB (průměrná odchylka 2,42 úrovně šedi); A4 na výšku 210×297 mm 299,96 DPI; z fotky 3791×2681 px 229,3 DPI → PDF bezztrátově 4,50 MB; A1 7000×9900: PDF JPEG 6,42 MB, obrázek JPEG 6,42 MB (PNG by mělo 27,9 MB), 3,7 s; pypdf 6.1.1 PDF přečte.
- Navíc ručně A1 600 DPI 19840×14028: 15,9 s (CPython), PDF JPEG 300 DPI 5,99 MB; obrázek JPEG 600 DPI 17,0 MB (PNG 78 MB) – ke stažení jde, e-mailem ne.
- `nastroje/test_sken_stazeni.js` (nový, v `ci_appka.py` jako `sken_stazeni`): **17/17** – Stáhnout sken na Kontrole i v Exportu bez čtení, PDF 4,49 MB 420×297 mm, 229,27 DPI = sken, žádný síťový požadavek, PNG s pHYs 229,31 DPI, PDF zpět přes pdf.js s odchylkou 0,00, sdílení přes Web Share se souborem a stažení, když sdílet nejde, velký list 7000×9900 → PDF 4,93 MB, JPEG s JFIF 300 DPI.
- Stávající: `run_all` PASS 6/6, `test_export_velke` 8/8, `test_pdf` 6/6, `test_balik_cc` exit 0, `ci_appka.py` **10/10**.
- Z PyPI do vlastního venv ve scratchpadu: opencv-python-headless 4.11.0.86, numpy 2.2.5, ezdxf 1.4.5, pillow 13.0.0, matplotlib 3.11.2, playwright 1.55.0 (+ Chromium), pypdf 6.1.1 (jen ke kontrole).

## 4. Další práce
- Velmi velké listy (600 DPI A1): obrázek ke stažení je JPEG 17 MB, šlo by přidat zmenšení na 300 DPI, když by i JPEG byl nad 14 MB.
- Ověřit na skutečném iPhonu a Androidu (sdílení PDF) a tisk 1:1 a PDFATTACH v AutoCADu 2027.
- Hlavní session: sloučit do `README.md` (řádek 46), `ROZHODNUTI.md` (formát PDF 1:1 + PNG s DPI) a `DALSI_PRACE.md`.
