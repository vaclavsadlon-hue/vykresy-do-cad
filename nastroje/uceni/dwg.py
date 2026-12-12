"""DWG ↔ DXF přes AutoCAD bez okna (accoreconsole), stejně jako autocad/vykresy_acad/accore.py.

Nic se neinstaluje: použije se AutoCAD na tomto PC (proměnná VYKRESY_ACAD_DIR, výchozí C:\\terezka\\AutoCAD 2027).
Skript .scr smí obsahovat jen ASCII → vstup i výstup se kopírují do dočasného adresáře s ASCII názvem.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

from spolecne import ROOT

sys.path.insert(0, os.path.join(ROOT, "autocad"))
from vykresy_acad import accore  # noqa: E402


def available() -> bool:
    try:
        accore.accoreconsole_path()
        return True
    except FileNotFoundError:
        return False


def _convert(src: str, dst: str, script_lines: list[str], out_name: str, timeout: float) -> dict:
    src, dst = os.path.abspath(src), os.path.abspath(dst)
    work = tempfile.mkdtemp(prefix="vk_uceni_")
    ext = os.path.splitext(src)[1].lower()
    src_ascii = os.path.join(work, "vstup" + ext)
    shutil.copyfile(src, src_ascii)
    out = os.path.join(work, out_name)
    lines = ["_.FILEDIA 0", "_.CMDECHO 0"] + [ln.replace("{OUT}", out.replace("\\", "/")) for ln in script_lines] + ["_.QUIT", "_Y", ""]
    res = accore.run_script("\n".join(lines), drawing=src_ascii, workdir=work, timeout=timeout)
    ok = os.path.isfile(out) and os.path.getsize(out) > 0
    if ok:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(out, dst)
    res.update(ok=ok, out=dst if ok else None)
    if ok:
        shutil.rmtree(work, ignore_errors=True)
    return res


def dwg_to_dxf(dwg: str, dxf: str, version: str = "2018", timeout: float = 300.0) -> dict:
    """DWG → DXF (ASCII, verze 2018, 16 desetinných míst). Vrací {"ok", "out", "log", "seconds"}."""
    # DXFOUT: název souboru, pak volba Verze a přesnost 16
    return _convert(dwg, dxf, ["_.DXFOUT", "{OUT}", "_V", version, "16"], "vystup.dxf", timeout)


def dxf_to_dwg(dxf: str, dwg: str, version: str = "2018", timeout: float = 300.0) -> dict:
    """DXF → DWG (pro test cesty DWG → DXF na syntetice)"""
    return _convert(dxf, dwg, ["_.SAVEAS", version, "{OUT}"], "vystup.dwg", timeout)
