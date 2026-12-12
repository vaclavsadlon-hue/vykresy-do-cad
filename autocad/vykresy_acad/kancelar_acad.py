"""Styl kanceláře v AutoCADu (zápis 40): dovětek programu v AutoLISPu, který výkres převede do stylu kanceláře.

Generátor (generator.py) i kroky MCP serveru kreslí do standardních hladin appky (ZDIVO_NOSNE, KOTY, TEXT …),
kótovacího stylu KOTY a písma CZ. Když má výkres styl kanceláře (`styl_kancelare.json` z `uceni.py styl`),
připojí se na konec programu `vk:kancelar`:
  * hladina appky → hladina kanceláře (název, barva, typ a tloušťka čáry, tisk); když hladina kanceláře ještě
    není, hladina appky se jen přejmenuje, jinak se entity (i atributy a obsah bloků) přesunou a hladina appky zmizí,
  * kótovací styl kanceláře pro měřítko výkresu (M50 pro 1:50 …) a všechny kóty KOTY do něj,
  * textový styl kanceláře (ISOCPEUR → isocpeur.ttf) pro texty, atributy a kóty.
Dovětek je idempotentní: po každém dalším kroku (nová kóta do KOTY) převede zase jen nové entity.
Data přicházejí ze souboru uživatele → jen hodnoty, které prošly vykresy.kancelar (jména, čísla), a lstr() escapuje.
"""
from __future__ import annotations

from vykresy import kancelar

from .generator import LAYERS, lstr, num

LISP = r'''
(defun vk:kancelar-ent (e d mv ts pismo ds dsname / x zm ty)
  (setq zm nil ty (cdr (assoc 0 d)))
  (if (and (assoc 8 d) (setq x (assoc (strcase (cdr (assoc 8 d))) mv)))
    (setq d (subst (cons 8 (cdr x)) (assoc 8 d) d) zm T))
  (if (and pismo (member ty '("TEXT" "MTEXT" "ATTRIB" "ATTDEF")) (assoc 7 d) (= (strcase (cdr (assoc 7 d))) (strcase ts)))
    (setq d (subst (cons 7 (car pismo)) (assoc 7 d) d) zm T))
  (if (and dsname (= ty "DIMENSION") (assoc 3 d) (= (strcase (cdr (assoc 3 d))) (strcase ds)))
    (setq d (subst (cons 3 dsname) (assoc 3 d) d) zm T))
  (if zm (progn (entmod d) (if (= ty "ATTRIB") (entupd e)) 1) 0))

;;; hl: ((hladina-appky hladina-kancelare barva typ tloustka-nebo-nil tisk) ...); ts: styl textu appky; pismo: (jmeno font sirka) / nil
;;; ds: kotovaci styl appky; dsname: kotovaci styl kancelare / nil; dsvars: (("DIMTXT" 2.5) ...)
(defun vk:kancelar (hl ts pismo ds dsname dsvars / mv h d e b n lw)
  (setvar "CLAYER" "0")
  (setq mv nil n 0)
  (foreach h hl
    (if (tblsearch "LAYER" (car h))
      (progn
        (if (tblsearch "LAYER" (cadr h))
          (setq mv (cons (cons (strcase (car h)) (cadr h)) mv))
          (progn (setq d (entget (tblobjname "LAYER" (car h)))) (entmod (subst (cons 2 (cadr h)) (assoc 2 d) d))))
        (setq lw (if (nth 4 h) (nth 4 h) (cdr (assoc 370 (entget (tblobjname "LAYER" (cadr h)))))))
        (vk:vrstva-nastav (cadr h) (nth 2 h) (nth 3 h) (if lw lw -3) (nth 5 h) ""))))
  (if pismo
    (progn
      (if (not (tblsearch "STYLE" (car pismo)))
        (entmake (list '(0 . "STYLE") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbTextStyleTableRecord") (cons 2 (car pismo)) '(70 . 0)
                       '(40 . 0.0) (cons 41 (float (caddr pismo))) '(50 . 0.0) '(71 . 0) '(42 . 2.5) (cons 3 (cadr pismo)) '(4 . ""))))
      (setvar "TEXTSTYLE" (car pismo))))
  (if dsname
    (progn
      (if pismo (setvar "DIMTXSTY" (car pismo)))
      (foreach p dsvars (vl-catch-all-apply 'setvar p))
      (setvar "DIMSCALE" vk:*S*)
      (command "_.-DIMSTYLE" "_S" dsname)
      (while (vk:aktivni) (command "_Y"))))
  ;; entity v modelu i v papiru (vcetne atributu), pak obsah pojmenovanych bloku
  (setq e (entnext))
  (while e (setq n (+ n (vk:kancelar-ent e (entget e) mv ts pismo ds dsname)) e (entnext e)))
  (setq b (tblnext "BLOCK" T))
  (while b
    (if (/= (substr (cdr (assoc 2 b)) 1 1) "*")
      (progn (setq e (cdr (assoc -2 b)))
             (while e (vk:kancelar-ent e (entget e) mv ts pismo ds dsname) (setq e (entnext e)))))
    (setq b (tblnext "BLOCK")))
  ;; prazdne hladiny a styly appky pryc
  (foreach m mv (command "_.-PURGE" "_LA" (car m)) (while (vk:aktivni) (command "_N")))
  (if dsname (progn (command "_.-PURGE" "_D" ds) (while (vk:aktivni) (command "_N"))))
  (if pismo (progn (command "_.-PURGE" "_ST" ts) (while (vk:aktivni) (command "_N"))))
  (vk:info "KANCELAR" (strcat (itoa (length hl)) " hladin, " (itoa n) " entit, koty " (if dsname dsname "-") ", pismo " (if pismo (car pismo) "-")))
  (princ))
'''

_DIMVAR = {"dimtxt": "DIMTXT", "dimasz": "DIMASZ", "dimtsz": "DIMTSZ", "dimexe": "DIMEXE", "dimexo": "DIMEXO", "dimgap": "DIMGAP",
           "dimdec": "DIMDEC", "dimtad": "DIMTAD", "dimtih": "DIMTIH", "dimtoh": "DIMTOH", "dimzin": "DIMZIN", "dimclrd": "DIMCLRD",
           "dimclre": "DIMCLRE", "dimclrt": "DIMCLRT", "dimlwd": "DIMLWD", "dimlwe": "DIMLWE", "dimblk": "DIMBLK", "dimdsep": "DIMDSEP"}


def _val(v) -> str:
    if isinstance(v, str):
        return lstr(v)
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return num(v)


def volani(st: kancelar.Styl, S: float) -> str:
    """výraz (vk:kancelar …) pro výkres v měřítku 1:S"""
    mapa = st.mapa(list(LAYERS), {n: v[3] for n, v in LAYERS.items()})
    hl = []
    for app, L in mapa.items():
        lt = L["linetype"] or LAYERS[app][1]
        hl.append(f"({lstr(app)} {lstr(L['name'])} {int(L['color'])} {lstr(lt)} {L['lw'] if L['lw'] is not None else 'nil'} "
                  f"{'T' if L['plot'] else 'nil'})")
    p = st.pismo
    pismo = f"(list {lstr(p['name'])} {lstr(p['font'])} {num(p['width'])})" if p else "nil"
    k = st.koty(S)
    if k:
        dsv = " ".join(f"(list {lstr(_DIMVAR[key])} {_val(k[key])})" for key in _DIMVAR if key in k)
        if "dimtsz" not in k and "dimblk" in k:
            dsv += ' (list "DIMTSZ" 0.0)'          # šikmé čárky jako blok šipky (DIMBLK), ne DIMTSZ
        ds = f"{lstr(k['name'])} (list {dsv})"
    else:
        ds = "nil nil"
    return f"(vk:kancelar (list {' '.join('(quote ' + h + ')' for h in hl)}) \"CZ\" {pismo} \"KOTY\" {ds})"


def program(st, S: float) -> str:
    """definice + volání (prázdný řetězec bez stylu)"""
    st = kancelar.nacti(st)
    if not st:
        return ""
    return LISP.strip() + "\n" + volani(st, S) + "\n"


def radky(model: dict) -> list[str]:
    """dovětek pro krok MCP serveru (model x.vk.json nese styl v klíči styl_kancelare)"""
    st = kancelar.nacti(model.get("styl_kancelare"))
    return program(st, float(model.get("meritko", 100))).splitlines() if st else []


def vloz(prog_body: str, st, S: float) -> str:
    """dovětek před závěrečné (vk:dokonci …) – výkres se uloží až ve stylu kanceláře"""
    add = program(st, S)
    if not add:
        return prog_body
    i = prog_body.rfind("(vk:dokonci")
    if i < 0:
        return prog_body + "\n" + add
    return prog_body[:i] + add + prog_body[i:]


def vychozi_cesta() -> str | None:
    """styl kanceláře z knihovny učení: VYKRESY_STYL > VYKRESY_UCENI/_knihovna > projekty-uceni/_knihovna (i v hlavním checkoutu)"""
    import os
    if os.environ.get("VYKRESY_STYL"):
        return os.environ["VYKRESY_STYL"]
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    kandidati = [os.path.join(os.environ["VYKRESY_UCENI"], "_knihovna")] if os.environ.get("VYKRESY_UCENI") else []
    kandidati += [os.path.join(r, "projekty-uceni", "_knihovna") for r in (root, os.path.abspath(os.path.join(root, "..", "..", "..")))]
    for k in kandidati:
        p = os.path.join(k, "styl_kancelare.json")
        if os.path.isfile(p):
            return p
    return None


def z_argumentu(v, cesta_ok=None) -> dict | None:
    """parametr styl MCP serveru → kompaktní styl do modelu (None = bez stylu).
    v: true = styl z knihovny učení, cesta k JSON (ověří cesta_ok), objekt stylu, false / "" = bez stylu"""
    if v is None or v is False or v == "":
        return None
    if v is True:
        p = vychozi_cesta()
        if not p:
            raise FileNotFoundError("styl kanceláře nenalezen – vytvoř ho: python nastroje/uceni/uceni.py styl (nebo zadej cestu)")
        return kancelar.nacti_soubor(p).kompaktni()
    if isinstance(v, dict):
        return kancelar.nacti(v).kompaktni()
    if isinstance(v, str):
        p = cesta_ok(v) if cesta_ok else v
        return kancelar.nacti_soubor(p).kompaktni()
    raise ValueError("styl: čekám true, cestu k styl_kancelare.json nebo objekt stylu")
