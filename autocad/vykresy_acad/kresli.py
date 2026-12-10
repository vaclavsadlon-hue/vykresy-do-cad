"""Model výkresu → DWG přes AutoCAD bez okna (accoreconsole)."""
from __future__ import annotations

import os
import re
import tempfile

from . import accore, generator


def parse_vk(log: str) -> dict:
    """řádky „VK|klíč|hodnota“ z výstupu konzole"""
    res: dict = {"chyby": [], "varovani": [], "hodnoty": {}}
    for m in re.finditer(r"^VK\|([^|\n]+)\|(.*?)(?:\"\\n|$)", log, re.M):
        k, v = m.group(1), m.group(2).rstrip('"')
        if k == "CHYBA":
            res["chyby"].append(v)
        elif k == "VAROVANI":
            res["varovani"].append(v)
        else:
            res["hodnoty"][k] = v
    for m in re.finditer(r"; chyba: (.*)", log):
        res["chyby"].append("LISP: " + m.group(1).strip())
    return res


def model_to_dwg(model: dict, out_dwg: str, workdir: str | None = None, timeout: float = 600.0,
                 template: str | None = None) -> dict:
    out_dwg = os.path.abspath(out_dwg)
    os.makedirs(os.path.dirname(out_dwg), exist_ok=True)
    if os.path.exists(out_dwg):
        os.remove(out_dwg)
    workdir = workdir or tempfile.mkdtemp(prefix="vk_kresli_")
    prog, warn = generator.program(model, out_dwg)
    with open(os.path.join(workdir, "program.lsp"), "w", encoding="ascii") as f:
        f.write(prog)
    lines = generator.to_script_lines(prog) + ['(command "_.QUIT" "_Y")', ""]
    res = accore.run_script("\n".join(lines), drawing=template, workdir=workdir, timeout=timeout)
    info = parse_vk(res["log"])
    ok = os.path.isfile(out_dwg)
    if ok:   # „Funkce zrušena“ způsobí jen závěrečný QUIT po uložení
        info["chyby"] = [c for c in info["chyby"] if "zru" not in c.lower() and "cancel" not in c.lower()]
    return {"ok": ok and res["rc"] == 0, "dwg": out_dwg if ok else None, "sekund": res["seconds"],
            "chyby": info["chyby"], "varovani": warn + info["varovani"], "hodnoty": info["hodnoty"],
            "log": os.path.join(workdir, "beh.log"), "program": os.path.join(workdir, "program.lsp")}
