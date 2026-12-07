# Příprava pro další práci

Živý dokument: co je rozpracované, co zbývá a jak navázat. Aktualizuje ho hlavní session po každé etapě.
*Naposledy aktualizováno: 2026-12-07.*

## Stav
| Část | Stav | Kde |
|---|---|---|
| Skenování (detekce listu, srovnání, průjezd, skládání) | funguje na simulaci | `py/vykresy/scan.py` |
| Čáry ze skenu | funguje | `py/vykresy/linework.py` |
| Rekonstrukce podle kót | funguje při přesnější AI, ladí se robustnost | `py/vykresy/reconstruct.py`, session *presnost-jadra* |
| DXF (šrafy, kóty, dveře, okna, kontrola) | funguje, audit bez chyb | `py/vykresy/dxfout.py` |
| Mobilní PWA + most k Pyodide + čtení Claudem | rozpracováno | session *mobilni-pwa* |
| Ověření na skutečném telefonu | čeká | — |
| Ověření v AutoCADu | čeká, na tomto PC AutoCAD není | — |
| Ověření skutečným voláním Claude | čeká na API klíč uživatele | — |

## Otevřené problémy
1. Robustnost proti nepřesným souřadnicím od AI (σ 0,6 % a víc). Řeší *presnost-jadra*.
2. Chyba Y u skenu složeného z průjezdu (až 143 mm). Řeší *presnost-jadra*.
3. Polohy dveří v tenkých příčkách. Řeší *presnost-jadra*.
4. Výkon v telefonu: skládání trvá na PC ~9 s, ve WASM bude 3–5× pomalejší. Možná zmenšit ECC.
5. Paměť Pyodide + OpenCV na starších iPhonech.
6. Kamera na iOS: `ImageCapture` chybí, detailní snímky se berou z videa (4K). Ověřit kvalitu.
7. HTTPS pro kameru na telefonu: dočasně tunel (cloudflared), trvale hosting (GitHub Pages, Netlify nebo Cloudflare Pages). Potřebuje souhlas uživatele (zveřejnění adresy).
8. Prompt pro Claude zatím není vyladěný na skutečných výkresech. Potřeba reálné skeny.

## Na co čekáme od uživatele
- **Skutečný výkres** (fotka telefonem nebo sken) do `testovaci-vykresy/`. Je to nejdůležitější vstup pro ladění.
- API klíč Anthropic, aby šlo vyzkoušet skutečné čtení výkresu.
- Kde je AutoCAD (jiné PC, AutoCAD Web?), aby šel ověřit výsledný DXF.
- Souhlas s dočasnou veřejnou HTTPS adresou pro test na telefonu.

## Jak spustit testy
```bash
python tests/make_synthetic.py
```
```bash
python tests/test_scan.py
```
```bash
python tests/test_pipeline.py foto 0.3
```
Výstupy: `tests/data/out/` (`vystup.dxf`, `vystup_render.png`, srovnaný a složený sken).
Python: 3.12 z `%LOCALAPPDATA%\Programs\Python\Python312`; balíčky `ezdxf==1.4.5 opencv-python-headless==4.11.0.86 numpy==2.2.5 matplotlib pillow` (stejné verze jako v Pyodide 0.28.3).

## Nápady do budoucna
- Zabalit PWA do App Store / Google Play (Capacitor), až bude potřeba.
- Malý server s klíčem, pokud appku bude používat víc lidí.
- Bloky dveří a oken jako skutečné bloky AutoCADu (INSERT) místo čar.
- Řezy a pohledy (zatím je laděný hlavně půdorys).
- Vícelistové projekty: propojení listů a společné razítko.
