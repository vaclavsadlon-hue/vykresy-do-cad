"""
Rozmístění popisků bez kolizí (zápis 28).

Výškové kóty, značky prvků (F1, ST1 …), texty krátkých kót a popisy otvorů se na ručním výkrese často
kreslí natěsno vedle sebe. V čistém výkrese se pak texty překrývají. Tady se každý popisek posune na
nejbližší volné místo, a když se posunul znatelně, dostane odkazovou čáru ke svému místu.

Čistý Python bez závislostí: používá ho `dxfout.py` (appka, Pyodide) i `autocad/vykresy_acad/generator.py`.
Souřadnice jsou v mm modelu (stavby); `S` je měřítko (mm modelu na 1 mm papíru).
"""
from __future__ import annotations

import math

CHAR_W = 0.62          # průměrná šířka znaku Arialu v násobcích výšky (číslice 0,556, velká písmena ~0,67)


def text_box(p, text, h, rot=0.0, align="mc"):
    """obdélník textu (x0, y0, x1, y1): align „mc“ = bod je střed, „bc“ = střed spodního okraje, „ml“ = vlevo uprostřed"""
    w = max(1, len(str(text))) * h * CHAR_W
    x, y = p
    if align == "bc":
        b = (-w / 2, 0.0, w / 2, h)
    elif align == "ml":
        b = (0.0, -h / 2, w, h / 2)
    else:
        b = (-w / 2, -h / 2, w / 2, h / 2)
    if abs((rot or 0) % 180 - 90) < 1:          # svislý text (čte se zdola): šířka jde do y
        b = (-b[3], b[0], -b[1], b[2])
    return (x + b[0], y + b[1], x + b[2], y + b[3])


def shift(b, dx, dy):
    return (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)


def grow(b, g):
    return (b[0] - g, b[1] - g, b[2] + g, b[3] + g)


def union(*bs):
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))


def overlap(a, b):
    """plocha průniku dvou obdélníků"""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def nearest_on_box(b, p):
    """nejbližší bod obdélníku k bodu p (bod uvnitř → p)"""
    return (min(max(p[0], b[0]), b[2]), min(max(p[1], b[1]), b[3]))


class Rozmisteni:
    """
    Postupné rozmisťování: pevné překážky (texty dlouhých kót, bubliny os, místnosti …) se zadají předem,
    pohyblivé popisky se umisťují jeden po druhém a každý umístěný se stane překážkou pro další.
    """

    def __init__(self, S: float, gap_paper: float = 0.6):
        self.S = float(S)
        self.gap = gap_paper * self.S
        self.boxes: list[tuple] = []
        self.moved: list[dict] = []

    def prekazka(self, box):
        if box:
            self.boxes.append(tuple(box))

    def cost(self, box, ignore=None):
        g = grow(box, self.gap)
        return sum(overlap(g, b) for b in self.boxes if b is not ignore)

    def volno(self, box):
        return self.cost(box) <= 0.0

    def kandidati(self, max_paper=14.0, step_paper=1.0, dirs=16, smery=None):
        """posuny (dx, dy) od nejbližších: nejdřív na místě, pak po kružnicích; smery = povolené směry (úhly °)"""
        out = [(0.0, 0.0)]
        S = self.S
        r = step_paper
        angs = smery if smery is not None else [90, 0, 270, 180] + [a for a in range(0, 360, 360 // dirs) if a % 90]
        while r <= max_paper + 1e-9:
            for a in angs:
                t = math.radians(a)
                out.append((r * S * math.cos(t), r * S * math.sin(t)))
            r += step_paper
        return out

    def umisti(self, box, kandidati=None, name=None, **kw):
        """vrátí posun (dx, dy) prvního volného kandidáta (jinak toho s nejmenším překryvem) a obsadí místo"""
        cands = kandidati if kandidati is not None else self.kandidati(**kw)
        best, bc = (0.0, 0.0), None
        for dx, dy in cands:
            b = shift(box, dx, dy)
            c = self.cost(b)
            if c <= 0.0:
                best, bc = (dx, dy), 0.0
                break
            if bc is None or c < bc - 1e-9:
                best, bc = (dx, dy), c
        nb = shift(box, *best)
        self.boxes.append(nb)
        if best != (0.0, 0.0):
            self.moved.append({"name": name, "dx": best[0], "dy": best[1], "box": nb, "overlap": bc})
        return best

    def odkaz(self, anchor, box, min_paper=1.5):
        """odkazová čára od kotvy k okraji posunutého popisku, nebo None, když je popisek u kotvy"""
        q = nearest_on_box(grow(box, 0.4 * self.S), anchor)
        if math.hypot(q[0] - anchor[0], q[1] - anchor[1]) < min_paper * self.S:
            return None
        return (tuple(anchor), q)


def kolize(boxes, gap=0.0):
    """počet dvojic obdélníků, které se překrývají (kontrola výsledku)"""
    n = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if overlap(grow(boxes[i], gap / 2), grow(boxes[j], gap / 2)) > 0:
                n += 1
    return n
