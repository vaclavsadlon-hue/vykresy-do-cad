"""Jeden krok kreslení nebo dotaz na výkresu: bez okna (accoreconsole) nebo v běžícím AutoCADu (COM).

Program kroku = knihovna vk_knihovna.lsp + (vk:vystup-otevri) + (vk:krok-zacni S) + tělo + (vk:krok-konec)
+ uložení + (vk:vystup-zavri). Výsledky (řádky VK|klíč|hodnota) jdou do souboru v UTF-8.

Volba cesty (zive):
  None  – když je výkres otevřený v běžícím AutoCADu, krok jde tam (soubor je zamčený, accoreconsole by
          ho neuložil); jinak bez okna,
  True  – vždy do běžícího AutoCADu (výkres se otevře, když otevřený není),
  False – vždy bez okna (výkres otevřený v AutoCADu se změnit nedá → chyba).
"""
from __future__ import annotations

import os
import re
import tempfile

from . import accore, bezpecnost, generator, zive

MULTI = {"OBJ", "HLADINA", "BLOK", "KOTA", "CHYBA", "VAROVANI"}


def parse(text: str) -> dict:
    out: dict = {"hodnoty": {}, "radky": {}, "chyby": [], "varovani": [], "konec": False}
    for ln in text.splitlines():
        if not ln.startswith("VK|"):
            continue
        f = ln.split("|")
        k = f[1] if len(f) > 1 else ""
        if k == "KONEC":
            out["konec"] = True
        elif k == "CHYBA":
            out["chyby"].append("|".join(f[2:]))
        elif k == "VAROVANI":
            out["varovani"].append("|".join(f[2:]))
        elif k in MULTI:
            out["radky"].setdefault(k, []).append(f[2:])
        else:
            out["hodnoty"][k] = "|".join(f[2:])
    return out


def _wrap(telo: list[str], vystup: str, S: float) -> list[str]:
    return [f"(vk:vystup-otevri {accore.lisp_str(vystup)})", f"(vk:krok-zacni {generator.num(S)})"] + telo + ["(vk:krok-konec)"]


def spust(dwg: str, telo: list[str], S: float = 100.0, zmena: bool = True, zive_rezim: bool | None = None,
          sablona: str | None = None, novy: bool = False, timeout: float = 600.0) -> dict:
    """telo = řádky AutoLISPu (výstup generátoru); novy = výkres teprve vzniká ze šablony"""
    vystup = os.path.join(tempfile.mkdtemp(prefix="vk_krok_", dir=bezpecnost.docasna()), "vystup.txt")
    lines = generator.to_script_lines("\n".join(telo))
    st = None
    if zive_rezim is None:
        st = zive.stav()
        zive_rezim = bool(st.get("ok")) and zive.je_otevreny(dwg, st)
    if zive_rezim:
        if novy:
            r = zive.novy(dwg, sablona or accore.default_template())
            if not r.get("ok"):
                return {"ok": False, "rezim": "AutoCAD (COM)", "chyba": r.get("chyba")}
        lib = zive.formy(generator.to_script_lines(generator.library_for_session()))
        body = zive.formy(['(command "_.UNDO" "_BE")'] + _wrap(lines, vystup, S) + ['(command "_.UNDO" "_E")', "(vk:vystup-zavri)"])
        r = zive.spust(dwg, lib, generator.library_version(), body, vystup, zmena=zmena, timeout=timeout)
        res = _vysledek(vystup)
        res.update({"rezim": "AutoCAD (COM)", "ulozeno": r.get("ulozeno"), "knihovna_nactena": r.get("knihovna_nactena")})
        if not r.get("ok"):
            res["ok"] = False
            res["chyby"] = res["chyby"] + [r.get("chyba") or "krok v AutoCADu nedoběhl (chybí VK|KONEC)"]
        return res
    # bez okna
    if not novy and zmena and st is None:
        st = zive.stav()
    if not novy and zmena and st and st.get("ok") and zive.je_otevreny(dwg, st):
        return {"ok": False, "rezim": "bez okna", "chyby": ["výkres je otevřený v AutoCADu (soubor je zamčený) – použij zive=true"]}
    prog = generator.to_script_lines(generator.library_for_session()) + _wrap(lines, vystup, S)
    if zmena:
        prog.append(f"(vk:uloz {accore.lisp_str(dwg)})")
    prog += ["(vk:vystup-zavri)", '(command "_.QUIT" "_Y")', ""]
    if zmena and not novy:
        bak = dwg + ".vk-zaloha"
        with open(dwg, "rb") as fi, open(bak, "wb") as fo:
            fo.write(fi.read())
    r = accore.run_script("\n".join(prog), drawing=(sablona or accore.default_template()) if novy else dwg,
                          workdir=os.path.dirname(vystup), timeout=timeout)
    res = _vysledek(vystup)
    res["rezim"] = "bez okna (accoreconsole)"
    res["sekund"] = r["seconds"]
    lisp = [m.strip() for m in re.findall(r"; chyba: (.*)", r["log"]) if "zru" not in m.lower() and "cancel" not in m.lower()]
    res["chyby"] += ["LISP: " + m for m in lisp]
    if zmena:
        res["ulozeno"] = "ULOZENO" in res["hodnoty"]
        if not novy:
            if res["ok"] and res["ulozeno"]:
                os.remove(bak)
            else:                      # nedoběhlo: výkres zůstane, jak byl
                os.replace(bak, dwg)
                res["ok"] = False
    if not res["ok"]:
        res["log"] = os.path.join(os.path.dirname(vystup), "beh.log")
    return res


def _vysledek(vystup: str) -> dict:
    txt = ""
    if os.path.isfile(vystup):
        with open(vystup, encoding="utf-8", errors="replace") as f:
            txt = f.read()
    p = parse(txt)
    p["ok"] = p.pop("konec") and not p["chyby"]
    return p
