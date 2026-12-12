"""Kontrola hotového DWG: otevře ho v accoreconsole a vypíše, z čeho se výkres skládá.

Počítá entity podle typu a hladiny, asociativní kóty (slovník ACAD_DIMASSOC u kóty),
asociativní šrafy (skupina 71), vložené bloky, rozvržení a měřítko výřezu, výsledek AUDIT.
"""
from __future__ import annotations

import math
import os
import re
import tempfile

from . import accore

CHECK_LISP = r'''
(defun vkk:put (k v) (princ (strcat "\nVKK|" k "|" (vl-princ-to-string v))))
(defun vkk:inc (k al / a) (if (setq a (assoc k al)) (subst (cons k (1+ (cdr a))) a al) (cons (cons k 1) al)))
(setq e (entnext) typy nil vrstvy nil bloky nil dims 0 dimsas 0 hat 0 hatas 0 pspace 0)
(while e
  (setq d (entget e) ty (cdr (assoc 0 d)))
  (if (= (cdr (assoc 67 d)) 1) (setq pspace (1+ pspace))
    (progn
      (setq typy (vkk:inc ty typy) vrstvy (vkk:inc (cdr (assoc 8 d)) vrstvy))
      (cond ((= ty "DIMENSION") (setq dims (1+ dims))
             (if (and (assoc 360 d) (dictsearch (cdr (assoc 360 d)) "ACAD_DIMASSOC")) (setq dimsas (1+ dimsas))))
            ((= ty "HATCH") (setq hat (1+ hat)) (if (= (cdr (assoc 71 d)) 1) (setq hatas (1+ hatas))))
            ((= ty "INSERT") (setq bloky (vkk:inc (cdr (assoc 2 d)) bloky))))))
  (setq e (entnext e)))
(vkk:put "TYPY" typy)
(vkk:put "VRSTVY" vrstvy)
(vkk:put "BLOKY" bloky)
(vkk:put "KOTY" (list dims dimsas))
(vkk:put "SRAFY" (list hat hatas))
(vkk:put "PAPIR_ENTIT" pspace)
(setq tt (tblnext "LAYER" T) vs nil)
(while tt (setq vs (cons (list (cdr (assoc 2 tt)) (cdr (assoc 62 tt)) (cdr (assoc 6 tt))) vs)) (setq tt (tblnext "LAYER")))
(vkk:put "DEF_VRSTVY" (reverse vs))
(setq lo nil)
(foreach p (dictsearch (namedobjdict) "ACAD_LAYOUT") (if (= (car p) 3) (setq lo (cons (cdr p) lo))))
(vkk:put "ROZVRZENI" (reverse lo))
(setq vp (ssget "_X" '((0 . "VIEWPORT"))) i 0)
(if vp (repeat (sslength vp) (setq d (entget (ssname vp i)) i (1+ i))
  (if (/= (cdr (assoc 69 d)) 1)
    (vkk:put "VYREZ" (list (cdr (assoc 410 d)) (/ (cdr (assoc 45 d)) (cdr (assoc 41 d))) (cdr (assoc 90 d)))))))
(foreach v '("INSUNITS" "LTSCALE" "PSLTSCALE" "DIMSTYLE" "TEXTSTYLE" "DIMSCALE" "DIMASSOC") (vkk:put v (getvar v)))
(setvar "CMDECHO" 1)
(command "_.AUDIT" "_N")
(setvar "CMDECHO" 0)
(command "_.QUIT" "_Y")
'''


def check_dwg(path: str, timeout: float = 300.0) -> dict:
    wd = tempfile.mkdtemp(prefix="vk_kontrola_")
    lines = [ln.strip() for ln in CHECK_LISP.splitlines() if ln.strip()]
    r = accore.run_script("\n".join(lines) + "\n", drawing=os.path.abspath(path), workdir=wd, timeout=timeout)
    log = r["log"]
    out: dict = {"log": os.path.join(wd, "beh.log")}
    for m in re.finditer(r"^VKK\|([^|\n]+)\|(.*?)(?:\"\\n|$)", log, re.M):
        out[m.group(1)] = m.group(2).rstrip('"')
    a = re.search(r"^\s*((?:Celkem|Total)[^\n]*)", log, re.M)
    out["AUDIT"] = a.group(1).strip() if a else "?"
    out["lisp_chyby"] = re.findall(r"; chyba: (.*)", log)
    return out


DIMS_LISP = r'''
(setq ss (ssget "_X" '((0 . "DIMENSION"))) i 0)
(if ss (repeat (sslength ss) (setq d (entget (ssname ss i)) i (1+ i))
  (princ (strcat "\nVKD|" (rtos (cadr (assoc 13 d)) 2 4) "|" (rtos (caddr (assoc 13 d)) 2 4) "|"
                 (rtos (cadr (assoc 14 d)) 2 4) "|" (rtos (caddr (assoc 14 d)) 2 4) "|"
                 (rtos (cadr (assoc 10 d)) 2 4) "|" (rtos (caddr (assoc 10 d)) 2 4) "|"
                 (rtos (cdr (assoc 42 d)) 2 6) "|" (if (assoc 1 d) (cdr (assoc 1 d)) "") "|"
                 (rtos (if (assoc 50 d) (cdr (assoc 50 d)) 0.0) 2 6) "|"
                 (if (and (assoc 360 d) (dictsearch (cdr (assoc 360 d)) "ACAD_DIMASSOC")) "A" "-")))))
(command "_.QUIT" "_Y")
'''


def dims_dwg(path: str, timeout: float = 300.0) -> list[dict]:
    """všechny kóty v DWG: definiční body (13, 14), bod kótovací čáry (10), měřená hodnota (42),
    text (1, „“ nebo „<>“ = měřená hodnota), úhel (50) a asociativita"""
    wd = tempfile.mkdtemp(prefix="vk_koty_")
    lines = [ln.strip() for ln in DIMS_LISP.splitlines() if ln.strip()]
    r = accore.run_script("\n".join(lines) + "\n", drawing=os.path.abspath(path), workdir=wd, timeout=timeout)
    out = []
    for m in re.finditer(r"^VKD\|(.*)$", r["log"], re.M):
        f = m.group(1).rstrip('"').split("|")
        if len(f) < 10:
            continue
        num = lambda s: float(s.replace(",", "."))
        out.append({"p13": (num(f[0]), num(f[1])), "p14": (num(f[2]), num(f[3])), "p10": (num(f[4]), num(f[5])),
                    "measured": num(f[6]), "text": f[7], "angle": math.degrees(num(f[8])), "assoc": f[9].startswith("A")})
    return out


def plot_pdf(dwg: str, pdf: str, layout: str | None = None, timeout: float = 300.0) -> dict:
    """vytiskne rozvržení (s uloženým nastavením stránky) do PDF přes DWG To PDF.pc3"""
    wd = tempfile.mkdtemp(prefix="vk_tisk_")
    pdf = os.path.abspath(pdf)
    if os.path.exists(pdf):
        os.remove(pdf)
    lo = accore.lisp_str(layout) if layout else "(progn (foreach p (dictsearch (namedobjdict) \"ACAD_LAYOUT\") (if (and (= (car p) 3) (/= (strcase (cdr p)) \"MODEL\") (not lo)) (setq lo (cdr p)))) lo)"
    lines = [
        '(setvar "BACKGROUNDPLOT" 0)', '(setvar "FILEDIA" 0)', '(setvar "CMDECHO" 1)',
        f"(setq lo {lo})", '(setvar "CTAB" lo)',
        f'(command "_.-PLOT" "_N" lo "" "" {accore.lisp_str(pdf)} "_N" "_Y")',
        '(command "_.QUIT" "_Y")', ""]
    r = accore.run_script("\n".join(lines), drawing=os.path.abspath(dwg), workdir=wd, timeout=timeout)
    return {"ok": os.path.isfile(pdf), "pdf": pdf if os.path.isfile(pdf) else None, "log": os.path.join(wd, "beh.log")}


def plot_png(dwg: str, png: str, layout: str | None = None, pixels: str = "XGA_Hi-Res_(1600.00_x_1200.00_Pixels)",
             timeout: float = 300.0) -> dict:
    """vytiskne rozvržení do PNG (PublishToWeb PNG.pc3) – náhled pro zápisy"""
    wd = tempfile.mkdtemp(prefix="vk_png_")
    png = os.path.abspath(png)
    if os.path.exists(png):
        os.remove(png)
    lo = accore.lisp_str(layout) if layout else "(progn (foreach p (dictsearch (namedobjdict) \"ACAD_LAYOUT\") (if (and (= (car p) 3) (/= (strcase (cdr p)) \"MODEL\") (not lo)) (setq lo (cdr p)))) lo)"
    lines = [
        '(setvar "BACKGROUNDPLOT" 0)', '(setvar "FILEDIA" 0)', '(setvar "CMDECHO" 1)',
        f"(setq lo {lo})", '(setvar "CTAB" lo)',
        f'(command "_.-PLOT" "_Y" lo "PublishToWeb PNG.pc3" {accore.lisp_str(pixels)} "_L" "_N" "_E" "_F" "_C" "_Y" "monochrome.ctb" "_Y" "_N" "_N" "_N" {accore.lisp_str(png)} "_N" "_Y")',
        '(command "_.QUIT" "_Y")', ""]
    r = accore.run_script("\n".join(lines), drawing=os.path.abspath(dwg), workdir=wd, timeout=timeout)
    return {"ok": os.path.isfile(png), "png": png if os.path.isfile(png) else None, "log": os.path.join(wd, "beh.log")}
