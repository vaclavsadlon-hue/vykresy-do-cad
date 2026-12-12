import sys, json
sys.path.insert(0, sys.argv[1])
import pymupdf as fitz
K = 7500/(650.96-225.74)
def M(x, y): return (round(10000-(621.02-x)*K,1), round((650.96-y)*K,1))
p = fitz.open(sys.argv[2])[0]
L = []
for dr in p.get_drawings():
    if round(dr.get("width") or 0, 2) != 0.36: continue
    for it in dr["items"]:
        if it[0] == "l": L.append((M(it[1].x, it[1].y), M(it[2].x, it[2].y)))
ticks, hl, vl = [], [], []
for a, b in L:
    dx, dy = b[0]-a[0], b[1]-a[1]
    if 90 < abs(dx) < 110 and 90 < abs(dy) < 110:
        ticks.append(((a[0]+b[0])/2, (a[1]+b[1])/2))
    elif abs(dy) < 0.5 and abs(dx) > 150: hl.append((min(a[0],b[0]), max(a[0],b[0]), a[1]))
    elif abs(dx) < 0.5 and abs(dy) > 150: vl.append((min(a[1],b[1]), max(a[1],b[1]), a[0]))
ticks = sorted(set((round(x), round(y)) for x, y in ticks))
words = []
for bl in p.get_text("dict")["blocks"]:
    for ln in bl.get("lines", []):
        t = "".join(s["text"] for s in ln["spans"]).strip(); b = ln["bbox"]
        if t: words.append((t, M((b[0]+b[2])/2, (b[1]+b[3])/2), ln["dir"]))
chains = []
for orient, lines in (("h", hl), ("v", vl)):
    used = {}
    for lo, hi, c in lines:
        pts = sorted(set(t[0] if orient == "h" else t[1] for t in ticks
                         if abs((t[1] if orient == "h" else t[0]) - c) < 3 and lo - 1 <= (t[0] if orient == "h" else t[1]) <= hi + 1))
        if len(pts) >= 2:
            key = (round(c), tuple(pts))
            used[key] = 1
    # merge: drop chains whose points are a subset of another on same line
    keys = list(used)
    for k in keys:
        if any(k2 != k and k2[0] == k[0] and set(k[1]) < set(k2[1]) for k2 in keys): continue
        chains.append((orient, k[0], list(k[1])))
out = []
for orient, c, pts in sorted(chains):
    segs = []
    for a, b in zip(pts, pts[1:]):
        mid = (a+b)/2
        near = []
        for t, (x, y), d in words:
            u, v = (x, y) if orient == "h" else (y, -x)
            mm, cc = (mid, c) if orient == "h" else (mid, -c)
            if abs(u - mm) < 400 and -400 < v - cc < 300: near.append((round(v-cc), t))
        segs.append((round(b-a), sorted(near, reverse=True)))
    out.append({"smer": orient, "cara": c, "body": pts, "segs": segs})
    print(orient, c, pts, segs)
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False)
