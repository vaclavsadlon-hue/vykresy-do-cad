import sys
sys.path.insert(0, sys.argv[1])
import pymupdf as fitz
K = 7500/(650.96-225.74)
def M(x, y): return (round(10000-(621.02-x)*K), round((650.96-y)*K))
p = fitz.open(sys.argv[2])[0]
a,b = int(sys.argv[3]), int(sys.argv[4])
for i,dr in enumerate(p.get_drawings()):
    if a<=i<=b:
        r=dr["rect"]; print(i, round(dr.get("width") or 0,2), dr.get("fill") is not None, len(dr["items"]), "".join(it[0][0] for it in dr["items"])[:12], M(r.x0,r.y1), M(r.x1,r.y0))
