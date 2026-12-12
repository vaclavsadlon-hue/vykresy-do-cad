"""Kandidáti do slovníku zkratek a značek (docs/knowhow/cteni/02_slovnik-zkratek-a-znacek.md) z textů projektů.

Z pravd všech projektů se vyberou krátké tokeny, které vypadají jako zkratka nebo označení prvku (ST1, F1, DOB,
ž.b., tl., Ø…), spočítá se jejich výskyt a v kolika projektech jsou, a označí se, zda už ve slovníku know-how jsou.
Výstup je jen návrh k ručnímu doplnění (význam doplní člověk): _knihovna/slovnik_kandidati.md a .json.
Do know-how (veřejné repo) patří jen obecné zkratky, ne jména, adresy a čísla zakázek.
Běžná česká slova (STOP) a holá slova z dlouhých vět legendy se vyřazují (zápis 40).
"""
from __future__ import annotations

import os
import re
from collections import Counter, defaultdict

from spolecne import ROOT, read_json, write_json

KNOWHOW = os.path.join(ROOT, "docs", "knowhow", "cteni", "02_slovnik-zkratek-a-znacek.md")
TOKEN = re.compile(r"[^\s,;:()\[\]=/+\"']+")          # slova textu (tečky zůstávají: ž.b., tl.)
# běžná česká slova, která regulární výraz zkratky propustí (VELKÁ písmena v legendách, krátká slova s tečkou na konci věty);
# zápis 38: kandidáti byli hlavně „čára, pro, řezu, na“
STOP = set("""
a i o u v k s z na do od po pro při pod nad za se ze ve ke je jsou byl být bez dle nebo ani ale až jak tak to ta ten ty tu
tam kde kdy co čí jen již už než než ještě též viz vč i.e mezi přes před proti mimo kolem vedle
čára čáry čar řez řezu řezy pohled půdorys pohl stav nový nová nové stáv dům domu byt bytu zeď zdi zdí okno okna dveře
dvě tři jedna jeden dva list díl část celá celý celk plán popis výška šířka délka plocha strop střecha podlaha terén
vnější vnitřní horní dolní levý pravý nové nový stávající bourané
plná plné kóta kóty kót oken osy ocel vana síť vlna vlny kout práh malá malé drží vodu lze
""".split())


def known_tokens() -> set[str]:
    if not os.path.isfile(KNOWHOW):
        return set()
    s = open(KNOWHOW, encoding="utf-8").read()
    out = set()
    for cell in re.findall(r"^\|\s*([^|]+?)\s*\|", s, re.M):
        for t in re.split(r"[,/;]|\s+", cell.replace("`", "")):
            t = t.strip()
            if t:
                out.add(_key(t))
    return out


def _key(t: str) -> str:
    return re.sub(r"\d+[a-z]?$", "#", t.strip().strip(",;:()").casefold().replace(" ", ""))


def _candidate(tok: str, words_in_text: int = 1) -> bool:
    if len(tok) > 9 or len(tok) < 1:
        return False
    plain = tok.rstrip(".").casefold()
    if plain in STOP:
        return False
    # dlouhá věta z legendy psaná velkými písmeny: holé slovo bez číslice (4+ písmena) tam zkratka nebývá (AKU, ČV zůstanou)
    if words_in_text > 6 and len(plain) >= 4 and not re.search(r"\d", tok) and "." not in tok:
        return False
    if re.fullmatch(r"[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]{1,4}\d{0,3}[a-z]?", tok):        # ST1, F1, DOB, NP
        return True
    if re.fullmatch(r"[a-záčďéěíňóřšťúůýž]{1,4}\.(?:[a-záčďéěíňóřšťúůýž]{1,3}\.)*", tok):   # tl., ž.b., sv.v.
        return True
    return bool(re.fullmatch(r"[ØŘ∅±]\s?\d*", tok))


def build(projects: list[str], out_dir: str) -> dict:
    known = known_tokens()
    cnt, where, examples = Counter(), defaultdict(set), defaultdict(list)
    for p in projects:
        tp = os.path.join(p, "_vystup", "pravda.json")
        if not os.path.isfile(tp):
            continue
        tr = read_json(tp)
        name = os.path.basename(p)
        for t in tr.get("texts", []):
            toks = TOKEN.findall(t["text"])
            for tok in toks:
                tok = tok.strip("-–")
                if not _candidate(tok, len(toks)):
                    continue
                k = _key(tok)
                cnt[k] += 1
                where[k].add(name)
                if len(examples[k]) < 3 and t["text"] not in examples[k]:
                    examples[k].append(t["text"])
    rows = [{"zkratka": k, "vyskytu": n, "projektu": len(where[k]), "ve_slovniku": k in known, "priklady": examples[k]}
            for k, n in cnt.most_common()]
    write_json(os.path.join(out_dir, "slovnik_kandidati.json"), rows)
    lines = ["# Kandidáti do slovníku zkratek (z projektů, NEVEŘEJNÉ – jen k ručnímu výběru)", "",
             "`#` = číslo (ST# = ST1, ST2…). Nové zkratky s významem doplňte do docs/knowhow/cteni/02_slovnik-zkratek-a-znacek.md.", "",
             "| zkratka | výskytů | projektů | ve slovníku | příklady |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['zkratka']} | {r['vyskytu']} | {r['projektu']} | {'ano' if r['ve_slovniku'] else '**ne**'} | "
                     + " · ".join(e.replace("|", "/") for e in r["priklady"]) + " |")
    with open(os.path.join(out_dir, "slovnik_kandidati.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return {"kandidatu": len(rows), "novych": sum(not r["ve_slovniku"] for r in rows)}
