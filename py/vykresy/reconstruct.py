"""
Rekonstrukce výkresu = spojení toho, co přečetl Claude (význam), s tím, co změřilo
počítačové vidění (přesná poloha čar), a vyrovnání geometrie podle napsaných kót.

Princip "překreslení podle kót" (jak to dělá projektant v CADu):
  1. každá zeď/otvor/kóta od AI se přichytí na skutečné čáry ve skenu
  2. polohy líců zdí a hran otvorů se sloučí do souřadnicové mřížky X a Y
  3. kóty jsou rovnice "X_j − X_i = hodnota"; metodou nejmenších čtverců se najdou
     polohy mřížky, které nejlépe splní všechny kóty (a jen slabě se drží skenu)
  4. vše ostatní (texty, schody, symboly) se přepočte stejnou deformací
Výsledek: geometrie přesně podle kót, i když je papír sražený nebo kresba nepřesná.
Co nesedí (kóta v rozporu s ostatními, plocha místnosti nesouhlasí, zeď bez důkazu ve skenu…),
se zapíše do upozornění a do hladiny KONTROLA.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

import numpy as np

STD_THICKNESS = [65, 80, 100, 115, 125, 140, 150, 175, 200, 240, 250, 290, 300, 365, 375, 400, 440, 450, 500, 600, 750, 900]
TEXT_HEIGHTS = [1.8, 2.5, 3.5, 5.0, 7.0, 10.0]
# běžná měřítka stavebních výkresů (pro tisk, když měřítko na výkrese chybí – zápis 25)
STD_SCALES = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000]


def std_scale(s):
    """nejbližší běžné měřítko (logaritmicky)"""
    return min(STD_SCALES, key=lambda v: abs(math.log(v / max(1e-9, s))))
HEAVY = {"reinforced_concrete": 6, "concrete": 5, "stone": 4, "brick": 3, "block": 3, "wood": 2, "partition": 1, "insulation": 1, "unknown": 2}


def _seg_len(s):
    return math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])


def _orient(x1, y1, x2, y2, tol_deg=4.0):
    a = abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 180
    if a < tol_deg or a > 180 - tol_deg:
        return "h"
    if abs(a - 90) < tol_deg:
        return "v"
    return "d"


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def parse_value_mm(text, unit_hint="cm"):
    """'360' → 3600 (cm), '12⁵' → 125, '3,60' → 3600 (m), '1 245' … vrací None, když nejde"""
    if text is None:
        return None
    s = str(text).strip().replace(" ", "")
    sup = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9"}
    extra = "".join(sup.get(c, "") for c in s)
    s = "".join(c for c in s if c not in sup)
    m = re.fullmatch(r"(\d+)([.,](\d+))?", s)
    if not m:
        return None
    if m.group(2):
        val = float(m.group(1) + "." + m.group(3))
        return val * 1000 if unit_hint in ("m", "cm") and val < 100 else val
    v = float(m.group(1))
    if unit_hint == "mm":
        return v
    if unit_hint == "m":
        return v * 1000
    return v * 10 + (float(extra) if extra else 0.0)


class Reconstructor:
    def __init__(self, ai: dict, lw, dpi: float, sheet_px, scale_den: float | None = None, options: dict | None = None):
        self.ai = ai
        self.lw = lw
        self.dpi = dpi
        self.W, self.H = sheet_px
        self.opt = options or {}
        self.warn = []
        d = ai.get("drawing") or {}
        self.S = float(scale_den or d.get("scale_denominator") or self.opt.get("scale_den") or 100)
        self.unit = d.get("dimension_unit") or "cm"
        self.mm_paper = 25.4 / dpi                 # mm papíru na 1 px
        # očekávaná nepřesnost souřadnic od AI (směrodatná odchylka v px); Claude se běžně
        # mýlí o 0,3–1 % šířky listu. Po přichycení zdí se odhadne ze skutečných odchylek.
        self.sig_ai = float(self.opt.get("ai_sigma_pct", 0.8)) / 100 * max(self.W, self.H)

    # --------------------------------------------------------------- pomocné
    def P(self, mm_paper):
        return mm_paper / self.mm_paper            # mm papíru → px

    def orient_ai(self, x1, y1, x2, y2, base_deg=4.0):
        """směr prvku od AI; tolerance roste s nepřesností AI (krátký prvek má nejistý úhel)"""
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 1e-6:
            return "h"
        tol = max(base_deg, math.degrees(math.atan2(2.5 * self.sig_ai * math.sqrt(2), L)))
        return _orient(x1, y1, x2, y2, min(tol, 20.0))

    def w(self, level, text, x=None, y=None, kind="general"):
        self.warn.append({"level": level, "text": text, "x": x, "y": y, "kind": kind})

    # --------------------------------------------------------------- 1) měřítko
    def initial_scale(self):
        k0 = self.mm_paper * self.S
        ratios = []
        for dm in self.ai.get("dimensions", []):
            v = dm.get("value_mm")
            if v is None:
                v = parse_value_mm(dm.get("value_text"), self.unit)
                dm["value_mm"] = v
            if not v:
                continue
            o = _orient(dm["x1"], dm["y1"], dm["x2"], dm["y2"], 10)
            L = abs(dm["x2"] - dm["x1"]) if o == "h" else abs(dm["y2"] - dm["y1"]) if o == "v" else math.hypot(dm["x2"] - dm["x1"], dm["y2"] - dm["y1"])
            if L > self.P(5):
                ratios.append(v / L)
        self.k = k0
        self.S_ann = self.S                      # měřítko pro tisk (texty, kóty, rozvržení)
        self.scale_given = bool((self.ai.get("drawing") or {}).get("scale_denominator"))
        if ratios:
            kd = float(np.median(ratios))
            if not self.scale_given:
                self.k = kd
                self.S = round(kd / self.mm_paper)
                self.S_ann = std_scale(self.S)
                self.w("warn", f"Měřítko na výkrese nenalezeno – z kót vychází ≈ 1:{self.S:.0f}, pro tisk zvoleno 1:{self.S_ann}. Potvrďte měřítko.",
                       None, None, "scale")
            elif abs(kd - k0) / k0 < 0.15:
                self.k = kd                       # sražení papíru / nepřesná kresba
                if abs(kd - k0) / k0 > 0.01:
                    self.w("info", f"Výkres je proti měřítku 1:{self.S:.0f} o {((kd / k0) - 1) * 100:+.1f} % (sražený papír nebo nepřesná kresba) – geometrie se řídí kótami.")
            else:
                self.w("warn", f"Kóty neodpovídají měřítku 1:{self.S:.0f} (vychází ≈ 1:{kd / self.mm_paper:.0f}). Použity kóty – zkontrolujte měřítko.")
                self.k = kd
        return self.k

    # --------------------------------------------------------------- 2) přichycení zdí na čáry ve skenu
    def _ax(self, o):
        """pomocné funkce pro zeď/kótu orientace o: (souběžné čáry, kolmé čáry, poloha napříč, rozsah podél)"""
        if o == "h":
            return (self.lw.h, self.lw.v, lambda s: (s["y1"] + s["y2"]) / 2, lambda s: (s["x1"], s["x2"]))
        return (self.lw.v, self.lw.h, lambda s: (s["x1"] + s["x2"]) / 2, lambda s: (s["y1"], s["y2"]))

    def _band_rect(self, o, f1, f2, a0, a1):
        return (a0, f1, a1, f2) if o == "h" else (f1, a0, f2, a1)

    def _face_groups(self, o, c, a0, a1, radius):
        """souběžné čáry v pásu c±radius, které leží podél úseku a0..a1, sloučené podle polohy"""
        par, _, key, ext = self._ax(o)
        L = max(1.0, a1 - a0)
        items = []
        for s in par:
            p = key(s)
            if abs(p - c) > radius:
                continue
            e0, e1 = ext(s)
            ov = _overlap(a0, a1, e0, e1)
            if ov < self.P(1.5):
                continue
            items.append((p, s, ov))
        items.sort(key=lambda t: t[0])
        groups = []
        for p, s, ov in items:
            if groups and p - groups[-1]["last"] <= self.P(0.3) and abs(s["t"] - groups[-1]["t"]) < self.P(0.8):
                g = groups[-1]
                g["sum"] += p * ov
                g["w"] += ov
                g["last"] = p
                g["segs"].append(s)
            else:
                groups.append({"sum": p * ov, "w": ov, "last": p, "segs": [s], "t": s["t"]})
        for g in groups:
            g["pos"] = g["sum"] / g["w"]
            g["cov"] = min(1.0, g["w"] / L)
            g["t"] = float(np.average([s["t"] for s in g["segs"]], weights=[max(1.0, _overlap(a0, a1, *ext(s))) for s in g["segs"]]))
        return groups

    def snap_walls(self, sig=None):
        """
        Každou zeď od AI přichytí na dvojici souběžných čar (líce) nebo na plnou čáru.
        Kandidáti se hledají v širokém okolí (AI se může splést o ~1 % listu); rozhoduje
        skóre: délka líců podél zdi × šrafa mezi nimi × shoda tloušťky × blízkost k AI.
        """
        sig = sig or self.sig_ai
        out = []
        for i, wl in enumerate(self.ai.get("walls", [])):
            x1, y1, x2, y2 = wl["x1"], wl["y1"], wl["x2"], wl["y2"]
            o = self.orient_ai(x1, y1, x2, y2)
            if wl.get("thickness_mm"):
                t0 = wl["thickness_mm"] / self.k
                t_sig = 0.18 * t0 + 2
            else:
                t0 = wl.get("thickness_px") or self.P(3)
                t_sig = 0.3 * t0 + 2
            mat = wl.get("material") or "unknown"
            rec = {"i": i, "o": o, "material": mat, "t_mm_ai": wl.get("thickness_mm"), "evidence": "ai", "src": wl, "score": 0.0}
            if o == "d":
                rec.update(x1=x1, y1=y1, x2=x2, y2=y2, t=t0)
                out.append(rec)
                continue
            if o == "h":
                c, a0, a1 = (y1 + y2) / 2, min(x1, x2), max(x1, x2)
            else:
                c, a0, a1 = (x1 + x2) / 2, min(y1, y2), max(y1, y2)
            sig_c = sig / math.sqrt(2)                       # střed je průměr dvou souřadnic
            radius = 1.6 * t0 / 2 + 3 * sig_c
            groups = self._face_groups(o, c, a0, a1, radius)
            best, bscore = None, 0.0
            prior = lambda m: math.exp(-0.5 * ((m - c) / sig_c) ** 2)
            # a) plná (vyčerněná) zeď
            for g in groups:
                if g["t"] >= 0.55 * t0:
                    sc = g["cov"] * prior(g["pos"]) * math.exp(-0.5 * ((g["t"] - t0) / t_sig) ** 2) * 1.2
                    if sc > bscore:
                        bscore, best = sc, ((g["pos"] - g["t"] / 2, g["pos"] + g["t"] / 2), "plná zeď")
            # b) dvojice tenkých čar (líce zdi) – šrafa mezi nimi je silný důkaz
            thin = [g for g in groups if g["t"] < 0.55 * t0]
            for ga in thin:
                for gb in thin:
                    sp = gb["pos"] - ga["pos"]
                    if not (0.5 * t0 < sp < 1.8 * t0):
                        continue
                    fill = self.lw.ink_fraction(self._band_rect(o, ga["pos"] + 2, gb["pos"] - 2, a0, a1))
                    sc = (min(ga["cov"], gb["cov"]) * (0.35 + min(1.0, fill / 0.06))
                          * math.exp(-0.5 * ((sp - t0) / t_sig) ** 2) * prior((ga["pos"] + gb["pos"]) / 2))
                    if sc > bscore:
                        bscore, best = sc, ((ga["pos"], gb["pos"]), "líce zdi")
            # c) jen jedna čára – druhý líc dopočítáme z tloušťky; stranu poznáme podle šrafy
            if best is None and thin:
                g = max(thin, key=lambda g: g["cov"] * prior(g["pos"] - t0 / 2) + g["cov"] * prior(g["pos"] + t0 / 2))
                f = g["pos"]
                d_plus = self.lw.ink_fraction(self._band_rect(o, f + 2, f + t0 - 2, a0, a1))
                d_minus = self.lw.ink_fraction(self._band_rect(o, f - t0 + 2, f - 2, a0, a1))
                if abs(d_plus - d_minus) > 0.01:
                    faces = (f, f + t0) if d_plus > d_minus else (f - t0, f)
                else:
                    faces = (f, f + t0) if f < c else (f - t0, f)
                best, bscore = (faces, "jeden líc"), 0.01
            if best is None:
                faces = (c - t0 / 2, c + t0 / 2)
                self.w("warn", f"Zeď č. {i + 1} nemá oporu ve skenu (jen podle AI) – zkontrolujte polohu.", (x1 + x2) / 2, (y1 + y2) / 2, "wall")
            else:
                faces, rec["evidence"] = best
            rec.update(f1=min(faces), f2=max(faces), a0=a0, a1=a1, t=abs(faces[1] - faces[0]), c_ai=c, score=bscore,
                       a0_ai=a0, a1_ai=a1)
            # kontrola tloušťky proti AI
            if wl.get("thickness_mm"):
                meas = rec["t"] * self.k
                if abs(meas - wl["thickness_mm"]) > max(40, 0.25 * wl["thickness_mm"]):
                    self.w("info", f"Zeď č. {i + 1}: AI uvádí tloušťku {wl['thickness_mm']:.0f} mm, ve skenu ≈ {meas:.0f} mm.", None, None, "wall")
            out.append(rec)
        self.walls = out
        return out

    def estimate_ai_sigma(self):
        """skutečná nepřesnost AI odhadnutá z odchylek přichycených zdí (robustně, medián)"""
        dev = [abs((w["f1"] + w["f2"]) / 2 - w["c_ai"]) * math.sqrt(2) for w in self.walls
               if w["o"] != "d" and w["evidence"] in ("líce zdi", "plná zeď")]
        if len(dev) >= 3:
            s = 1.4826 * float(np.median(dev)) * 1.25
            lo, hi = 0.25 / 100 * max(self.W, self.H), 1.5 / 100 * max(self.W, self.H)
            self.sig_ai = float(np.clip(s, lo, hi))
        return self.sig_ai

    def _face_line_ends(self, wl):
        """kde ve skenu končí líce zdi (krajní body čar na lících) – odhad skutečných konců zdi"""
        par, _, key, ext = self._ax(wl["o"])
        r = 3 * self.sig_ai
        lo, hi = [], []
        for f in (wl["f1"], wl["f2"]):
            segs = [s for s in par if abs(key(s) - f) < self.P(0.4) and s["t"] < self.P(1.2)
                    and _overlap(wl["a0"] - r, wl["a1"] + r, *ext(s)) > 0]
            if segs:
                lo.append(min(ext(s)[0] for s in segs))
                hi.append(max(ext(s)[1] for s in segs))
        return (float(np.median(lo)) if lo else None, float(np.median(hi)) if hi else None)

    def snap_wall_ends(self):
        """konce zdí dotáhneme na líce kolmých zdí (rohy, napojení příček)"""
        tol = max(self.P(2.0), 2.5 * self.sig_ai)
        for wl in self.walls:
            if wl["o"] == "d":
                continue
            perp = [p for p in self.walls if p["o"] == ("v" if wl["o"] == "h" else "h")]
            fl0, fl1 = self._face_line_ends(wl)
            mid = (wl["f1"] + wl["f2"]) / 2
            for end, fl in (("a0", fl0), ("a1", fl1)):
                pos = wl[end]
                best, bd = None, 1e9
                for p in perp:
                    # kolmá zeď musí v ose naší zdi existovat
                    if not (p["a0"] - tol <= mid <= p["a1"] + tol):
                        continue
                    if p["f1"] <= pos <= p["f2"]:
                        d = 0.0
                    else:
                        d = min(abs(pos - p["f1"]), abs(pos - p["f2"]))
                    # konec čáry líce ve skenu podporuje tuto kolmou zeď
                    if fl is not None and p["f1"] - self.P(1.0) <= fl <= p["f2"] + self.P(1.0):
                        d *= 0.3
                    if d < bd and d <= tol:
                        bd, best = d, p
                if best is None:
                    if fl is not None and abs(fl - pos) < tol:
                        wl[end] = fl
                    continue
                same = HEAVY.get(best["material"], 2) == HEAVY.get(wl["material"], 2)
                other_end = wl["a1"] if end == "a0" else wl["a0"]
                near = best["f1"] if abs(other_end - best["f1"]) < abs(other_end - best["f2"]) else best["f2"]
                far = best["f2"] if near == best["f1"] else best["f1"]
                # stejný materiál = zdi se prolínají (konec na vzdáleném líci), jinak příčka končí na bližším
                if same and (best["f1"] - self.P(0.5) <= pos <= best["f2"] + self.P(0.5) or
                             (fl is not None and best["f1"] - self.P(0.5) <= fl <= best["f2"] + self.P(0.5))):
                    wl[end] = far
                else:
                    wl[end] = near
                wl[end + "_ref"] = best["i"]

    # --------------------------------------------------------------- 3) otvory
    def _wall_profile(self, wl, a0, a1, which="residual"):
        """průměrný inkoust přes tloušťku zdi (bez líců) podél osy zdi v úseku a0..a1"""
        src = self.lw.residual if which == "residual" else self.lw.ink
        Hh, Ww = src.shape
        m = max(1, int(round(min(self.P(0.35), 0.18 * (wl["f2"] - wl["f1"])))))
        f1, f2 = int(round(wl["f1"])) + m, int(round(wl["f2"])) - m + 1
        if f2 - f1 < 2:
            f1, f2 = int(wl["f1"]), int(wl["f2"]) + 1
        a0, a1 = int(max(0, a0)), int(min(Ww if wl["o"] == "h" else Hh, a1))
        if a1 - a0 < 5:
            return a0, np.zeros(0)
        if wl["o"] == "h":
            band = src[max(0, f1):min(Hh, f2), a0:a1]
            return a0, (band.mean(0) if band.size else np.zeros(0))
        band = src[a0:a1, max(0, f1):min(Ww, f2)]
        return a0, (band.mean(1) if band.size else np.zeros(0))

    def _jamb_candidates(self, wl, lo, hi):
        """
        Možná ostění v úseku lo..hi podél zdi: [(poloha, váha důkazu)]
          1,0  krátká kolmá čára přes tloušťku zdi (ostění okna, rám)
          0,9  plný příčný pruh v profilu (ostění dveří v tenké příčce – kratší než nejkratší čára)
          0,7  konec čáry líce zdi (líc se v otvoru přeruší)
          0,4  okraj úseku bez šrafy
        """
        perp, _, key_p, ext_p = self._ax("v" if wl["o"] == "h" else "h")
        par, _, key, ext = self._ax(wl["o"])
        t = wl["f2"] - wl["f1"]
        out = []
        for s in perp:
            p = key_p(s)
            if not (lo <= p <= hi):
                continue
            e0, e1 = ext_p(s)
            if _overlap(wl["f1"], wl["f2"], e0, e1) < 0.6 * t:
                continue
            if (e1 - e0) > 2.5 * t + self.P(1):
                # dlouhá čára je ostění jen tehdy, když na líci začíná (ostění + křídlo dveří)
                tol_f = self.P(0.8)
                if (abs(e0 - wl["f1"]) < tol_f or abs(e1 - wl["f2"]) < tol_f) and not (
                        e0 < wl["f1"] - tol_f and e1 > wl["f2"] + tol_f):
                    out.append((p, 0.9))
                continue
            out.append((p, 1.0))
        # konce čar na lících
        for f in (wl["f1"], wl["f2"]):
            for s in par:
                if abs(key(s) - f) > self.P(0.4) or s["t"] > self.P(1.2):
                    continue
                for e in ext(s):
                    if lo <= e <= hi:
                        out.append((e, 0.7))
        # profil přes tloušťku zdi (zbytek po odečtení svislých/vodorovných čar = šrafa, ostění v příčce)
        a0, prof = self._wall_profile(wl, lo, hi, "residual")
        if len(prof) >= 5:
            k = max(1, int(self.P(0.12)))
            sm = np.convolve(prof, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
            # plné příčné pruhy (ostění kreslené přes tenkou příčku) – úzké úseky s vysokým pokrytím
            hiv = prof >= 0.6
            i = 0
            while i < len(hiv):
                if hiv[i]:
                    j = i
                    while j < len(hiv) and hiv[j]:
                        j += 1
                    if (j - i) <= self.P(1.2):
                        out.append((a0 + (i + j) / 2, 0.9))
                    i = j
                else:
                    i += 1
            # úseky bez šrafy
            level = float(np.percentile(sm, 75))
            if level > 0.03:
                empty = sm < 0.25 * level
                i = 0
                while i < len(empty):
                    if empty[i]:
                        j = i
                        while j < len(empty) and empty[j]:
                            j += 1
                        if j - i > self.P(2.0):
                            out += [(a0 + i, 0.4), (a0 + j, 0.4)]
                        i = j
                    else:
                        i += 1
        # sloučení blízkých kandidátů (ponecháme silnější důkaz)
        out.sort()
        merged = []
        for p, wgt in out:
            if merged and p - merged[-1][0] < self.P(0.35):
                q, wq = merged[-1]
                if wgt > wq:
                    merged[-1] = (p, wgt)
                elif wgt == wq:
                    merged[-1] = ((p + q) / 2, wgt)
            else:
                merged.append((p, wgt))
        return merged

    def snap_openings(self):
        ops = []
        sig = self.sig_ai
        for j, op in enumerate(self.ai.get("openings", [])):
            mx, my = (op["x1"] + op["x2"]) / 2, (op["y1"] + op["y2"]) / 2
            dx, dy = abs(op["x2"] - op["x1"]), abs(op["y2"] - op["y1"])
            o_op = "h" if dx >= dy else "v"
            orient_sure = max(dx, dy) > 2.5 * sig and max(dx, dy) > 2 * min(dx, dy)
            best, bd = None, 1e18
            for wl in self.walls:
                if wl["o"] == "d":
                    continue
                if orient_sure and wl["o"] != o_op:
                    continue
                along, across = (mx, my) if wl["o"] == "h" else (my, mx)
                out_along = max(0.0, wl["a0"] - along, along - wl["a1"])
                d = 0 if wl["f1"] <= across <= wl["f2"] else min(abs(across - wl["f1"]), abs(across - wl["f2"]))
                cost = (d ** 2 + out_along ** 2) / sig ** 2
                if cost < bd:
                    bd, best = cost, wl
            if best is None or bd > 16:
                self.w("warn", f"Otvor „{op.get('label') or op.get('kind')}“ se nepodařilo přiřadit ke zdi.", mx, my, "opening")
                continue
            wl = best
            o0, o1 = sorted((op["x1"], op["x2"])) if wl["o"] == "h" else sorted((op["y1"], op["y2"]))
            w_ai = o1 - o0
            if op.get("width_mm"):
                w_exp, w_sig = op["width_mm"] / self.k, max(self.P(0.5), 0.05 * op["width_mm"] / self.k)
            else:
                w_exp, w_sig = w_ai, 1.5 * sig
            lo, hi = o0 - 3 * sig, o1 + 3 * sig
            cands = self._jamb_candidates(wl, lo, hi)
            # profil šrafy – uvnitř otvoru má být prázdno
            pa0, prof = self._wall_profile(wl, lo - self.P(2), hi + self.P(2), "residual")
            level = float(np.percentile(prof, 75)) if len(prof) else 0.0

            def interior(pa, pb):
                if level <= 0.03 or len(prof) == 0:
                    return 0.0
                i0 = int(pa - pa0 + self.P(0.5))
                i1 = int(pb - pa0 - self.P(0.5))
                if i1 - i0 < 3:
                    return 0.0
                seg = prof[max(0, i0):max(0, i1)]
                if len(seg) == 0:
                    return 0.0
                return float(np.clip(1 - seg.mean() / level, 0, 1))      # 1 = úplně bez šrafy

            bestp, bcost = None, 1e18
            ca = [c for c in cands if abs(c[0] - o0) < 3 * sig] + [None]
            cb = [c for c in cands if abs(c[0] - o1) < 3 * sig] + [None]
            for a in ca:
                for b in cb:
                    if a is None and b is None:
                        pa, pb = o0 + (w_ai - w_exp) / 2, o1 - (w_ai - w_exp) / 2
                    elif a is None:
                        pb = b[0]
                        pa = pb - w_exp
                    elif b is None:
                        pa = a[0]
                        pb = pa + w_exp
                    else:
                        pa, pb = a[0], b[0]
                    if pb - pa < self.P(2):
                        continue
                    cost = 0.5 * (((pa - o0) / sig) ** 2 + ((pb - o1) / sig) ** 2) + 0.5 * (((pb - pa) - w_exp) / w_sig) ** 2
                    cost -= 3.0 * ((a[1] if a else 0) + (b[1] if b else 0))
                    cost -= 3.0 * interior(pa, pb)
                    if cost < bcost:
                        bcost, bestp = cost, (pa, pb, a, b)
            pa, pb, a, b = bestp
            if a is None and b is None:
                self.w("info", f"Otvor „{op.get('label') or op.get('kind')}“: ostění nenalezeno ve skenu, poloha podle AI.", mx, my, "opening")
            rec = {"j": j, "wall": wl["i"], "o0": pa, "o1": pb, "kind": op.get("kind", "opening"), "src": op,
                   "evidence": ((a[1] if a else 0) + (b[1] if b else 0))}
            ops.append(rec)
        self.openings = ops
        return ops

    # --------------------------------------------------------------- 4) kóty – přichycení na pomocné čáry
    def _dim_line_cands(self, o, pos, e0, e1, radius):
        """tenké souběžné čáry, které mohou být kótovací čarou této kóty: [(poloha, pokrytí)]"""
        par, _, key, ext = self._ax(o)
        L = max(1.0, e1 - e0)
        out = []
        for s in par:
            p = key(s)
            if abs(p - pos) > radius or s["t"] > self.P(0.6):
                continue
            ov = _overlap(e0 - self.P(1), e1 + self.P(1), *ext(s))
            if ov < 0.5 * L:
                continue
            out.append((p, ov / L))
        out.sort()
        merged = []
        for p, c in out:
            if merged and p - merged[-1][0] < self.P(0.3):
                merged[-1] = ((merged[-1][0] + p) / 2, max(merged[-1][1], c))
            else:
                merged.append((p, c))
        return merged

    def _ext_lines(self, o, line_pos):
        """polohy pomocných (vynášecích) čar, které kříží kótovací čáru"""
        perp, _, key, ext = self._ax("v" if o == "h" else "h")
        xs = sorted(key(s) for s in perp if ext(s)[0] - self.P(0.6) <= line_pos <= ext(s)[1] + self.P(0.6))
        # doplněk: krátké/slabé pomocné čáry, které detekce úseček nezachytí – sloupce inkoustu
        # těsně nad i pod kótovací čarou (text kóty bývá jen na jedné straně)
        ink = self.lw.ink
        Hh, Ww = ink.shape
        lp = int(round(line_pos))
        d0, d1 = max(2, int(round(self.P(0.35)))), max(4, int(round(self.P(1.0))))
        if o == "h" and d1 < lp < Hh - d1:
            above = ink[lp - d1:lp - d0, :].mean(0)
            below = ink[lp + d0:lp + d1, :].mean(0)
        elif o == "v" and d1 < lp < Ww - d1:
            above = ink[:, lp - d1:lp - d0].mean(1)
            below = ink[:, lp + d0:lp + d1].mean(1)
        else:
            above = below = None
        if above is not None:
            both = np.minimum(above, below)
            hit = both >= 0.6
            i, n = 0, len(hit)
            while i < n:
                if hit[i]:
                    j = i
                    while j < n and hit[j]:
                        j += 1
                    if j - i <= self.P(0.8):
                        wts = both[i:j]
                        xs.append(float((np.arange(i, j) * wts).sum() / wts.sum()) + 0.5)
                    i = j
                else:
                    i += 1
            xs.sort()
        merged = []
        for p in xs:
            if merged and p - merged[-1][-1] < self.P(0.25):
                merged[-1].append(p)
            else:
                merged.append([p])
        return [float(np.mean(m)) for m in merged]

    def snap_dims(self):
        """
        Kóty se přichytí po celých řetězcích: nejdřív kótovací čára (s ověřením, že na ní
        sedí pomocné čáry ve vzdálenostech odpovídajících hodnotám), pak se body řetězce
        přiřadí pomocným čarám společně (Viterbi) – vzdálenosti musí sedět s hodnotami kót,
        poloha od AI je jen vodítko. Jedna špatně přečtená hodnota řetězec nerozbije.
        """
        sig = self.sig_ai
        k_of = lambda o: self.k_axis.get("x" if o == "h" else "y", self.k) if hasattr(self, "k_axis") else self.k
        dims = []
        all_dims = self.ai.get("dimensions", [])
        orients = [self.orient_ai(dm["x1"], dm["y1"], dm["x2"], dm["y2"], 10) for dm in all_dims]
        # krátká kóta (např. „15“ přes příčku) má od AI nejistý směr – převezme ho od
        # sousedních kót v řetězci, se kterými sdílí koncový bod
        for n, dm in enumerate(all_dims):
            L = math.hypot(dm["x2"] - dm["x1"], dm["y2"] - dm["y1"])
            if orients[n] != "d" and L > 4 * sig:
                continue
            if L > 8 * sig:
                continue
            votes = defaultdict(float)
            for m2, d2 in enumerate(all_dims):
                if m2 == n or orients[m2] == "d":
                    continue
                for (ax, ay) in ((dm["x1"], dm["y1"]), (dm["x2"], dm["y2"])):
                    for (bx, by) in ((d2["x1"], d2["y1"]), (d2["x2"], d2["y2"])):
                        dd = math.hypot(ax - bx, ay - by)
                        if dd < 3 * sig:
                            votes[orients[m2]] += 1.0 / (1.0 + dd / sig)
            if votes:
                orients[n] = max(votes, key=votes.get)
            elif orients[n] == "d" and L < 4 * sig:
                orients[n] = "h" if abs(dm["x2"] - dm["x1"]) >= abs(dm["y2"] - dm["y1"]) else "v"
        for n, dm in enumerate(all_dims):
            o = orients[n]
            if o == "d":
                dims.append({"n": n, "o": "d", "src": dm})
                continue
            if o == "h":
                line_ai, (e0, e1) = (dm["y1"] + dm["y2"]) / 2, sorted((dm["x1"], dm["x2"]))
            else:
                line_ai, (e0, e1) = (dm["x1"] + dm["x2"]) / 2, sorted((dm["y1"], dm["y2"]))
            v = dm.get("value_mm")
            L_exp = v / k_of(o) if v else None
            # výběr kótovací čáry: blízko AI a s pomocnými čarami, které sedí na hodnotu kóty
            best_line, bcost = (line_ai, None), 1e18
            for p, cov in self._dim_line_cands(o, line_ai, e0, e1, 3 * sig / math.sqrt(2) + self.P(1)):
                ext_l = self._ext_lines(o, p)
                fit = 6.0
                if L_exp:
                    for a in ext_l:
                        if abs(a - e0) > 3 * sig:
                            continue
                        for b in ext_l:
                            if b <= a or abs(b - e1) > 3 * sig:
                                continue
                            f = min(6.0, 0.5 * (((b - a) - L_exp) / max(self.P(0.4), 0.01 * L_exp)) ** 2)
                            f += 0.25 * (((a - e0) / sig) ** 2 + ((b - e1) / sig) ** 2)
                            fit = min(fit, f)
                cost = 0.5 * ((p - line_ai) / (sig / math.sqrt(2))) ** 2 + fit - 1.0 * cov
                if cost < bcost:
                    bcost, best_line = cost, (p, ext_l)
            line_pos, ext_l = best_line
            if ext_l is None:
                ext_l = self._ext_lines(o, line_pos)
            dims.append({"n": n, "o": o, "e0_ai": e0, "e1_ai": e1, "e0": e0, "e1": e1, "s0": False, "s1": False,
                         "line": line_pos, "line_snapped": best_line[1] is not None, "ext": ext_l,
                         "value": v, "text": dm.get("value_text"), "src": dm})
        # řetězce = kóty na téže kótovací čáře, navazující na sebe
        for o in ("h", "v"):
            ds = sorted([d for d in dims if d["o"] == o], key=lambda d: d["line"])
            groups = []
            for d in ds:
                tol_line = self.P(0.5) if d["line_snapped"] else self.P(1.5)
                if groups and abs(groups[-1][-1]["line"] - d["line"]) < tol_line:
                    groups[-1].append(d)
                else:
                    groups.append([d])
            for g in groups:
                g.sort(key=lambda d: (d["e0_ai"] + d["e1_ai"]) / 2)
                chains = [[g[0]]]
                for d in g[1:]:
                    prev = chains[-1][-1]
                    gap = abs(d["e0_ai"] - prev["e1_ai"])
                    if gap < max(3 * sig, 0.3 * min(d["e1_ai"] - d["e0_ai"], prev["e1_ai"] - prev["e0_ai"])):
                        chains[-1].append(d)
                    else:
                        chains.append([d])
                for ch in chains:
                    self._snap_chain(ch, k_of(o), sig)
        for d in dims:
            if d["o"] != "d":
                d["snapped"] = int(d["s0"]) + int(d["s1"])
        self.dims = dims
        return dims

    def _snap_chain(self, ch, k, sig):
        """Viterbi: body řetězce → pomocné čáry (nebo nic), vzdálenosti mají odpovídat hodnotám kót"""
        ext_l = sorted(set().union(*[set(d["ext"]) for d in ch])) if ch else []
        m = len(ch)
        ai_pts = [ch[0]["e0_ai"]] + [(ch[i - 1]["e1_ai"] + ch[i]["e0_ai"]) / 2 for i in range(1, m)] + [ch[-1]["e1_ai"]]
        sig_pt = [sig] + [sig / math.sqrt(2)] * (m - 1) + [sig]
        cands = []
        for i, p in enumerate(ai_pts):
            cs = [c for c in ext_l if abs(c - p) < 3.5 * sig_pt[i]]
            cands.append(cs + [None])
        NONE_PEN, CAP = 6.0, 3.0

        def unary(i, c):
            return NONE_PEN if c is None else 0.5 * ((c - ai_pts[i]) / sig_pt[i]) ** 2

        def binary(i, ca, cb):                      # mezi bodem i a i+1 (kóta ch[i])
            v = ch[i]["value"]
            if ca is None or cb is None or not v:
                return 0.0
            Lx = v / k
            if cb - ca < self.P(0.5):
                # krátká kóta pod rozlišením čar: oba konce na téže (sloučené) čáře – rozdělí je až _tiny_dims
                return 0.5 if Lx < self.P(1.5) else 50.0
            r = ((cb - ca) - Lx) / max(self.P(0.4), 0.012 * Lx)
            return min(CAP, 0.5 * r * r)

        cost = [{ci: unary(0, c) for ci, c in enumerate(cands[0])}]
        back = [{}]
        for i in range(1, m + 1):
            cur, bk = {}, {}
            for ci, c in enumerate(cands[i]):
                u = unary(i, c)
                best, arg = 1e18, None
                for pj, pc in enumerate(cands[i - 1]):
                    val = cost[-1][pj] + binary(i - 1, pc, c)
                    if val < best:
                        best, arg = val, pj
                cur[ci], bk[ci] = best + u, arg
            cost.append(cur)
            back.append(bk)
        ci = min(cost[-1], key=cost[-1].get)
        path = [ci]
        for i in range(m, 0, -1):
            ci = back[i][ci]
            path.append(ci)
        path.reverse()
        pts = [cands[i][path[i]] for i in range(m + 1)]
        # body bez pomocné čáry dopočítáme od souseda podle hodnoty kóty
        snapped = [p is not None for p in pts]
        guesses = [None] * (m + 1)
        for _ in range(2):
            for i in range(m + 1):
                if pts[i] is not None:
                    continue
                guess = None
                if i > 0 and pts[i - 1] is not None and ch[i - 1]["value"]:
                    guess = pts[i - 1] + ch[i - 1]["value"] / k
                elif i < m and pts[i + 1] is not None and ch[i]["value"]:
                    guess = pts[i + 1] - ch[i]["value"] / k
                if guess is not None:
                    guesses[i] = guess
                    near = [c for c in ext_l if abs(c - guess) < self.P(1.0)]
                    if near:
                        pts[i] = min(near, key=lambda c: abs(c - guess))
                        snapped[i] = True
        for i in range(m + 1):
            if pts[i] is None:
                # bez pomocné čáry: poloha od souseda podle hodnoty kóty je lepší než souřadnice AI
                g = guesses[i]
                pts[i] = g if (g is not None and abs(g - ai_pts[i]) < 3.5 * sig_pt[i]) else ai_pts[i]
        for i, d in enumerate(ch):
            d["e0"], d["e1"] = pts[i], pts[i + 1]
            d["s0"], d["s1"] = snapped[i], snapped[i + 1]
            d["prev_n"] = ch[i - 1]["n"] if i > 0 else None          # sousedé v řetězci (sdílené body)
            d["next_n"] = ch[i + 1]["n"] if i < m - 1 else None

    # --------------------------------------------------------------- 5) mřížka a vyrovnání podle kót
    def _cluster(self, items, tol):
        """items: [(poloha_px, váha, tag)] → clustery {px, members}"""
        items = sorted(items, key=lambda t: t[0])
        clusters = []
        for p, wgt, tag in items:
            if clusters and p - clusters[-1]["max"] <= tol:
                c = clusters[-1]
                c["sum"] += p * wgt
                c["w"] += wgt
                c["max"] = p
                c["tags"].append(tag)
            else:
                clusters.append({"sum": p * wgt, "w": wgt, "max": p, "tags": [tag]})
        for c in clusters:
            c["px"] = c["sum"] / c["w"]
        return clusters

    def solve_axis(self, axis, virt=None, commit=True):
        """axis 'x' (svislé líce, kóty vodorovné) nebo 'y'.
        virt: [(tagy, posun px)] – body přesunuté do vlastního (virtuálního) bodu mřížky (krátké kóty pod rozlišením čar).
        commit=False: jen výpočet (bez upozornění a bez zápisu do kót) – pro porovnání variant."""
        items = []
        vo = "v" if axis == "x" else "h"      # zdi, jejichž líce určují souřadnici
        ho = "h" if axis == "x" else "v"      # zdi, jejichž konce/otvory určují souřadnici
        for wl in self.walls:
            if wl["o"] == vo:
                items += [(wl["f1"], 3.0, ("wf1", wl["i"])), (wl["f2"], 3.0, ("wf2", wl["i"]))]
            elif wl["o"] == ho:
                items += [(wl["a0"], 1.0, ("wa0", wl["i"])), (wl["a1"], 1.0, ("wa1", wl["i"]))]
        for op in self.openings:
            wl = self.walls_by_i[op["wall"]]
            if wl["o"] == ho:
                items += [(op["o0"], 2.0, ("o0", op["j"])), (op["o1"], 2.0, ("o1", op["j"]))]
        dim_o = "h" if axis == "x" else "v"
        for d in self.dims:
            if d["o"] == dim_o:
                items += [(d["e0"], 0.5, ("d0", d["n"])), (d["e1"], 0.5, ("d1", d["n"]))]
        # osy (svislá osa určuje souřadnici x, vodorovná y) – poloha se vyrovná s kótami mezi osami
        for ax in self.axes_ai:
            if ax["o"] == vo:
                items.append((ax["c"], 1.0, ("ax", ax["i"])))
        if not items:
            return None
        tol = self.P(0.35)
        cl = self._cluster(items, tol)
        index = {}
        for ci, c in enumerate(cl):
            for tag in c["tags"]:
                index[tag] = ci
        if virt:
            for tags, off in virt:
                tags = [t for t in tags if t in index]
                if not tags:
                    continue
                c0 = cl[index[tags[0]]]
                for t in tags:
                    cl[index[t]]["tags"] = [x for x in cl[index[t]]["tags"] if x != t]
                cl.append({"px": c0["px"] + off, "tags": tags, "virtual": True})
            cl = [c for c in cl if c["tags"]]
            cl.sort(key=lambda c: c["px"])
            index = {tag: ci for ci, c in enumerate(cl) for tag in c["tags"]}
        n = len(cl)
        rows, rhs, wts, kinds = [], [], [], []
        # neznámé: polohy n bodů mřížky (mm) + globální převod ze skenu  x ≈ a + kk·px
        N = n + 2
        ia, ik = n, n + 1
        # vazba na sken má dvě složky:
        #  a) globální lineární převod (papír se srazí rovnoměrně; ruční kresba má náhodné chyby
        #     jednotlivých čar ~0,3 mm, které se nemají přenášet z okótovaných bodů na sousední)
        #  b) vzdálenosti mezi sousedními body (místní zkreslení – nerovný papír, fotka)
        k = self.k_axis.get(axis, self.k)
        r = np.zeros(N)
        r[0] = 1
        rows.append(r); rhs.append(cl[0]["px"] * k); wts.append(1 / (5.0 * self.S)); kinds.append(("anchor", 0))
        r = np.zeros(N)
        r[ik] = 1
        rows.append(r); rhs.append(k); wts.append(1 / (0.05 * k)); kinds.append(("kk", 0))
        sig_g = float(self.opt.get("draw_sigma_mm", 0.35)) * self.S          # mm papíru → mm stavby
        for ci in range(n):
            if cl[ci].get("virtual"):
                continue                          # virtuální bod krátké kóty nemá oporu ve skenu – určuje ho jen kóta
            r = np.zeros(N)
            r[ci] = 1
            r[ia] = -1
            r[ik] = -cl[ci]["px"]
            rows.append(r); rhs.append(0.0); wts.append(1 / sig_g); kinds.append(("global", ci))
        for ci in range(n - 1):
            if cl[ci].get("virtual") or cl[ci + 1].get("virtual"):
                continue
            gap = cl[ci + 1]["px"] - cl[ci]["px"]
            sig = (0.5 + 0.02 * gap * self.mm_paper) * self.S      # 0,5 mm papíru + 2 % délky
            r = np.zeros(N)
            r[ci + 1] = 1
            r[ci] = -1
            rows.append(r); rhs.append(gap * k); wts.append(1 / sig); kinds.append(("prior", ci))
        dim_rows = []
        for d in self.dims:
            if d["o"] != dim_o or not d.get("value"):
                continue
            i0, i1 = index.get(("d0", d["n"])), index.get(("d1", d["n"]))
            if i0 is None or i1 is None or i0 == i1:
                if commit:
                    self.w("warn", f"Kóta „{d['text']}“ se nedá přiřadit k žádné hraně.", None, None, "dim")
                continue
            r = np.zeros(N)
            r[i1] = 1
            r[i0] = -1
            dim_rows.append(len(rows))
            rows.append(r); rhs.append(d["value"]); wts.append(1 / 3.0); kinds.append(("dim", d["n"]))
        # šířka otvoru z popisu (např. „90/197“) – projektant kreslí otvor v nominální šířce,
        # takže ji bereme jako slabší kótu (při rozporu s kótami/kresbou se vyřadí)
        ow_rows = []
        for op in self.openings:
            wl = self.walls_by_i[op["wall"]]
            wmm = op["src"].get("width_mm")
            if wl["o"] != ho or not wmm:
                continue
            i0, i1 = index.get(("o0", op["j"])), index.get(("o1", op["j"]))
            if i0 is None or i1 is None or i0 == i1:
                continue
            r = np.zeros(N)
            r[i1] = 1
            r[i0] = -1
            ow_rows.append(len(rows))
            rows.append(r); rhs.append(float(wmm)); wts.append(1 / 8.0); kinds.append(("owidth", op["j"]))
        # vazby kóta → stavební prvek: ruční kresba se od kót odchyluje (pomocná čára a ostění
        # nejsou v kresbě přesně na sobě); bod kóty, který nesedí přímo na hraně, se spojí
        # s nejbližší hranou zdi/otvoru – geometrie se pak řídí hodnotou kóty, ne kresbou
        structural = [ci for ci, c in enumerate(cl) if any(t[0] in ("wf1", "wf2", "wa0", "wa1", "o0", "o1") for t in c["tags"])]
        link_rows = []
        if structural:
            sp = np.array([cl[ci]["px"] for ci in structural])
            for ci, c in enumerate(cl):
                if ci in structural:
                    continue
                dd = np.abs(sp - c["px"])
                jn = int(np.argmin(dd))
                if dd[jn] <= self.P(1.0):
                    # druhá nejbližší hrana nesmí být skoro stejně daleko (nejednoznačné)
                    others = np.delete(dd, jn)
                    if len(others) and others.min() < dd[jn] * 1.5 + 1:
                        continue
                    r = np.zeros(N)
                    r[ci] = 1
                    r[structural[jn]] = -1
                    link_rows.append(len(rows))
                    rows.append(r); rhs.append(0.0); wts.append(1 / 5.0); kinds.append(("link", ci))
        for wl in self.walls:
            if wl["o"] != vo:
                continue
            t_meas = wl["t"] * self.k
            t_ai = wl.get("t_mm_ai")
            std = min(STD_THICKNESS, key=lambda v: abs(v - (t_ai or t_meas)))
            if t_ai or abs(std - t_meas) / std < 0.15:
                i0, i1 = index[("wf1", wl["i"])], index[("wf2", wl["i"])]
                if i0 != i1:
                    r = np.zeros(N)
                    r[i1] = 1
                    r[i0] = -1
                    rows.append(r); rhs.append(float(t_ai or std)); wts.append(1 / 15.0); kinds.append(("thick", wl["i"]))
        A = np.array(rows)
        b = np.array(rhs)
        Wt = np.array(wts)
        active = np.ones(len(rows), bool)
        for _ in range(12):
            sol, *_ = np.linalg.lstsq(A[active] * Wt[active, None], b[active] * Wt[active], rcond=None)
            res = A @ sol - b
            # kóty v rozporu s ostatními (normované odchylky – vyřadíme vždy tu nejhorší)
            bad = [(abs(res[ri]), ri) for ri in dim_rows if active[ri] and abs(res[ri]) > max(15.0, 0.01 * abs(b[ri]))]
            bad_link = [(abs(res[ri]), ri) for ri in link_rows if active[ri] and abs(res[ri]) > 40.0]
            bad_link += [(abs(res[ri]), ri) for ri in ow_rows if active[ri] and abs(res[ri]) > max(40.0, 0.04 * b[ri])]
            order_bad = [i for i in range(n - 1) if sol[i + 1] <= sol[i]]
            if not bad and not order_bad and not bad_link:
                break
            if bad_link and (not bad or max(bad_link)[0] > max(bad)[0]):
                active[max(bad_link)[1]] = False
            elif bad:
                active[max(bad)[1]] = False
            elif order_bad:
                # dva clustery prohozené pořadím = ve skutečnosti tentýž bod → spojíme je rovnicí
                i = order_bad[0]
                r = np.zeros(N)
                r[i + 1] = 1
                r[i] = -1
                A = np.vstack([A, r]); b = np.append(b, 0.0); Wt = np.append(Wt, 1 / 1.0); active = np.append(active, True)
                kinds.append(("merge", i))
        cost = sum((res[ri] / 3.0) ** 2 if active[ri] else 25.0 for ri in dim_rows)
        if not commit:
            return {"cost": float(cost), "n_dims": len(dim_rows)}
        # přesné dorovnání na zapsané kóty (zápis 28): projektant chce v kótě vidět přesně zapsané číslo,
        # ne 9631 místo 9630 – kóty, které spolu souhlasí, platí přesně, rozpor zůstane viditelný
        conflicts = set()
        if self.opt.get("exact_dims", True):
            res = A @ sol - b
            sol, conflicts = self._exact_snap(A, b, Wt, active, kinds, dim_rows, link_rows, res, n, N, ow_rows,
                                              drawn=np.array([c["px"] for c in cl]) * k)
            res = A @ sol - b
        for ri in dim_rows:
            d = next(dd for dd in self.dims if dd["n"] == kinds[ri][1])
            d["residual"] = float(res[ri])
            d["used"] = bool(active[ri])
            d["conflict"] = ri in conflicts
            if not active[ri]:
                cx = (d["e0"] + d["e1"]) / 2
                self.w("warn", f"Kóta „{d['text']}“ ({d['value']:.0f} mm) je v rozporu s ostatními kótami a kresbou (rozdíl {res[ri]:+.0f} mm) – zkontrolujte, zda je správně přečtená.",
                       cx if dim_o == "h" else d["line"], d["line"] if dim_o == "h" else cx, "dim")
        px = np.array([c["px"] for c in cl])
        mm_exact = np.array(sol[:n], np.float64)
        mm = mm_exact.copy()
        # pro převodní funkci musí být pořadí rostoucí; shodné body spojíme
        for i in range(1, n):
            if mm[i] <= mm[i - 1]:
                mm[i] = mm[i - 1] + 1e-3
        kk = float(sol[ik]) if 0.5 * k < sol[ik] < 2 * k else k
        return {"px": px, "mm": mm, "mm_exact": mm_exact, "index": index, "clusters": cl, "kk": kk, "cost": float(cost),
                "virt": virt or []}

    @staticmethod
    def _exact_snap(A, b, Wt, active, kinds, dim_rows, link_rows, res, n, N, ow_rows=(), drawn=None):
        """
        Body mřížky tak, aby každá přijatá kóta platila PŘESNĚ a souřadnice byly celé mm (zápis 28).
        Kóty se berou od nejlépe sedících (nejmenší odchylka nejmenších čtverců) a skládají se do stromu
        (sjednocení s posunem). Kóta, která by uzavřela smyčku s jiným součtem, je rozpor – nezmění geometrii
        a vrátí se v množině conflicts (nejisté místo k potvrzení). Potom vazby kóta → hrana (link) a sloučené
        body (merge) se stejným pravidlem. Zbylé stupně volnosti (poloha každé skupiny, body bez kót, převod
        ze skenu) se dopočítají nejmenšími čtverci ze stejných rovnic a polohy skupin se zaokrouhlí na celé mm.
        """
        def edge(ri):
            row = A[ri, :n]
            i1 = np.flatnonzero(row > 0.5)
            i0 = np.flatnonzero(row < -0.5)
            if len(i1) != 1 or len(i0) != 1:
                return None
            return int(i0[0]), int(i1[0]), float(b[ri])

        dims_sorted = sorted((ri for ri in dim_rows if active[ri]), key=lambda ri: abs(res[ri]))
        others = sorted([ri for ri in link_rows if active[ri]] + [ri for ri, k in enumerate(kinds) if k[0] == "merge" and active[ri]],
                        key=lambda ri: abs(res[ri]))
        # jmenovitá šířka otvoru z popisu (např. okno 900) až po kótách a vazbách – jen když s nimi nekoliduje
        others += sorted((ri for ri in ow_rows if active[ri]), key=lambda ri: abs(res[ri]))
        merges = {ri for ri, k in enumerate(kinds) if k[0] == "merge"} | set(ow_rows)
        conflicts = set()
        for _ in range(len(dims_sorted) + 1):
            parent = list(range(n))
            off = [0.0] * n                   # x_i = x_parent + off_i
            adj = {}                          # přijaté hrany stromu: uzel → [(soused, řádek)]

            def find(i):
                path = []
                while parent[i] != i:
                    path.append(i)
                    i = parent[i]
                root = i
                acc = 0.0
                for q in reversed(path):        # od kořene dolů: off[q] vztáhnout přímo ke kořeni
                    acc += off[q]
                    off[q] = acc
                    parent[q] = root
                return root

            def cycle_rows(i, j):
                """řádky (rovnice) na cestě stromem z i do j"""
                prev = {i: None}
                todo = [i]
                while todo:
                    u = todo.pop()
                    if u == j:
                        break
                    for v, r in adj.get(u, []):
                        if v not in prev:
                            prev[v] = (u, r)
                            todo.append(v)
                out = []
                u = j
                while prev.get(u):
                    u, r = prev[u]
                    out.append(r)
                return out

            restart = False
            for ri in dims_sorted + others:
                if ri in conflicts:
                    continue
                e = edge(ri)
                if e is None:
                    continue
                i, j, v = e
                ri_, rj_ = find(i), find(j)
                oi, oj = (off[i] if i != ri_ else 0.0), (off[j] if j != rj_ else 0.0)
                if ri_ != rj_:
                    parent[rj_] = ri_
                    off[rj_] = oi + v - oj
                    adj.setdefault(i, []).append((j, ri))
                    adj.setdefault(j, []).append((i, ri))
                    continue
                disc = (oj - oi) - v
                if abs(disc) <= 0.01:
                    continue
                # smyčka s jiným součtem: rozpor nese kóta ve smyčce, jejíž zapsaná hodnota se nejvíc liší od délky
                # v kresbě (ruční kresba v měřítku je nezávislý svědek), při shodě ta s větší odchylkou vyrovnání (vazba kóta → hrana a sloučení
                # bodů samy rozpor nenesou; vazba s velkým rozdílem je spíš špatně přiřazená a jen se vynechá)
                is_dim = ri in dim_rows
                if not is_dim and (ri in merges or abs(disc) > 15.0):
                    continue
                cand = [r for r in cycle_rows(i, j) if r in dim_rows] + ([ri] if is_dim else [])
                if not cand:
                    continue
                worst = max(cand, key=lambda r: (abs(b[r] - abs(drawn[edge(r)[1]] - drawn[edge(r)[0]])) if drawn is not None else 0.0,
                                                 abs(res[r])))
                conflicts.add(worst)
                if worst != ri:
                    restart = True              # vyřazená kóta už je ve stromu → postavit znovu
                    break
            if not restart:
                break
        roots = sorted({find(i) for i in range(n)})
        col = {r: c for c, r in enumerate(roots)}
        nr = len(roots)
        T = np.zeros((N, nr + 2))
        c0 = np.zeros(N)
        for i in range(n):
            r = find(i)
            T[i, col[r]] = 1.0
            c0[i] = off[i] if i != r else 0.0
        T[n, nr] = 1.0
        T[n + 1, nr + 1] = 1.0
        act = active.copy()
        for ri in conflicts:
            act[ri] = False                   # rozporná kóta nepřitahuje polohu skupin
        Ar = (A[act] @ T) * Wt[act, None]
        br = (b[act] - A[act] @ c0) * Wt[act]
        z, *_ = np.linalg.lstsq(Ar, br, rcond=None)
        z[:nr] = np.round(z[:nr])
        return T @ z + c0, conflicts

    def _tiny_dims(self, axis):
        """
        Krátká kóta pod rozlišením čar (např. 30 mm mezi lícem zdi a okrajem desky): oba konce padnou na jednu
        (sloučenou) čáru a řetězec se rozjede o desítky mm. Jeden konec dostane vlastní bod mřížky posunutý o hodnotu
        kóty – který, rozhodne nejmenší čtverce (varianta s menšími rozpory všech kót). Zápis 25.
        """
        g = self.gx if axis == "x" else self.gy
        if g is None:
            return g
        dim_o = "h" if axis == "x" else "v"
        k = self.k_axis.get(axis, self.k)
        virt = list(g.get("virt") or [])
        best = g["cost"]
        changed = False
        for d in self.dims:
            if d["o"] != dim_o or not d.get("value") or d["value"] / k > self.P(1.5):
                continue
            i0, i1 = g["index"].get(("d0", d["n"])), g["index"].get(("d1", d["n"]))
            if i0 is None or i0 != i1:
                continue
            L = d["value"] / k
            opts = [[(("d0", d["n"]), ("d1", d["prev_n"])), -L], [(("d1", d["n"]), ("d0", d["next_n"])), +L]]
            for tags, off in opts:
                cand = virt + [([t for t in tags if t[1] is not None], off)]
                r = self.solve_axis(axis, cand, commit=False)
                if r and r["cost"] < best - 0.5:
                    best, pick = r["cost"], cand
                    changed = True
            if changed:
                virt = pick
        if not changed:
            return g
        return self.solve_axis(axis, virt)

    def refine_scale(self):
        """měřítko zvlášť pro X a Y z přichycených kót (přesné polohy pomocných čar)"""
        self.k_axis = {}
        for axis, o in (("x", "h"), ("y", "v")):
            num = den = 0.0
            ratios, vals, lens = [], [], []
            for d in self.dims:
                if d["o"] != o or not d.get("value") or not (d.get("s0") and d.get("s1")):
                    continue
                L = d["e1"] - d["e0"]
                if L < self.P(5):
                    continue
                ratios.append(d["value"] / L)
                vals.append(d["value"])
                lens.append(L)
            if len(ratios) >= 2:
                med = float(np.median(ratios))
                good = [i for i, r in enumerate(ratios) if abs(r - med) / med < 0.02]
                # vážené délkou: dlouhé kóty určují měřítko přesněji (chyba kresby je stejná)
                kk = float(sum(vals[i] for i in good) / sum(lens[i] for i in good)) if good else med
                if abs(kk - self.k) / self.k < 0.1:
                    self.k_axis[axis] = kk
        if "x" in self.k_axis and "y" in self.k_axis:
            dif = (self.k_axis["x"] - self.k_axis["y"]) / self.k_axis["y"] * 100
            if abs(dif) > 1.0:
                self.w("info", f"Měřítko ve vodorovném a svislém směru se liší o {dif:+.1f} % (papír se srazil nerovnoměrně) – vyrovnáno podle kót.")

    def prep_axes(self):
        """osy od AI: směr a poloha (svislá osa → x v px, vodorovná → y)"""
        self.axes_ai = []
        for i, ax in enumerate(self.ai.get("axes", []) or []):
            try:
                x1, y1, x2, y2 = float(ax["x1"]), float(ax["y1"]), float(ax["x2"]), float(ax["y2"])
            except (KeyError, TypeError, ValueError):
                continue
            o = _orient(x1, y1, x2, y2, 10)
            if o == "d":
                continue
            c = (x1 + x2) / 2 if o == "v" else (y1 + y2) / 2
            # přichycení na čerchovanou čáru ve skenu (nejbližší souběžná tenká čára do 2 mm papíru)
            par = self.lw.v if o == "v" else self.lw.h
            key = (lambda s: (s["x1"] + s["x2"]) / 2) if o == "v" else (lambda s: (s["y1"] + s["y2"]) / 2)
            near = [key(s) for s in par if abs(key(s) - c) < self.P(2.0) and s["t"] < self.P(0.6)]
            if near:
                c = min(near, key=lambda v: abs(v - c))
            self.axes_ai.append({"i": i, "o": o, "c": c, "src": ax})

    def build_maps(self):
        self.walls_by_i = {w["i"]: w for w in self.walls}
        if not hasattr(self, "axes_ai"):
            self.prep_axes()
        self.refine_scale()
        self.gx = self.solve_axis("x")
        self.gy = self.solve_axis("y")
        self.gx = self._tiny_dims("x")
        self.gy = self._tiny_dims("y")
        self._whole_edges(self.gx, 0.0, float(self.W))
        self._whole_edges(self.gy, 0.0, float(self.H))

    def fx(self, x):
        return self._map(self.gx, x)

    def fy(self, y):
        return self._map(self.gy, y)

    def _map(self, g, v):
        v = np.asarray(v, np.float64)
        if g is None or len(g["px"]) == 0:
            return v * self.k
        px, mm = g["px"], g["mm"]
        kk = g.get("kk", self.k)
        if len(px) == 1:
            return mm[0] + (v - px[0]) * kk
        klo, khi = g.get("kk_lo", kk), g.get("kk_hi", kk)
        out = np.interp(v, px, mm)
        out = np.where(v < px[0], mm[0] + (v - px[0]) * klo, out)
        out = np.where(v > px[-1], mm[-1] + (v - px[-1]) * khi, out)
        return out

    @staticmethod
    def _whole_edges(g, lo_px, hi_px):
        """sklon prodloužení mřížky za krajní body upraví tak, aby okraje listu (počátek souřadnic) padly na celé mm –
        body mřížky (líce, osy, otvory) pak mají v modelu celé mm (zápis 28)"""
        if g is None or len(g["px"]) < 2:
            return
        px, mm, kk = g["px"], g["mm"], g.get("kk")
        if kk is None:
            return
        if px[0] - lo_px > 1e-6:
            target = np.round(mm[0] + (lo_px - px[0]) * kk)
            g["kk_lo"] = float((mm[0] - target) / (px[0] - lo_px))
        if hi_px - px[-1] > 1e-6:
            target = np.round(mm[-1] + (hi_px - px[-1]) * kk)
            g["kk_hi"] = float((target - mm[-1]) / (hi_px - px[-1]))

    def X(self, x):
        return float(self.fx(x) - self.fx(0.0))

    def Y(self, y):
        return float(self.fy(self.H) - self.fy(y))

    def axis_val(self, axis, tag, fallback_px):
        g = self.gx if axis == "x" else self.gy
        if g is not None and tag in g["index"]:
            mm = g.get("mm_exact", g["mm"])[g["index"][tag]]
            return float(mm - self.fx(0.0)) if axis == "x" else float(self.fy(self.H) - mm)
        return self.X(fallback_px) if axis == "x" else self.Y(fallback_px)

    # --------------------------------------------------------------- 6) geometrie v mm
    def wall_rects(self):
        rects = []
        for wl in self.walls:
            i = wl["i"]
            if wl["o"] == "h":
                x0 = self.axis_val("x", ("wa0", i), wl["a0"])
                x1 = self.axis_val("x", ("wa1", i), wl["a1"])
                y0 = self.axis_val("y", ("wf1", i), wl["f1"])
                y1 = self.axis_val("y", ("wf2", i), wl["f2"])
                rects.append({"i": i, "o": "h", "x0": min(x0, x1), "x1": max(x0, x1), "y0": min(y0, y1), "y1": max(y0, y1), "material": wl["material"]})
            elif wl["o"] == "v":
                y0 = self.axis_val("y", ("wa0", i), wl["a0"])
                y1 = self.axis_val("y", ("wa1", i), wl["a1"])
                x0 = self.axis_val("x", ("wf1", i), wl["f1"])
                x1 = self.axis_val("x", ("wf2", i), wl["f2"])
                rects.append({"i": i, "o": "v", "x0": min(x0, x1), "x1": max(x0, x1), "y0": min(y0, y1), "y1": max(y0, y1), "material": wl["material"]})
            else:
                rects.append({"i": i, "o": "d", "material": wl["material"],
                              "p1": (self.X(wl["x1"]), self.Y(wl["y1"])), "p2": (self.X(wl["x2"]), self.Y(wl["y2"])), "t": wl["t"] * self.k})
        self.rects = rects
        return rects

    def opening_geom(self):
        res = []
        for op in self.openings:
            wl = self.walls_by_i[op["wall"]]
            r = next(rr for rr in self.rects if rr["i"] == wl["i"])
            src = op["src"]
            if wl["o"] == "h":
                a = self.axis_val("x", ("o0", op["j"]), op["o0"])
                b = self.axis_val("x", ("o1", op["j"]), op["o1"])
                rect = (min(a, b), r["y0"], max(a, b), r["y1"])
            else:
                a = self.axis_val("y", ("o0", op["j"]), op["o0"])
                b = self.axis_val("y", ("o1", op["j"]), op["o1"])
                rect = (r["x0"], min(a, b), r["x1"], max(a, b))
            g = {"j": op["j"], "kind": op["kind"], "wall_o": wl["o"], "rect": rect, "label": src.get("label") or "",
                 "width_mm": src.get("width_mm"), "height_mm": src.get("height_mm"), "note": src.get("note") or ""}
            if src.get("hinge_x") is not None and src.get("swing_x") is not None:
                g["hinge"] = (self.X(src["hinge_x"]), self.Y(src["hinge_y"]))
                g["swing"] = (self.X(src["swing_x"]), self.Y(src["swing_y"]))
            res.append(g)
        self.op_geom = res
        return res

    # --------------------------------------------------------------- 7) sjednocení zdí (mřížka buněk)
    def wall_union(self):
        orth = [r for r in self.rects if r["o"] != "d"]
        if not orth:
            self.cells = None
            return
        xs = sorted({round(v, 3) for r in orth for v in (r["x0"], r["x1"])} | {round(v, 3) for g in self.op_geom for v in (g["rect"][0], g["rect"][2])})
        ys = sorted({round(v, 3) for r in orth for v in (r["y0"], r["y1"])} | {round(v, 3) for g in self.op_geom for v in (g["rect"][1], g["rect"][3])})
        xs, ys = np.array(xs), np.array(ys)
        nx, ny = len(xs) - 1, len(ys) - 1
        mats = sorted({r["material"] for r in orth}, key=lambda m: -HEAVY.get(m, 2))
        mid = {m: k + 1 for k, m in enumerate(mats)}
        grid = np.zeros((ny, nx), np.int32)
        cx = (xs[:-1] + xs[1:]) / 2
        cy = (ys[:-1] + ys[1:]) / 2
        for r in sorted(orth, key=lambda r: HEAVY.get(r["material"], 2)):      # těžší materiál přepíše lehčí
            ix = (cx > r["x0"]) & (cx < r["x1"])
            iy = (cy > r["y0"]) & (cy < r["y1"])
            grid[np.ix_(iy, ix)] = mid[r["material"]]
        opening = np.zeros_like(grid, bool)
        for g in self.op_geom:
            x0, y0, x1, y1 = g["rect"]
            ix = (cx > x0) & (cx < x1)
            iy = (cy > y0) & (cy < y1)
            opening[np.ix_(iy, ix)] = True
        grid[opening] = 0
        self.cells = {"xs": xs, "ys": ys, "grid": grid, "mats": mats, "opening": opening}

    @staticmethod
    def trace_loops(mask, xs, ys):
        """obrysové smyčky oblasti mask (buňky) – vrací seznam smyček [(x,y)…] v mm"""
        ny, nx = mask.shape
        edges = defaultdict(list)
        for j in range(ny):
            for i in range(nx):
                if not mask[j, i]:
                    continue
                # proti směru hodinových ručiček (y nahoru: j roste s y)
                if j == 0 or not mask[j - 1, i]:
                    edges[(i, j)].append((i + 1, j))
                if i == nx - 1 or not mask[j, i + 1]:
                    edges[(i + 1, j)].append((i + 1, j + 1))
                if j == ny - 1 or not mask[j + 1, i]:
                    edges[(i + 1, j + 1)].append((i, j + 1))
                if i == 0 or not mask[j, i - 1]:
                    edges[(i, j + 1)].append((i, j))
        loops = []
        while edges:
            start = next(iter(edges))
            loop = [start]
            cur = start
            prev_dir = None
            while True:
                outs = edges.get(cur)
                if not outs:
                    break
                if len(outs) > 1 and prev_dir is not None:
                    # v dotyku rohů zatáčíme doleva
                    def turn(o):
                        d = (o[0] - cur[0], o[1] - cur[1])
                        return -(prev_dir[0] * d[1] - prev_dir[1] * d[0])
                    outs.sort(key=turn)
                nxt = outs.pop(0)
                if not outs:
                    del edges[cur]
                prev_dir = (nxt[0] - cur[0], nxt[1] - cur[1])
                cur = nxt
                if cur == start:
                    break
                loop.append(cur)
            # sloučení kolineárních bodů
            pts = []
            m = len(loop)
            for k in range(m):
                a, b, c = loop[k - 1], loop[k], loop[(k + 1) % m]
                if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) != 0:
                    pts.append((float(xs[b[0]]), float(ys[b[1]])))
            if len(pts) >= 3:
                loops.append(pts)
        return loops

    def wall_outlines(self):
        """čáry obrysu: hranice zeď/nic a hranice dvou materiálů"""
        c = self.cells
        if c is None:
            return []
        g, xs, ys = c["grid"], c["xs"], c["ys"]
        ny, nx = g.shape
        lines = []
        # vodorovné hrany
        for j in range(ny + 1):
            run = None
            for i in range(nx + 1):
                a = g[j - 1, i] if (j > 0 and i < nx) else 0
                b = g[j, i] if (j < ny and i < nx) else 0
                on = i < nx and a != b
                if on and run is None:
                    run = i
                if not on and run is not None:
                    lines.append(((float(xs[run]), float(ys[j])), (float(xs[i]), float(ys[j]))))
                    run = None
        for i in range(nx + 1):
            run = None
            for j in range(ny + 1):
                a = g[j, i - 1] if (i > 0 and j < ny) else 0
                b = g[j, i] if (i < nx and j < ny) else 0
                on = j < ny and a != b
                if on and run is None:
                    run = j
                if not on and run is not None:
                    lines.append(((float(xs[i]), float(ys[run])), (float(xs[i]), float(ys[j]))))
                    run = None
        return lines

    # --------------------------------------------------------------- 8) místnosti – kontrola ploch
    def rooms(self):
        out = []
        c = self.cells
        for r in self.ai.get("rooms", []):
            px, py = r.get("label_x"), r.get("label_y")
            rec = {"number": r.get("number", ""), "name": r.get("name", ""), "area_written": r.get("area_m2"),
                   "floor": r.get("floor_finish", ""), "height": r.get("height_text", ""),
                   "p": (self.X(px), self.Y(py)), "area_calc": None, "loops": []}
            if c is not None:
                xs, ys = c["xs"], c["ys"]
                blocked = (c["grid"] > 0) | c["opening"]
                X, Y = rec["p"]
                i = int(np.searchsorted(xs, X) - 1)
                j = int(np.searchsorted(ys, Y) - 1)
                ny, nx = blocked.shape
                if 0 <= i < nx and 0 <= j < ny and not blocked[j, i]:
                    seen = np.zeros_like(blocked)
                    stack = [(j, i)]
                    seen[j, i] = True
                    open_ = False
                    while stack:
                        a, b = stack.pop()
                        for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            aa, bb = a + da, b + db
                            if not (0 <= aa < ny and 0 <= bb < nx):
                                open_ = True
                                continue
                            if not blocked[aa, bb] and not seen[aa, bb]:
                                seen[aa, bb] = True
                                stack.append((aa, bb))
                    if not open_:
                        dx = np.diff(xs)
                        dy = np.diff(ys)
                        area = float((seen * np.outer(dy, dx)).sum() / 1e6)
                        rec["area_calc"] = area
                        rec["loops"] = self.trace_loops(seen, xs, ys)
                        aw = r.get("area_m2")
                        if aw:
                            diff = (area - aw) / aw * 100
                            rec["area_diff_pct"] = diff
                            if abs(diff) > 3:
                                self.w("warn", f"Místnost {rec['number']} {rec['name']}: napsaná plocha {aw:.2f} m², z geometrie {area:.2f} m² ({diff:+.1f} %).", px, py, "room")
                    else:
                        self.w("info", f"Místnost {rec['number']} {rec['name']}: obrys není uzavřený zdmi – plochu nelze ověřit.", px, py, "room")
            out.append(rec)
        self.room_list = out
        return out

    # --------------------------------------------------------------- 9) nezařazené čáry ze skenu
    def unexplained(self):
        """dlouhé čáry ve skenu, které nejsou vysvětlené žádným prvkem modelu (mohou chybět zdi)"""
        near = self.P(1.2)
        res = []
        boxes = []
        for t in self.ai.get("texts", []) + [{"x": d["src"]["text_x"], "y": d["src"]["text_y"], "height_px": self.P(3), "text": d.get("text") or "000"} for d in self.dims if d["o"] != "d"]:
            hh = max(self.P(2), t.get("height_px") or self.P(3))
            ww = max(hh, len(str(t.get("text", ""))) * hh * 0.7)
            boxes.append((t["x"] - ww / 2 - hh, t["y"] - hh, t["x"] + ww / 2 + hh, t["y"] + hh))
        tb = self.ai.get("title_block_bbox")
        if tb:
            m = self.P(2)
            boxes.append((tb["x0"] - m, tb["y0"] - m, tb["x1"] + m, tb["y1"] + m))
        # křídla dveří (čára křídla a oblouk leží mimo zeď, v ploše otevírání)
        for op in self.openings:
            if op["kind"] not in ("door", "double_door", "gate"):
                continue
            wl = self.walls_by_i[op["wall"]]
            wd = op["o1"] - op["o0"]
            a0, a1, f0, f1 = op["o0"] - self.P(1), op["o1"] + self.P(1), wl["f1"] - wd - self.P(1), wl["f2"] + wd + self.P(1)
            boxes.append((a0, f0, a1, f1) if wl["o"] == "h" else (f0, a0, f1, a1))
        edge = self.P(3)
        for s in self.lw.h + self.lw.v:
            L = _seg_len(s)
            if L < self.P(12):
                continue
            mx, my = (s["x1"] + s["x2"]) / 2, (s["y1"] + s["y2"]) / 2
            # okraj listu (hrana papíru, stín) není kresba
            if (s["o"] == "h" and (my < edge or my > self.H - edge)) or (s["o"] == "v" and (mx < edge or mx > self.W - edge)):
                continue
            ok = False
            for wl in self.walls:
                if wl["o"] == "h" and s["o"] == "h" and wl["f1"] - near <= my <= wl["f2"] + near and wl["a0"] - near <= mx <= wl["a1"] + near:
                    ok = True
                elif wl["o"] == "v" and s["o"] == "v" and wl["f1"] - near <= mx <= wl["f2"] + near and wl["a0"] - near <= my <= wl["a1"] + near:
                    ok = True
                elif wl["o"] in ("h", "v") and s["o"] != wl["o"]:
                    # krátké kolmé čáry uvnitř tloušťky zdi (ostění, okna)
                    c = my if wl["o"] == "h" else mx
                    a = mx if wl["o"] == "h" else my
                    if wl["f1"] - near <= c <= wl["f2"] + near and wl["a0"] - near <= a <= wl["a1"] + near and L < (wl["f2"] - wl["f1"]) * 2.5 + near:
                        ok = True
                if ok:
                    break
            if not ok:
                for d in self.dims:
                    if d["o"] == "d":
                        continue
                    if d["o"] == s["o"]:
                        c = my if s["o"] == "h" else mx
                        a = mx if s["o"] == "h" else my
                        if abs(c - d["line"]) < near and d["e0"] - self.P(4) <= a <= d["e1"] + self.P(4):
                            ok = True
                    else:
                        c = mx if d["o"] == "h" else my
                        if (abs(c - d["e0"]) < near or abs(c - d["e1"]) < near) and L < self.P(30):
                            ok = True
                    if ok:
                        break
            if not ok:
                for op in self.openings:
                    wl = self.walls_by_i[op["wall"]]
                    c = my if wl["o"] == "h" else mx
                    a = mx if wl["o"] == "h" else my
                    if wl["f1"] - near * 2 <= c <= wl["f2"] + near * 2 and op["o0"] - near <= a <= op["o1"] + near:
                        ok = True
                        break
            if not ok:
                ok = any(b[0] <= mx <= b[2] and b[1] <= my <= b[3] for b in boxes)
            if not ok:
                for st in self.ai.get("stairs", []) + [{"lines": self.ai.get("lines", [])}]:
                    for ln in st.get("lines", []):
                        if _pt_line_dist(mx, my, ln) < near * 2:
                            ok = True
                            break
                    if ok:
                        break
            if not ok:
                res.append(s)
        if res:
            self.w("warn", f"{len(res)} delších čar ze skenu nebylo zařazeno (nejsou zdí, kótou ani otvorem podle AI). Jsou ve vypnuté hladině PODKLAD – zkontrolujte, zda nechybí zeď nebo jiný prvek.", None, None, "unexplained")
        self.unexplained_segs = res
        return res

    # --------------------------------------------------------------- hlavní běh
    def run(self) -> dict:
        self.initial_scale()
        self.snap_walls()
        self.estimate_ai_sigma()
        self.snap_walls()
        self.snap_wall_ends()
        self.snap_openings()
        self.snap_dims()
        self.refine_scale()
        self.snap_dims()
        self.prep_axes()
        self.build_maps()
        for d in self.dims:                    # rozpor při přesném dorovnání → značka v hladině KONTROLA (zápis 28)
            if d.get("conflict") and d.get("used") and d["o"] in ("h", "v"):
                cx = (d["e0"] + d["e1"]) / 2
                self.w("warn", f"Kóta „{d['text']}“ nesouhlasí s ostatními kótami o {d.get('residual', 0):+.0f} mm – ve výkrese je délka podle ostatních kót.",
                       cx if d["o"] == "h" else d["line"], d["line"] if d["o"] == "h" else cx, "dim")
        self.wall_rects()
        self.opening_geom()
        self.wall_union()
        rooms = self.rooms()
        unexpl = self.unexplained()

        m = {"scale_den": self.S_ann, "scale_real": self.S, "scale_given": self.scale_given, "mm_per_px": self.k, "dpi": self.dpi,
             "sheet": {"w": self.X(self.W), "h": self.Y(0.0), "px": [self.W, self.H]},
             "warnings": [], "walls": {}, "outlines": [], "diag_walls": [], "openings": self.op_geom,
             "dims": [], "texts": [], "rooms": [], "lines": [], "symbols": [], "stairs": [], "unreadable": [],
             "podklad": [], "unexplained": [], "drawing": self.ai.get("drawing", {}), "title_block": self.ai.get("title_block", {})}
        c = self.cells
        if c is not None:
            for k, mat in enumerate(c["mats"]):
                loops = self.trace_loops(c["grid"] == k + 1, c["xs"], c["ys"])
                m["walls"][mat] = loops
            m["outlines"] = self.wall_outlines()
        # jednotlivé zdi (osa, tloušťka, materiál) – pro kreslení jinde než v DXF (model výkresu, docs/model-vykresu.md)
        m["wall_items"] = []
        for r in self.rects:
            wl = self.walls_by_i[r["i"]]
            src = wl.get("src") or {}
            it = {"id": r["i"], "o": r["o"], "material": r["material"], "evidence": wl.get("evidence", "ai"),
                  "thickness_given": src.get("thickness_mm"), "label": src.get("label") or src.get("note") or ""}
            if r["o"] == "h":
                yc = (r["y0"] + r["y1"]) / 2
                it.update(thickness=r["y1"] - r["y0"], p1=(r["x0"], yc), p2=(r["x1"], yc), rect=(r["x0"], r["y0"], r["x1"], r["y1"]))
            elif r["o"] == "v":
                xc = (r["x0"] + r["x1"]) / 2
                it.update(thickness=r["x1"] - r["x0"], p1=(xc, r["y0"]), p2=(xc, r["y1"]), rect=(r["x0"], r["y0"], r["x1"], r["y1"]))
            else:
                it.update(thickness=r["t"], p1=r["p1"], p2=r["p2"], rect=None)
            m["wall_items"].append(it)
        for r in self.rects:
            if r["o"] == "d":
                (x1, y1), (x2, y2), t = r["p1"], r["p2"], r["t"]
                L = math.hypot(x2 - x1, y2 - y1) or 1
                nx, ny = -(y2 - y1) / L * t / 2, (x2 - x1) / L * t / 2
                m["diag_walls"].append({"material": r["material"], "pts": [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]})
        for d in self.dims:
            if d["o"] == "d":
                s = d["src"]
                p1, p2 = (self.X(s["x1"]), self.Y(s["y1"])), (self.X(s["x2"]), self.Y(s["y2"]))
                m["dims"].append({"type": "aligned", "p1": p1, "p2": p2, "base": p1, "text": s.get("value_text"), "value": s.get("value_mm"), "check": "nekontrolováno"})
                continue
            if d["o"] == "h":
                x0 = self.axis_val("x", ("d0", d["n"]), d["e0"])
                x1 = self.axis_val("x", ("d1", d["n"]), d["e1"])
                yl = self.Y(d["line"])
                rec = {"type": "linear", "angle": 0, "p1": (x0, yl), "p2": (x1, yl), "base": (x0, yl)}
            else:
                y0 = self.axis_val("y", ("d0", d["n"]), d["e0"])
                y1 = self.axis_val("y", ("d1", d["n"]), d["e1"])
                xl = self.X(d["line"])
                rec = {"type": "linear", "angle": 90, "p1": (xl, y0), "p2": (xl, y1), "base": (xl, y0)}
            meas = abs((rec["p2"][0] - rec["p1"][0]) if d["o"] == "h" else (rec["p2"][1] - rec["p1"][1]))
            rec.update(text=d.get("text"), value=d.get("value"), measured=meas, used=d.get("used", False))
            if d.get("conflict"):
                rec["conflict"] = True
                rec["check"] = f"rozpor kót: napsáno {d['value']:.0f}, podle ostatních kót {meas:.0f} mm"
            if d.get("value") and abs(meas - d["value"]) > max(10.0, 0.005 * d["value"]):
                rec["override"] = d.get("text")
                rec["check"] = f"napsáno {d['value']:.0f}, v geometrii {meas:.0f} mm"
            m["dims"].append(rec)
        room_texts = set()
        for r in rooms:
            m["rooms"].append({k: v for k, v in r.items()})
            for f in (r["number"], r["name"]):
                if f:
                    room_texts.add(_norm(f))
        for t in self.ai.get("texts", []):
            cat = t.get("category", "other")
            if cat in ("room_name", "room_number", "area") and (_norm(t.get("text")) in room_texts or cat == "area" or re.search(r"m[²2]", t.get("text", ""))):
                continue
            h_paper = (t.get("height_px") or self.P(2.5)) * self.mm_paper
            h_std = min(TEXT_HEIGHTS, key=lambda v: abs(v - h_paper))
            m["texts"].append({"text": t.get("text", ""), "p": (self.X(t["x"]), self.Y(t["y"])), "h": h_std * self.S_ann,
                               "rot": t.get("angle_deg", 0) or 0, "category": cat, "confidence": t.get("confidence", "high")})
        for ln in self.ai.get("lines", []):
            m["lines"].append({"kind": ln.get("kind", "other"), "p1": (self.X(ln["x1"]), self.Y(ln["y1"])), "p2": (self.X(ln["x2"]), self.Y(ln["y2"]))})
        for st in self.ai.get("stairs", []):
            m["stairs"].append({"lines": [((self.X(l["x1"]), self.Y(l["y1"])), (self.X(l["x2"]), self.Y(l["y2"]))) for l in st.get("lines", [])],
                                "label": st.get("label", ""), "steps": st.get("steps")})
        for sy in self.ai.get("symbols", []):
            m["symbols"].append({"kind": sy.get("kind", "other"), "label": sy.get("label", ""),
                                 "box": (self.X(sy["x0"]), self.Y(sy["y1"]), self.X(sy["x1"]), self.Y(sy["y0"]))})
        self._extras(m)
        opening_output_facts(m)
        for u in self.ai.get("unreadable", []):
            box = (self.X(u["x0"]), self.Y(u["y1"]), self.X(u["x1"]), self.Y(u["y0"]))
            m["unreadable"].append({"box": box, "what": u.get("what", ""), "note": u.get("note", "")})
            self.w("warn", f"Nečitelné: {u.get('what', '')} – {u.get('note', '')}".strip(" –"), (u["x0"] + u["x1"]) / 2, (u["y0"] + u["y1"]) / 2, "unreadable")
        for s in self.lw.segments():
            m["podklad"].append(((self.X(s["x1"]), self.Y(s["y1"])), (self.X(s["x2"]), self.Y(s["y2"]))))
        for s in unexpl:
            m["unexplained"].append(((self.X(s["x1"]), self.Y(s["y1"])), (self.X(s["x2"]), self.Y(s["y2"]))))
        for wtxt in self.ai.get("warnings", []):
            self.w("info", "AI: " + wtxt)
        # poloha upozornění v mm (pro značky v DXF)
        for wn in self.warn:
            if wn["x"] is not None:
                wn["p"] = (self.X(wn["x"]), self.Y(wn["y"]))
        m["warnings"] = self.warn
        m["uncertain"] = self.uncertain(m)
        # lineární převod px → mm (rastr skenu pod výkresem v DXF)
        xs_ = np.linspace(0, self.W, 41)
        ys_ = np.linspace(0, self.H, 41)
        kx, x0 = np.polyfit(xs_, [self.X(v) for v in xs_], 1)
        ky, y0 = np.polyfit(ys_, [self.Y(v) for v in ys_], 1)
        m["px_affine"] = {"x0": float(x0), "kx": float(kx), "y0": float(y0), "ky": float(ky)}
        m["stats"] = {
            "walls": len(self.walls),
            "walls_with_evidence": sum(1 for w in self.walls if w["evidence"] != "ai"),
            "openings": len(self.openings),
            "dims": len([d for d in self.dims if d["o"] != "d"]),
            "dims_used": sum(1 for d in self.dims if d.get("used")),
            "dims_conflict": sum(1 for d in self.dims if d.get("value") and d.get("used") is False and d["o"] != "d"),
            "rooms_checked": sum(1 for r in rooms if r.get("area_diff_pct") is not None),
            "rooms_ok": sum(1 for r in rooms if r.get("area_diff_pct") is not None and abs(r["area_diff_pct"]) <= 3),
            "unexplained": len(unexpl),
            "axes": len(m["axes"]),
            "uncertain": sum(1 for u in m["uncertain"] if not u.get("confirmed")),
        }
        return m

    # --------------------------------------------------------------- další prvky výkresu (zápis 25)
    def _extras(self, m):
        """osy, výškové kóty, označení prvků, poznámky, šrafy a izolace od AI – v mm, stejnou deformací jako zdi"""
        S = self.S_ann
        m["axes"] = []
        ext_x = [self.X(v) for wl in self.walls if wl["o"] != "d" for v in ((wl["a0"], wl["a1"]) if wl["o"] == "h" else (wl["f1"], wl["f2"]))]
        for ax in getattr(self, "axes_ai", []):
            src = ax["src"]
            if ax["o"] == "v":
                x = self.axis_val("x", ("ax", ax["i"]), ax["c"])
                ya, yb = sorted((self.Y(src["y1"]), self.Y(src["y2"])))
                p1, p2 = (x, ya), (x, yb)
            else:
                y = self.axis_val("y", ("ax", ax["i"]), ax["c"])
                xa, xb = sorted((self.X(src["x1"]), self.X(src["x2"])))
                p1, p2 = (xa, y), (xb, y)
            bub = None
            if src.get("bubble_x") is not None and src.get("bubble_y") is not None:
                bx, by = self.X(src["bubble_x"]), self.Y(src["bubble_y"])
                bub = (bx, p1[1]) if ax["o"] == "h" else (p1[0], by)       # střed kroužku leží na ose
            m["axes"].append({"label": str(src.get("label") or ""), "o": ax["o"], "p1": p1, "p2": p2, "bubble": bub, "r": 5.0 * S})
        m["levels"] = [{"text": str(lv.get("text") or ""), "value_m": lv.get("value_m"), "p": (self.X(lv["x"]), self.Y(lv["y"]))}
                       for lv in self.ai.get("levels", []) or [] if lv.get("x") is not None and lv.get("y") is not None]
        m["marks"] = []
        for mk in self.ai.get("element_marks", []) or []:
            if mk.get("x") is None or mk.get("y") is None or not mk.get("text"):
                continue
            ld = (self.X(mk["leader_x"]), self.Y(mk["leader_y"])) if mk.get("leader_x") is not None and mk.get("leader_y") is not None else None
            m["marks"].append({"text": str(mk["text"]), "frame": mk.get("frame") or "none", "p": (self.X(mk["x"]), self.Y(mk["y"])), "leader": ld,
                               "h": 3.5 * S})
        m["notes"] = []
        for nt in self.ai.get("notes", []) or []:
            if not nt.get("text") or nt.get("x0") is None:
                continue
            x0, x1 = sorted((self.X(nt["x0"]), self.X(nt["x1"])))
            y0, y1 = sorted((self.Y(nt["y0"]), self.Y(nt["y1"])))
            m["notes"].append({"text": str(nt["text"]), "kind": nt.get("kind") or "note", "p": (x0, y1), "w": max(x1 - x0, 20 * S), "h": 2.5 * S})
        m["hatches"] = []
        for hr in self.ai.get("hatch_regions", []) or []:
            poly = [(self.X(p[0]), self.Y(p[1])) for p in hr.get("polygon") or [] if len(p) >= 2]
            if len(poly) < 3:
                continue
            sp = hr.get("spacing_px")
            m["hatches"].append({"pattern": hr.get("pattern") or "other", "poly": poly, "angle": hr.get("angle_deg"),
                                 "spacing": (sp * self.k) if sp else None, "note": hr.get("note") or ""})
        m["insulation"] = []
        for ins in self.ai.get("insulation", []) or []:
            pts = [(self.X(p[0]), self.Y(p[1])) for p in ins.get("polyline") or [] if len(p) >= 2]
            if len(pts) >= 2:
                t = ins.get("thickness_px")
                m["insulation"].append({"kind": ins.get("kind") or "other", "pts": pts, "thickness": (t * self.k) if t else 0.0,
                                        "label": ins.get("label") or ""})

    def uncertain(self, m):
        """
        Co nejde určit jistě – nehádá se, jde do appky k potvrzení nebo opravě před exportem (zápis 25).
        Každá položka: key (stálý klíč pro potvrzení), kind, text, x/y (px listu, kvůli „Ukázat“), confirmed.
        """
        conf = set(self.ai.get("confirmed") or [])
        out = []

        def add(key, kind, text, x=None, y=None, level="warn"):
            out.append({"key": key, "kind": kind, "text": text, "x": x, "y": y, "level": level, "confirmed": key in conf})

        if not self.scale_given:
            add("meritko", "scale", f"Měřítko není na výkrese – pro tisk zvoleno 1:{self.S_ann} (z kót ≈ 1:{self.S:.0f}).")
        for d in self.dims:
            s = d["src"]
            tx, ty = s.get("text_x"), s.get("text_y")
            txt = s.get("value_text") or ""
            if not d.get("value"):
                add(f"kota:{txt}:{round(tx or 0)}:{round(ty or 0)}", "dim", f"Kóta „{txt}“ nejde přečíst jako číslo – opravte hodnotu.", tx, ty)
            elif s.get("confidence") == "low":
                add(f"kota:{txt}:{round(tx or 0)}:{round(ty or 0)}", "dim", f"Kóta „{txt}“ je špatně čitelná – potvrďte hodnotu.", tx, ty)
            if d.get("value") and d.get("used") is False and d["o"] != "d":
                add(f"rozpor:{txt}:{round(tx or 0)}:{round(ty or 0)}", "dim_conflict",
                    f"Kóta „{txt}“ odporuje ostatním kótám (o {d.get('residual', 0):+.0f} mm) – ve výkrese je podle ostatních kót. Opravte ji nebo potvrďte.", tx, ty)
        # rozpor při přesném dorovnání (zápis 28): ostatní kóty platí přesně, tahle ne – ve výkrese má jinou délku,
        # než je napsáno; nic se nerozpočítává ani neschovává, uživatel opraví nebo potvrdí
        for d in self.dims:
            if not (d.get("conflict") and d.get("used") and d.get("value")):
                continue
            s = d["src"]
            txt = s.get("value_text") or d.get("text") or ""
            tx, ty = s.get("text_x"), s.get("text_y")
            delta = d.get("residual", 0.0)
            add(f"rozpor_kota:{txt}:{round(tx or 0)}:{round(ty or 0)}", "dim_conflict",
                f"Kóta „{txt}“ nesouhlasí s ostatními kótami: podle nich je délka {d['value'] + delta:.0f} mm, napsáno {d['value']:.0f} mm "
                f"(rozdíl {delta:+.0f} mm). Ve výkrese je délka podle ostatních kót – opravte špatně přečtenou kótu, nebo potvrďte.", tx, ty)
        dim_tagged = self._dimensioned_clusters()
        for wl in self.walls:
            src = wl["src"]
            cx, cy = (src["x1"] + src["x2"]) / 2, (src["y1"] + src["y2"]) / 2
            name = f"Zeď č. {wl['i'] + 1}"
            if wl["evidence"] == "ai":
                add(f"zed:{wl['i']}:poloha", "wall", f"{name} nemá oporu ve skenu – poloha jen podle čtení. Potvrďte, že zeď existuje.", cx, cy)
            if wl["o"] == "d":
                add(f"zed:{wl['i']}:sikma", "wall", f"{name} je šikmá – poloha a tloušťka nejsou okótované.", cx, cy)
                continue
            if not wl.get("t_mm_ai"):
                t = wl["t"] * self.k
                std = min(STD_THICKNESS, key=lambda v: abs(v - t))
                add(f"zed:{wl['i']}:tloustka", "wall", f"{name}: tloušťka není okótovaná ani přečtená – použita typická {std} mm (ze skenu ≈ {t:.0f} mm).", cx, cy)
            if dim_tagged is not None and not dim_tagged(wl):
                add(f"zed:{wl['i']}:bezkoty", "wall", f"{name} nemá kótu polohy – umístěna podle kresby (poměrem ke kótovaným prvkům).", cx, cy, "info")
        for i, u in enumerate(self.ai.get("unreadable", []) or []):
            add(f"necitelne:{i}:{u.get('what', '')}", "unreadable", f"Nečitelné: {u.get('what', '')} – {u.get('note', '')}".strip(" –"),
                (u["x0"] + u["x1"]) / 2, (u["y0"] + u["y1"]) / 2)
        for i, t in enumerate(self.ai.get("texts", []) or []):
            if t.get("confidence") == "low" or t.get("category") == "correction":
                what = "ruční oprava" if t.get("category") == "correction" else "špatně čitelný text"
                add(f"text:{t.get('text', '')}:{round(t.get('x', 0))}:{round(t.get('y', 0))}", "text", f"{what.capitalize()} „{t.get('text', '')}“ – potvrďte nebo opravte.", t.get("x"), t.get("y"))
        for r in m.get("rooms", []):
            if r.get("area_diff_pct") is not None and abs(r["area_diff_pct"]) > 3:
                add(f"mistnost:{r.get('number')}:{r.get('name')}", "room",
                    f"Místnost {r.get('number', '')} {r.get('name', '')}: plocha z geometrie se liší od napsané o {r['area_diff_pct']:+.1f} %.")
        n_un = len(getattr(self, "unexplained_segs", []))
        if n_un:
            add("nezarazeno", "unexplained", f"{n_un} delších čar ze skenu není ve výkrese (nejsou zdí, kótou ani otvorem). Jsou ve vypnuté hladině PODKLAD – zkontrolujte, zda nechybí zeď.", level="info")
        for wtxt in self.ai.get("warnings", []) or []:
            add(f"ai:{wtxt[:60]}", "ai", "Při čtení: " + wtxt, level="info")
        return out

    def _dimensioned_clusters(self):
        """funkce: má zeď aspoň jeden líc okótovaný (bod mřížky sdílený s kótou)?"""
        def tagged(g, tag):
            if g is None or tag not in g["index"]:
                return False
            c = g["clusters"][g["index"][tag]]
            return any(t[0] in ("d0", "d1") and any(d["n"] == t[1] and d.get("used") for d in self.dims) for t in c["tags"])

        def f(wl):
            g = self.gx if wl["o"] == "v" else self.gy
            return tagged(g, ("wf1", wl["i"])) or tagged(g, ("wf2", wl["i"]))
        return f


def _norm(s):
    return re.sub(r"\s+", "", str(s or "").lower())


def _pt_line_dist(px, py, ln):
    x1, y1, x2, y2 = ln["x1"], ln["y1"], ln["x2"], ln["y2"]
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy or 1.0
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


# ------------------------------------------------------------------ fakta pro výstup odvozená z přečteného (zápis 39)
_POD_CAROU = re.compile(r"pod\s+čarou\s*:?\s*([0-9][0-9 ,.]*(?:\([0-9 ,.]+\))?)", re.I)


def opening_output_facts(m: dict) -> None:
    """Jen to, co je na papíře (zásada „nic nepřidávat“):
    - okno: údaj pod kótovací čarou („pod čarou 1750(850)“ v note) → ``below`` u úseku kóty, který měří otvor;
    - dveře: zárubeň = (stavební otvor − šířka z popisu)/2, když vyjde 25–60 mm (popis 700/1970 v otvoru 800 → 50)."""
    lin = [d for d in m.get("dims", []) if d.get("type") == "linear" and d.get("angle") in (0, 90)]
    for op in m.get("openings", []):
        x0, y0, x1, y1 = op["rect"]
        horiz = op.get("wall_o") == "h"
        lo, hi = (x0, x1) if horiz else (y0, y1)
        if op.get("kind") == "window":
            mt = _POD_CAROU.search(op.get("note") or "")
            if mt:
                below = re.sub(r"\s+", "", mt.group(1)).rstrip(",.")
                for d in lin:
                    if (d["angle"] == 0) != horiz:
                        continue
                    a, b = (d["p1"][0], d["p2"][0]) if horiz else (d["p1"][1], d["p2"][1])
                    if abs(min(a, b) - lo) < 5 and abs(max(a, b) - hi) < 5:
                        d["below"] = below
                        op["below"] = below
        elif op.get("kind") == "door" and op.get("width_mm"):
            z = ((hi - lo) - float(op["width_mm"])) / 2
            if 25 <= z <= 60:
                op["frame_mm"] = round(z / 5) * 5

