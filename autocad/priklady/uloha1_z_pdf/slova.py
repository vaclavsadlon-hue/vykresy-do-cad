import sys
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, sys.argv[1])
import pymupdf as fitz
K = 7500/(650.96-225.74)
def M(x, y): return (round(10000-(621.02-x)*K), round((650.96-y)*K))
p = fitz.open(sys.argv[2])[0]
for l in p.get_text("dict")["blocks"]:
    for ln in l.get("lines", []):
        t = "".join(s["text"] for s in ln["spans"]).strip()
        if not t: continue
        b = ln["bbox"]; c = M((b[0]+b[2])/2, (b[1]+b[3])/2)
        if (c[0] < 11800) != (len(sys.argv) > 3): print(repr(t), c, tuple(round(v) for v in ln["dir"]), round(ln["spans"][0]["size"]*K), [round(v) for v in M(b[0],b[3])])
