"""Úloha č. 1: model vykresy-acad z vektorového PDF předlohy (zápis 37).

python -I stavba.py <pylib> <pdf> <koty.json> <výstup.json>
Geometrie zdí a otvorů je zapsaná ručně podle kót; detailní kresba (překlady, rámy, prahy, zařizovací
předměty, skříně, obklad, výškové kóty, značky, tabulky) se bere přímo z cest PDF podle indexů.
"""
import sys, json, re
sys.path.insert(0, sys.argv[1])
import pymupdf as fitz

K = 7500 / (650.96 - 225.74)          # mm skutečnosti na 1 pt (1:50)
def M(x, y): return (round(10000 - (621.02 - x) * K, 1), round((650.96 - y) * K, 1))

page = fitz.open(sys.argv[2])[0]
DR = page.get_drawings()

def bez(p0, p1, p2, p3, n=8):
    out = []
    for i in range(1, n + 1):
        t = i / n; u = 1 - t
        out.append(fitz.Point(u**3*p0.x + 3*u*u*t*p1.x + 3*u*t*t*p2.x + t**3*p3.x,
                              u**3*p0.y + 3*u*u*t*p1.y + 3*u*t*t*p2.y + t**3*p3.y))
    return out

def cesty(idx, posun=(0.0, 0.0)):
    """polylinie (v mm) z cesty PDF; navazující úseky se spojí, obdélníky jsou uzavřené"""
    res = []
    cur = None
    def flush():
        nonlocal cur
        if cur and len(cur) >= 2:
            res.append({"body": cur, "uzavrena": False})
        cur = None
    def P(q): m = M(q.x, q.y); return [round(m[0] + posun[0], 1), round(m[1] + posun[1], 1)]
    for it in DR[idx]["items"]:
        if it[0] in ("re", "qu"):
            flush()
            if it[0] == "re":
                r = it[1]; q = [fitz.Point(r.x0, r.y0), fitz.Point(r.x1, r.y0), fitz.Point(r.x1, r.y1), fitz.Point(r.x0, r.y1)]
            else:
                qq = it[1]; q = [qq.ul, qq.ur, qq.lr, qq.ll]
            res.append({"body": [P(v) for v in q], "uzavrena": True})
            continue
        a = it[1]
        pts = [it[2]] if it[0] == "l" else bez(it[1], it[2], it[3], it[4])
        if cur is None or cur[-1] != P(a):
            flush(); cur = [P(a)]
        cur += [P(v) for v in pts]
    flush()
    for c in res:                      # uzavřené smyčky z čar
        if not c["uzavrena"] and len(c["body"]) > 3 and c["body"][0] == c["body"][-1]:
            c["body"].pop(); c["uzavrena"] = True
    return res

def rozsah(*rr):
    out = []
    for r in rr:
        if isinstance(r, int): out.append(r)
        else: out += list(range(r[0], r[1] + 1))
    return out

# ------------------------------------------------------------------ čáry z předlohy podle hladin
SKUPINY = {
    "ZARIZENI": rozsah(737, 740, (928, 950), (1196, 1200)),                       # vana, WC, umyvadla, skříně
    "OBKLAD": rozsah((1370, 1376)),
    "DVERE": rozsah(750, 751, 766, 767, (771, 774), (960, 969), 1542, 1543, 1549, 1550, 1557, 1558),  # zárubně, prahy
    "PREKLADY": rozsah((1393, 1450), (1460, 1476), (1480, 1487), (1519, 1533), 1540, 1541, 1547, 1548, 1559, 1560),
    "KOTY_VYSKOVE": rozsah((1451, 1459), (1477, 1479), (1544, 1546), (1551, 1556)),
    "OZNACENI": rozsah((1186, 1195), (1488, 1491), (1534, 1539), (1561, 1566), (1214, 1215)),
    "TEXT": rozsah((803, 813), (1377, 1386), 1212, 1242, 1243, 1247),               # tabulky, ±0,00, severka
    "HRANY_POHLED": rozsah(1125),                                                    # zlom vlevo
}
# značky dveří: osa dveří + kroužek; posun tak, aby kóty 975 / 550 / 700 z předlohy seděly na celé mm
ZNACKY_DVERI = {(951, 1179, 1180): (-1.8, 0.0), (952, 1181, 1182): (-1.0, 0.0), (1183, 1184, 1185): (0.0, 31.0)}

cary = []
for vrstva, idxs in SKUPINY.items():
    for i in idxs:
        if i in (1451, 1457):           # duplicitní krátké čárky výškových kót jsou i v 1453/1459 – ponechat vše
            pass
        for c in cesty(i):
            cary.append(dict(c, vrstva=vrstva))
for idxs, d in ZNACKY_DVERI.items():
    for i in idxs:
        for c in cesty(i, d):
            cary.append(dict(c, vrstva="OZNACENI"))
# rámečky vzorků v legendě
legenda = {"obvod": cesty(989)[0]["body"], "p115": cesty(1010)[0]["body"], "p140": cesty(1039)[0]["body"]}

# ------------------------------------------------------------------ zdi a otvory (rozměry z kót)
EXT = [["ANSI31", 0.47, 0], ["DASH", 0.47, 135]]
zdi = [
    {"id": "Z1", "osa": [[-305, 7250], [9750, 7250]], "tloustka": 500, "material": "cihla", "nosna": True, "presah": [0, 250], "vzor": EXT,
     "poznamka": "Porotherm 50 EKO+ Profi"},
    {"id": "Z2", "osa": [[9750, 250], [9750, 7250]], "tloustka": 500, "material": "cihla", "nosna": True, "vzor": EXT},
    {"id": "Z3", "osa": [[-305, 250], [9750, 250]], "tloustka": 500, "material": "cihla", "nosna": True, "presah": [0, 250], "vzor": EXT},
    {"id": "Z4", "osa": [[3930, 250], [3930, 7250]], "tloustka": 140, "material": "cihla", "nosna": False, "vzor": [], "poznamka": "Porotherm Profi 14"},
    {"id": "Z5", "osa": [[4000, 4337.5], [7342.5, 4337.5]], "tloustka": 115, "material": "cihla", "nosna": False, "presah": [0, 57.5], "vzor": []},
    {"id": "Z6", "osa": [[6242.5, 4337.5], [6242.5, 7250]], "tloustka": 115, "material": "cihla", "nosna": False, "vzor": []},
    {"id": "Z7", "osa": [[7342.5, 3457.5], [7342.5, 4337.5]], "tloustka": 115, "material": "cihla", "nosna": False, "vzor": []},
    {"id": "Z8", "osa": [[7342.5, 3457.5], [9750, 3457.5]], "tloustka": 115, "material": "cihla", "nosna": False, "vzor": []},
    {"id": "Z9", "osa": [[8442.5, 3457.5], [8442.5, 4815]], "tloustka": 115, "material": "cihla", "nosna": False, "presah": [57.5, 0], "vzor": []},
]
RAM = {"sirka": 50, "posun": -50, "pricka": 100}
otvory = [
    {"id": "O1", "druh": "okno", "zed": "Z1", "od": 305, "sirka": 2500, "vyska": 1280, "parapet": 750, "ram": RAM},
    {"id": "O2", "druh": "okno", "zed": "Z2", "od": 4750, "sirka": 1000, "vyska": 2280, "ram": RAM},
    {"id": "O3", "druh": "okno", "zed": "Z2", "od": 1250, "sirka": 1000, "vyska": 2280, "ram": RAM},
    {"id": "O4", "druh": "okno", "zed": "Z3", "od": 4805, "sirka": 2000, "vyska": 2280, "ram": RAM},
    {"id": "O5", "druh": "okno", "zed": "Z3", "od": 385, "sirka": 2500, "vyska": 1280, "parapet": 750, "ram": RAM},
    {"id": "D1", "druh": "dvere", "zed": "Z5", "od": 840, "sirka": 800, "vyska": 2000, "zarubne": 50, "pant": "od", "strana": "vlevo"},
    {"id": "D2", "druh": "dvere", "zed": "Z5", "od": 2450, "sirka": 800, "vyska": 2000, "zarubne": 50, "pant": "od", "strana": "vlevo"},
    {"id": "D3", "druh": "dvere", "zed": "Z4", "od": 500, "sirka": 900, "vyska": 2000, "zarubne": 50, "pant": "od", "strana": "vlevo"},
]

# ------------------------------------------------------------------ kóty z předlohy
def snap(v): return round(v / 5.0) * 5
koty_raw = json.load(open(sys.argv[3], encoding="utf-8"))
retezy = {}
for k in koty_raw:
    cara = snap(k["cara"])
    pts = sorted(set(snap(v) for v in k["body"]))
    druhy = {}
    for (a, b), (L, near) in zip(zip(k["body"], k["body"][1:]), k["segs"]):
        low = [t for off, t in near if -135 <= off <= -80 and re.fullmatch(r"[\d ()]+", t)]
        if low:
            druhy[(snap(a), snap(b))] = low[0]
    retezy.setdefault((k["smer"], cara), []).append((pts, druhy))
koty = []
n = 0
for (smer, cara), parts in sorted(retezy.items()):
    parts.sort()
    merged = []
    for pts, dr in parts:
        if merged and merged[-1][0][-1] >= pts[0] - 0.1 and merged[-1][0][-1] <= pts[0] + 0.1:
            merged[-1] = (merged[-1][0] + pts[1:], {**merged[-1][1], **dr})
        elif merged and set(pts) <= set(merged[-1][0]):
            merged[-1][1].update(dr)
        else:
            merged.append((pts, dict(dr)))
    for pts, dr in merged:
        if smer == "h" and cara == 5000:
            pts = [p for p in pts if p != 9125]          # značka svislé kóty 9126 leží na této čáře
        pts = [p for i, p in enumerate(pts) if i == 0 or p - pts[i - 1] >= 20]
        if len(pts) < 2:
            continue
        if smer == "h" and cara == 3985:
            dr = {}                                     # „765“ patří svislé kótě
        n += 1
        body = [[p, cara] if smer == "h" else [cara, p] for p in pts]
        texty = [("<>\\X" + dr[(a, b)]) if (a, b) in dr else None for a, b in zip(pts, pts[1:])]
        k = {"id": f"K{n}", "smer": smer, "body": body, "cara": cara, "hledat": True}
        if any(texty):
            k["texty"] = texty
        koty.append(k)
# krátké kóty: text vyvedený odkazovou čarou jako v předloze (text kóty skrytý, pevný text + odkaz z PDF)
VYVEDENE = [  # (směr, čára, a, b, text, poloha, rot, cesta odkazu)
    ("h", 6480, 3860, 4000, "140", (3665, 6644), 0, 1131), ("h", 6480, 6185, 6300, "115", (6023, 6632), 0, 1142),
    ("h", 5685, 3860, 4000, "140", (3668, 5844), 0, 1154), ("h", 5685, 6185, 6300, "115", (5977, 5960), 0, 1148),
    ("h", 5685, 6300, 6450, "150", (6610, 5893), 0, 1502), ("h", 5225, 6185, 6300, "115", (6030, 5340), 0, 1392),
    ("h", 3030, 3860, 4000, "140", (4210, 3246), 0, 1160), ("v", 9125, 3400, 3515, "115", (8958, 3183), 90, 1166),
    ("v", 4240, 4280, 4395, "115", (4081, 4057), 90, 1172), ("v", 1450, 7000, 7500, "500", (1159, 6786), 90, 1178),
    ("v", 2695, 0, 500, "500", (2373, -219), 90, 1211), ("v", 4245, 0, 500, "500", (3937, -259), 90, 1342),
    ("v", 9125, 0, 500, "500", (8816, -274), 90, 1348), ("v", 9125, 7000, 7500, "500", (8788, 7733), 90, 1318),
    ("v", 11815, 7250, 7500, "250", (11496, 7850), 90, 1324), ("v", 11815, 0, 250, "250", (11499, -344), 90, 1336),
    ("h", -2010, 9750, 10000, "250", (10327, -1685), 0, 1330), ("h", 3985, 7285, 7400, "115", (7069, 4151), 0, 1513),
    ("v", 7615, 4280, 4395, "115", (7533, 4310), 90, None), ("h", 5000, 8385, 8500, "115", (8443, 5096), 0, None),
]
VYVEDENE_TEXTY = []
for smer, cara, a, b, t, p, r, ld in VYVEDENE:
    hit = False
    for k in koty:
        if k["smer"] != smer or k["cara"] != cara:
            continue
        xs = [q[0] if smer == "h" else q[1] for q in k["body"]]
        for i in range(len(xs) - 1):
            if xs[i] == a and xs[i + 1] == b:
                k.setdefault("texty", [None] * (len(xs) - 1))[i] = " "
                hit = True
    if not hit:
        raise SystemExit(f"kóta {smer} {cara} {a}-{b} nenalezena")
    VYVEDENE_TEXTY.append((t, p, r))
    if ld is not None:
        for c in cesty(ld):
            cary.append(dict(c, vrstva="KOTY"))
# 10055 od zlomu (předloha má na začátku zlom místo značky)
for cara in (9395, -2010):
    for k in koty:
        if k["smer"] == "h" and k["cara"] == cara:
            k["body"].insert(0, [-305, cara])
            if k.get("texty"):
                k["texty"].insert(0, None)

# ------------------------------------------------------------------ texty (polohy z předlohy)
T = []
def tx(text, p, vyska=2.5, rot=0, vrstva="TEXT", **kw):
    T.append(dict({"text": text, "p": list(p), "vyska": vyska, "rot": rot, "vrstva": vrstva, "pevne": True}, **kw))
for t, p, r in [("O1", (1250, 7946), 0), ("O2", (10447, 5500), 270), ("O3", (10447, 2000), 270), ("O4", (5500, -445), 0),
                ("O5", (1331, -445), 0), ("P3", (2621, 7931), 0), ("P3", (-35, -393), 0), ("P1", (10442, 4935), 270),
                ("P1", (10442, 1444), 270), ("P2", (4369, -381), 0), ("P4", (7320, 5040), 0), ("P4", (4719, 3658), 0),
                ("P4", (3244, 1771), 90)]:
    tx(t, p, 2.5, r, "OZNACENI")
for zn, c, r in [("D1", (5210.0, 5379.7), 0), ("D2", (6850.0, 5380.8), 0), ("D3", (2933.6, 1201.0), 90)]:
    off = 72
    if r == 0:
        tx(zn, (c[0], c[1] + off), 2.2, 0, "OZNACENI"); tx("P", (c[0], c[1] - off), 2.2, 0, "OZNACENI")
    else:
        tx(zn, (c[0] - off, c[1]), 2.2, 90, "OZNACENI"); tx("P", (c[0] + off, c[1]), 2.2, 90, "OZNACENI")
for t, p, r in [("700", (5111, 4636), 90), ("1970", (5319, 4637), 90), ("700", (6736, 4641), 90), ("1970", (6944, 4640), 90),
                ("800", (3616, 1264), 0), ("1970", (3616, 1056), 0)]:
    tx(t, p, 2.5, r, "DVERE")
for t, p, r in [("+2,360", (10356, 5827), 0), ("+2,360", (10356, 2328), 0), ("+2,360", (5906, 919), 90), ("+2,100", (1856, 906), 90),
                ("+2,000", (5210, 3932), 90), ("+2,000", (6820, 3932), 90), ("+2,000", (4641, 1661), 0)]:
    tx(t, p, 2.5, r, "KOTY_VYSKOVE")
tx("±0,00", (5402, 1970))
for t, p, r in VYVEDENE_TEXTY:
    tx(t, p, 2.5, r, "KOTY")
for t, p in [("1.6", (7740, 1932)), ("1.7", (5164, 6114)), ("1.8", (7906, 6115)), ("1.9", (2232, 3815))]:
    tx(t, p, 3.5, 0, "MISTNOSTI")
# legenda, výpis prvků, tabulky, severka (vlevo zarovnané: levý dolní roh textu z předlohy)
B = 35   # účaří nad spodkem rámečku textu
for t, p, h in [("LEGENDA MATERIÁLŮ", (12242, 9598), 4.5), ("ZDIVO OBVODOVÉ", (13173, 9257), 2.5),
                ("CIHLA POROTHERM 50 EKO+PROFI broušená - tl. 500 mm", (13180, 9044), 1.9), ("ZDIVO NENOSNÉ", (13165, 8728), 2.5),
                ("CIHLA POROTHERM PROFI 11,5 broušená - tl. 115 mm", (13127, 8510), 1.9), ("ZDIVO NENOSNÉ", (13165, 8178), 2.5),
                ("CIHLA POROTHERM PROFI 14 broušená - tl. 140 mm", (13183, 7959), 1.9),
                ("VÝPIS PRVKŮ", (16828, 9626), 4.5), ("OKNO", (17285, 9162), 2.5), ("DVEŘE", (17285, 8636), 2.5),
                ("TABULKA MÍSTNOSTÍ", (12232, 7275), 4.5), ("VÝPIS PŘEKLADŮ", (12299, 3986), 4.5),
                ("LOŽNICE", (12912, 6438), 2.5), ("ŠATNA", (12912, 6028), 2.5), ("KOUPELNA", (12912, 5643), 2.5),
                ("OBÝVACÍ POKOJ", (12912, 5207), 2.5), ("DŘEVĚNÉ LAMELY", (15920, 6438), 2.5), ("DŘEVĚNÉ LAMELY", (15920, 6028), 2.5),
                ("KERAMICKÁ DLAŽBA", (15920, 5617), 2.5), ("DŘEVĚNÉ LAMELY", (15920, 5207), 2.5), ("CELKEM", (12347, 4840), 2.5),
                ("5x PTH KP 7 - 1250 mm", (12809, 3351), 2.5), ("5x PTH KP 7 - 2500 mm", (12809, 3105), 2.5),
                ("5x PTH KP 7 - 3000 mm", (12809, 2869), 2.5), ("1x PTH KP 11,5 - 1250 mm", (12809, 2633), 2.5)]:
    tx(t, (p[0], p[1] + B), h, zarovnani="vlevo")
for t, p, h in [("O", (17036, 9270), 2.5), ("D", (17040, 8735), 2.5), ("S", (16543, 2276), 3.7),
                ("Č.", (12571, 6950), 2.2), ("DRUH MÍSTNOSTI", (13743, 6950), 2.2), ("PLOCHA (m²)", (15246, 6976), 2.2),
                ("NÁŠLAPNÁ VRSTVA", (16873, 6950), 2.2),
                ("1.6", (12570, 6560), 2.5), ("18,8400", (15246, 6572), 2.5), ("1.7", (12570, 6149), 2.5), ("5,6910", (15245, 6162), 2.5),
                ("1.8", (12570, 5739), 2.5), ("10,0329", (15246, 5751), 2.5), ("1.9", (12570, 5329), 2.5), ("71,0610", (15246, 5341), 2.5),
                ("105,6249", (15246, 4937), 2.5),
                ("OZN.", (12555, 3751), 2.2), ("TYP PŘEKLADU", (13956, 3726), 2.2), ("POČET PŘEKLADŮ", (15846, 3726), 2.0),
                ("CELKEM KS", (17150, 3751), 2.2),
                ("P1", (12554, 3448), 2.5), ("2", (15846, 3448), 2.5), ("10", (17150, 3448), 2.5),
                ("P2", (12554, 3202), 2.5), ("1", (15846, 3202), 2.5), ("5", (17150, 3202), 2.5),
                ("P3", (12554, 2966), 2.5), ("2", (15846, 2966), 2.5), ("10", (17150, 2966), 2.5),
                ("P4", (12554, 2730), 2.5), ("3", (15846, 2730), 2.5), ("3", (17150, 2730), 2.5)]:
    tx(t, p, h)

srafy = [
    {"id": "S1", "material": "cihla", "obrys": legenda["obvod"], "vzor": EXT[0]},
    {"id": "S2", "material": "cihla", "obrys": legenda["obvod"], "vzor": EXT[1]},
    {"id": "S3", "material": "cihla", "obrys": legenda["p115"], "vzor": ["LINE", 0.315, 0]},
    {"id": "S4", "material": "cihla", "obrys": legenda["p140"], "vzor": ["ANSI31", 0.7, 0]},
]

model = {
    "format": "vykresy-acad", "verze": 1, "nazev": "Úloha č.1 – půdorys", "druh": "pudorys", "meritko": 50,
    "list": {"format": "A3", "okno": [20, 5, 415, 292], "stred": [9200, 3050]},
    "razitko": {"akce": "124 PSI1", "vykres": "ÚLOHA Č.1", "datum": "09/2026", "cislo": "1",
                "zdroj": "student T. Šítalová, vyučující Ing. V. Kabíčková"},
    "zdi": zdi, "otvory": otvory, "koty": koty, "mistnosti": [], "texty": T, "cary": cary, "srafy": srafy, "vyskove": [],
    "nejista": [],
}
json.dump(model, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("zdi", len(zdi), "otvory", len(otvory), "koty", len(koty), "segmentu", sum(len(k["body"]) - 1 for k in koty),
      "texty", len(T), "cary", len(cary))
for k in koty: print(k["id"], k["smer"], k["cara"], [p[0] if k["smer"] == "h" else p[1] for p in k["body"]], k.get("texty"))
