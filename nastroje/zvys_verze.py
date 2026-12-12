"""Zvýší verze, které obcházejí cache prohlížeče a service workeru, podle změněných souborů.

Co hlídá (vše podle souborů změněných proti základu, výchozí je větev main + neuložené změny):
  * py/vykresy/*.py          → PY_VERSION v js/worker.js (worker stahuje .py s ?v=PY_VERSION)
  * js/worker.js             → worker.js?v=N v js/pyrt.js
  * js/*.js, css/*.css       → ?v=N u <script>/<link> v index.html (chybějící ?v= doplní jako ?v=1)
  * cokoli z APP_FILES       → VERSION v sw.js (nová cache appky, starou SW smaže)
Kaskáda: změna PY_VERSION mění worker.js → pyrt.js → index.html → sw.js.

Skript je idempotentní: hodnota, která už se proti základu liší, se znovu nezvyšuje
(lze ho pustit opakovaně před každým commitem i před nasazením).

Navíc kontroluje (jen varuje):
  * APP_FILES v sw.js obsahuje všechny js/*.js, css/*.css a py/vykresy/*.py,
  * CDN adresy z index.html, js/img.js a js/worker.js pokrývá CDN_KEEP v sw.js,
  * PYODIDE_VERSION v sw.js odpovídá PYODIDE_URL v js/worker.js.

Použití (z kořene repa):
  python nastroje/zvys_verze.py                  # proti main, zapíše změny
  python nastroje/zvys_verze.py --zaklad HEAD    # jen neuložené změny
  python nastroje/zvys_verze.py --nazev vykon    # přípona nových verzí (jinak 'uprava')
  python nastroje/zvys_verze.py --zkouska        # jen vypíše, nic nezapíše
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

KOREN = Path(__file__).resolve().parent.parent
WORKER, PYRT, INDEX, SW = 'js/worker.js', 'js/pyrt.js', 'index.html', 'sw.js'


def git(*args: str) -> str:
    return subprocess.run(['git', *args], cwd=KOREN, capture_output=True, text=True, encoding='utf-8', check=True).stdout


def zmenene(zaklad: str) -> set[str]:
    """soubory změněné proti základu (commity + pracovní strom + nesledované)"""
    try:
        mb = git('merge-base', zaklad, 'HEAD').strip() if zaklad != 'HEAD' else 'HEAD'
    except subprocess.CalledProcessError:
        mb = zaklad
    out = set(git('diff', '--name-only', mb).split())
    out |= set(git('ls-files', '--others', '--exclude-standard').split())
    return {p.replace('\\', '/') for p in out}


def puvodni(zaklad: str, cesta: str) -> str:
    try:
        mb = git('merge-base', zaklad, 'HEAD').strip() if zaklad != 'HEAD' else 'HEAD'
        return git('show', f'{mb}:{cesta}')
    except subprocess.CalledProcessError:
        return ''


class Soubory:
    def __init__(self) -> None:
        self.text: dict[str, str] = {}
        self.upraveno: set[str] = set()

    def cti(self, p: str) -> str:
        if p not in self.text:
            with open(KOREN / p, encoding='utf-8', newline='') as f:     # konce řádků (CRLF) zachovat
                self.text[p] = f.read()
        return self.text[p]

    def pis(self, p: str, t: str) -> None:
        if t != self.cti(p):
            self.text[p] = t
            self.upraveno.add(p)


def najdi(vzor: str, text: str) -> str | None:
    m = re.search(vzor, text)
    return m.group(1) if m else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--zaklad', default='main', help='git základ pro porovnání (výchozí main)')
    ap.add_argument('--nazev', default='uprava', help='přípona nových verzí (např. vykon)')
    ap.add_argument('--zkouska', action='store_true', help='nic nezapisovat, jen vypsat')
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass

    nazev = re.sub(r'[^a-z0-9-]+', '-', a.nazev.lower()).strip('-') or 'uprava'
    dnes = dt.date.today().isoformat()
    zm = zmenene(a.zaklad)
    S = Soubory()
    hlaseni: list[str] = []
    varovani: list[str] = []

    def uz_zvyseno(cesta: str, vzor: str) -> bool:
        """hodnota se proti základu už liší → nezvyšovat znovu"""
        stare = najdi(vzor, puvodni(a.zaklad, cesta))
        nove = najdi(vzor, S.cti(cesta))
        return stare is not None and nove is not None and stare != nove

    # 1) PY_VERSION ve workeru
    vz_py = r"const PY_VERSION = '([^']+)'"
    if any(re.fullmatch(r'py/vykresy/[^/]+\.py', p) for p in zm):
        if uz_zvyseno(WORKER, vz_py):
            hlaseni.append(f'PY_VERSION už zvýšená ({najdi(vz_py, S.cti(WORKER))})')
        else:
            nova = f'{dnes}-{nazev}'
            if nova == najdi(vz_py, S.cti(WORKER)):
                nova += '-2'
            S.pis(WORKER, re.sub(vz_py, f"const PY_VERSION = '{nova}'", S.cti(WORKER), count=1))
            hlaseni.append(f'PY_VERSION → {nova}')

    zm_all = zm | S.upraveno

    # 2) worker.js?v= v pyrt.js
    vz_w = r"js/worker\.js\?v=(\d+)"
    if WORKER in zm_all:
        if uz_zvyseno(PYRT, vz_w):
            hlaseni.append(f'worker.js?v= už zvýšené ({najdi(vz_w, S.cti(PYRT))})')
        else:
            n = int(najdi(vz_w, S.cti(PYRT)) or 0) + 1
            S.pis(PYRT, re.sub(vz_w, f'js/worker.js?v={n}', S.cti(PYRT), count=1))
            hlaseni.append(f'pyrt.js: worker.js?v={n}')
    zm_all = zm | S.upraveno

    # 3) ?v= v index.html
    idx = S.cti(INDEX)
    stary_idx = puvodni(a.zaklad, INDEX)

    def nahrad(m: re.Match) -> str:
        attr, soubor, v = m.group(1), m.group(2), m.group(3)
        if soubor not in zm_all:
            return m.group(0)
        stare = najdi(re.escape(soubor) + r'\?v=(\d+)', stary_idx)
        if v is not None and v != stare:           # proti základu už jiné (nebo nově doplněné)
            hlaseni.append(f'index.html: {soubor}?v={v} už zvýšené')
            return m.group(0)
        n = int(v) + 1 if v is not None else 1
        hlaseni.append(f'index.html: {soubor}?v={n}')
        return f'{attr}="{soubor}?v={n}"'

    idx = re.sub(r'(src|href)="((?:js|css)/[\w.-]+\.(?:js|css))(?:\?v=(\d+))?"', nahrad, idx)
    S.pis(INDEX, idx)
    zm_all = zm | S.upraveno

    # 4) VERSION v sw.js
    sw = S.cti(SW)
    app_files = re.findall(r"'([^']+)'", najdi(r'const APP_FILES = \[(.*?)\];', sw.replace('\n', ' ')) or '')
    app_set = {('index.html' if f == './' else f) for f in app_files}
    vz_sw = r"const VERSION = '([^']+)'"
    if zm_all & (app_set | {SW}):
        if uz_zvyseno(SW, vz_sw):
            hlaseni.append(f'sw.js VERSION už zvýšená ({najdi(vz_sw, sw)})')
        else:
            stara = najdi(vz_sw, sw) or 'v0'
            n = int(najdi(r'^v(\d+)', stara) or 0) + 1
            nova = f'v{n}-{dnes}-{nazev}'
            S.pis(SW, re.sub(vz_sw, f"const VERSION = '{nova}'", sw, count=1))
            hlaseni.append(f'sw.js VERSION → {nova}')

    # 5) kontroly
    for p in sorted(list(KOREN.glob('js/*.js')) + list(KOREN.glob('css/*.css')) + list(KOREN.glob('py/vykresy/*.py'))):
        rel = p.relative_to(KOREN).as_posix()
        if rel not in app_set:
            varovani.append(f'{rel} chybí v APP_FILES v sw.js (offline by chyběl)')
    for f in app_set:
        if not (KOREN / f).exists():
            varovani.append(f'APP_FILES v sw.js obsahuje neexistující {f}')
    pyo_sw = najdi(r"const PYODIDE_VERSION = '([^']+)'", S.cti(SW))
    pyo_url = najdi(r"const PYODIDE_URL = '([^']+)'", S.cti(WORKER)) or ''
    if pyo_sw and f'/v{pyo_sw}/' not in pyo_url:
        varovani.append(f'PYODIDE_VERSION v sw.js ({pyo_sw}) nesedí s PYODIDE_URL ve workeru ({pyo_url})')
    blok = (najdi(r'(?s)const CDN_VERZE = \[(.*?)\n\];', S.cti(SW).replace('\r', '')) or '').replace("' + PYODIDE_VERSION + '", pyo_sw or '')
    verze = [(r, v) for r, v in re.findall(r"\['(https://[^']+)',\s*'(https://[^']+)'\]", blok)]
    if not verze:
        varovani.append('v sw.js nenalezeno CDN_VERZE')
    for p in (INDEX, 'js/img.js', WORKER, 'js/ai.js'):
        if not (KOREN / p).exists():
            continue
        for url in re.findall(r"https://(?:cdn\.jsdelivr\.net|cdnjs\.cloudflare\.com)/[^'\"`\s)]+", S.cti(p)):
            rod = [(r, v) for r, v in verze if url.startswith(r)]
            if not rod:
                varovani.append(f'{p}: {url} nemá v CDN_VERZE (sw.js) rodinu – staré verze se nebudou čistit')
            elif not any(url.startswith(v) for _, v in rod):
                varovani.append(f'{p}: {url} je jiná verze než v CDN_VERZE (sw.js) – cache by ho při aktivaci smazala!')

    for h in hlaseni:
        print('  ' + h)
    if not hlaseni:
        print('  Žádná verze se nemění.')
    for v in varovani:
        print('  POZOR: ' + v)
    if S.upraveno and not a.zkouska:
        for p in sorted(S.upraveno):
            with open(KOREN / p, 'w', encoding='utf-8', newline='') as f:
                f.write(S.text[p])
        print('Zapsáno: ' + ', '.join(sorted(S.upraveno)))
    elif S.upraveno:
        print('(zkouška – nic nezapsáno: ' + ', '.join(sorted(S.upraveno)) + ')')
    return 0


if __name__ == '__main__':
    sys.exit(main())
