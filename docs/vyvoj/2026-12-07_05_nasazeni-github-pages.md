# 05 – Git a nasazení na GitHub Pages

**Datum:** 2026-12-07 · **Stav:** nasazeno, čeká na test v telefonu

## Výsledek
- Appka: **https://vaclavsadlon-hue.github.io/vykresy-do-cad/**
- Repozitář (veřejný): https://github.com/vaclavsadlon-hue/vykresy-do-cad, větev `main`
- Pages se staví přímo z větve `main`, kořen `/`. Každý `git push` appku aktualizuje do ~1 minuty.

## Kroky
1. `git init -b main`. Do `.gitignore` šly `tests/data/` (vygeneruje `tests/make_synthetic.py`) a výstupy exportu v kořeni.
2. GitHub CLI nainstalováno přes `winget install -e --id GitHub.cli --source winget`, cesta `C:\Program Files\GitHub CLI\gh.exe`. Přihlášení `gh auth login --web` dokončil uživatel (účet `vaclavsadlon-hue`).
3. Autor commitů přepsán na anonymní adresu `309793868+vaclavsadlon-hue@users.noreply.github.com` (přání uživatele: nezveřejnit e-mail). Lokální `git config` v repu je nastavený stejně.
4. Přidán `.nojekyll`. Bez něj by Pages (Jekyll) vynechal soubory začínající podtržítkem, např. `py/vykresy/__init__.py`.
5. `gh repo create vykresy-do-cad --public --source . --push` a `gh api -X POST repos/vaclavsadlon-hue/vykresy-do-cad/pages -f source[branch]=main -f source[path]=/`.

## Ověření
- Build Pages: `built`. `index.html` i `py/vykresy/__init__.py` vrací HTTP 200.
- V prohlížeči na PC: domovská obrazovka se načte, Pyodide nahraje numpy, opencv-python, fonttools, pyparsing a typing-extensions, konzole bez chyb, service worker registrovaný.
- Netestováno: telefon (kamera, paměť), export DXF na produkční adrese (ezdxf se instaluje přes micropip až při použití), skutečné čtení Claudem.

## Známá omezení nasazení
- Testovací tlačítka (testovací fotka, simulace průjezdu) potřebují `tests/data/`, které v repu nejsou, takže na Pages nefungují. Testovací výstup AI (`nastroje/test_ai_300dpi.json`) v repu je.
- Repo je veřejné: kód je vidět, API klíč v něm není (zadává se v appce a ukládá v telefonu).

## Jak navázat
- Aktualizace appky: `git add -A`, `git commit -m "…"`, `git push`.
- V už běžících sessions nejsou git a gh v PATH. Plné cesty jsou `C:\Program Files\Git\cmd\git.exe` a `C:\Program Files\GitHub CLI\gh.exe`.
