"""Spuštění AutoCADu bez okna (accoreconsole.exe) – skript .scr, výsledek DWG.

Zjištění z tohoto PC (AutoCAD 2027, česká verze):
  * accoreconsole čte příkazy z /s skriptu, ale MUSÍ mít přesměrovaný standardní vstup
    ze souboru. Bez toho (Git Bash, služba) visí po třetím „Příkaz:“ a nic neprovede.
  * výstup konzole je UTF-16 LE.
  * příkazy psát s podtržítkem a tečkou (_.LINE), fungují v každé jazykové verzi.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time

ACAD_DIR_DEFAULT = r"C:\terezka\AutoCAD 2027"


def acad_dir() -> str:
    return os.environ.get("VYKRESY_ACAD_DIR", ACAD_DIR_DEFAULT)


def accoreconsole_path() -> str:
    p = os.path.join(acad_dir(), "accoreconsole.exe")
    if not os.path.isfile(p):
        raise FileNotFoundError(f"accoreconsole.exe nenalezen v {acad_dir()} (nastav proměnnou VYKRESY_ACAD_DIR)")
    return p


def default_template() -> str:
    for loc in ("cs-cz", "cs-CZ", "en-us", "en-US"):
        p = os.path.join(acad_dir(), "UserDataCache", loc, "Template", "acadiso.dwt")
        if os.path.isfile(p):
            return p
    raise FileNotFoundError("acadiso.dwt nenalezena")


def lisp_str(s: str) -> str:
    """řetězec pro AutoLISP v uvozovkách (cesty s lomítky dopředu)"""
    return '"' + str(s).replace("\\", "/").replace('"', '\\"') + '"'


def run_script(scr_text: str, drawing: str | None = None, workdir: str | None = None,
               timeout: float = 300.0, lang: str = "cs-CZ") -> dict:
    """Spustí accoreconsole se skriptem. drawing = vstupní DWG/DWT (výchozí acadiso.dwt).
    Vrací {"ok", "rc", "log", "seconds"}."""
    exe = accoreconsole_path()
    workdir = workdir or tempfile.mkdtemp(prefix="vk_acad_")
    os.makedirs(workdir, exist_ok=True)
    scr = os.path.join(workdir, "beh.scr")
    # ANSI skript; řetězce mimo ASCII se do skriptu nepíšou (čeština jde přes .lsp v UTF-8)
    with open(scr, "w", encoding="ascii", errors="strict", newline="\r\n") as f:
        f.write(scr_text if scr_text.endswith("\n") else scr_text + "\n")
    empty = os.path.join(workdir, "stdin.txt")
    with open(empty, "w", encoding="ascii") as f:
        f.write("\n")
    args = [exe, "/i", drawing or default_template(), "/s", scr, "/l", lang]
    t0 = time.time()
    with open(empty, "rb") as fin:
        try:
            cp = subprocess.run(args, stdin=fin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                cwd=workdir, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            rc, raw = cp.returncode, cp.stdout
        except subprocess.TimeoutExpired as e:
            rc, raw = -1, e.stdout or b""
    log = raw.decode("utf-16-le", errors="replace").replace("\r", "")
    with open(os.path.join(workdir, "beh.log"), "w", encoding="utf-8") as f:
        f.write(log)
    return {"ok": rc == 0, "rc": rc, "log": log, "seconds": round(time.time() - t0, 1), "workdir": workdir}


def run_lisp_file(lsp_path: str, out_dwg: str | None = None, drawing: str | None = None,
                  call: str | None = None, timeout: float = 300.0) -> dict:
    """Načte .lsp, volitelně zavolá (call), uloží DWG (formát 2018) a skončí."""
    lines = [
        "_.FILEDIA 0",
        "_.CMDECHO 0",
        f"(load {lisp_str(lsp_path)})",
    ]
    if call:
        lines.append(call)
    if out_dwg:
        out_dwg = os.path.abspath(out_dwg)
        if os.path.exists(out_dwg):
            os.remove(out_dwg)
        lines += ["_.SAVEAS", "2018", out_dwg.replace("\\", "/")]
    lines += ["_.QUIT", "_Y", ""]
    res = run_script("\n".join(lines), drawing=drawing, workdir=os.path.dirname(os.path.abspath(lsp_path)), timeout=timeout)
    res["dwg"] = out_dwg if out_dwg and os.path.isfile(out_dwg) else None
    res["ok"] = res["ok"] and (out_dwg is None or res["dwg"] is not None)
    return res
