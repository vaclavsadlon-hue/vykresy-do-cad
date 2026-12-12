"""MCP server pro AutoCAD (autocad/mcp_server.py, zápis 35).

    python tests/test_autocad_mcp.py              # protokol, bezpečnost, úpravy modelu (bez AutoCADu, běží i v CI)
    python tests/test_autocad_mcp.py --autocad    # navíc celý scénář bez okna v AutoCADu (accoreconsole)
    python tests/test_autocad_mcp.py --zive       # navíc scénář v běžícím AutoCADu přes COM

Scénář: nový výkres → 4 zdi → okno → kóty → posun zdi o 1 m → kóty se musí přepočítat (asociativní, sedí
na model) → tloušťka zdi → úprava okna (kóty na ostěních jdou s ním) → rozvržení → PDF → AUDIT 0.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "autocad", "mcp_server.py")
sys.path.insert(0, os.path.join(ROOT, "autocad"))

from vykresy_acad import bezpecnost, generator, kroky  # noqa: E402

FAILS: list[str] = []


def check(cond, msg):
    print(("  OK   " if cond else "  CHYBA ") + msg)
    if not cond:
        FAILS.append(msg)


class Klient:
    def __init__(self, env):
        self.p = subprocess.Popen([sys.executable, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=env)
        self.i = 0

    def rpc(self, method, params=None):
        self.i += 1
        msg = {"jsonrpc": "2.0", "id": self.i, "method": method}
        if params is not None:
            msg["params"] = params
        self.p.stdin.write((json.dumps(msg) + "\n").encode())
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def tool(self, name, **args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})["result"]
        txt = r["content"][0]["text"]
        try:
            data = json.loads(txt)
        except ValueError:
            data = {"text": txt}
        return r.get("isError", False), data

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=30)


def model_domu():
    m = kroky.prazdny("test", 100)
    for i, (a, b) in enumerate([((225, 225), (6225, 225)), ((6225, 225), (6225, 4225)), ((6225, 4225), (225, 4225)), ((225, 4225), (225, 225))], 1):
        m["zdi"].append({"id": f"Z{i}", "osa": [list(a), list(b)], "tloustka": 450, "material": "cihla"})
    m["otvory"].append({"id": "O1", "druh": "okno", "zed": "Z1", "od": 1500, "sirka": 1200, "popis": "120/150"})
    m["koty"] += [{"id": "K1", "smer": "h", "body": [[0, 0], [1725, 0], [2925, 0], [6450, 0]], "cara": -1000},
                  {"id": "K3", "smer": "v", "body": [[6450, 0], [6450, 4450]], "cara": 7300}]
    return m


def test_bez_autocadu():
    print("== protokol a bezpečnost (bez AutoCADu)")
    tmp = tempfile.mkdtemp(prefix="vk_mcp_test_")
    mistni = os.path.join(tmp, "znalosti")
    os.makedirs(mistni)
    with open(os.path.join(mistni, "postup.md"), "w", encoding="utf-8") as f:
        f.write("---\nverze: 1\ngenerator: \">=9.0\"\noblast: styl\npro: kresleni\n---\nKANCELÁŘ: okna vždy s rámem.\n")
    with open(os.path.join(mistni, "kancelar.md"), "w", encoding="utf-8") as f:
        f.write("Vlastní téma kanceláře.\n")
    env = dict(os.environ, PYTHONUTF8="1", VYKRESY_MCP_SLOZKY=tmp, VYKRESY_MCP_ZNALOSTI=mistni)
    k = Klient(env)
    r = k.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
    check(r["result"]["serverInfo"]["name"] == "vykresy-autocad", "initialize")
    names = [t["name"] for t in k.rpc("tools/list")["result"]["tools"]]
    check(len(names) >= 25, f"tools/list: {len(names)} nástrojů")
    check(not any("prikaz" in n or "lisp" in n or "shell" in n for n in names), "žádný nástroj pro libovolný příkaz / LISP / shell")
    for need in ("nakresli_zed", "vloz_otvor", "kotuj_retez", "posun_zed", "kontrola_kot", "rozvrzeni", "tisk_pdf"):
        check(need in names, f"nástroj {need}")
    err, d = k.tool("prikaz_autocadu", text="(command \"_.QUIT\")")
    check(err, "neznámý nástroj prikaz_autocadu → chyba")
    err, d = k.tool("novy_vykres", dwg=r"C:\Windows\Temp\x.dwg")
    check(err and "PermissionError" in d.get("text", ""), "zápis mimo povolené složky odmítnut")
    err, d = k.tool("kontrola_dwg", dwg=os.path.join(ROOT, "README.md"))
    check(err, "jiná přípona než .dwg odmítnuta")
    err, d = k.tool("nakresli_dwg", dwg=os.path.join(tmp, "a.dwg"), model_cesta=os.path.join(ROOT, "tests", "data", "ground_truth.json"))
    check(err and "PermissionError" in d.get("text", ""), "čtení modelu mimo povolené složky odmítnuto")
    err, d = k.tool("znalosti")
    check(not err and "postup" in d.get("temata", []) and "konvence-pudorysu" in d.get("temata", []), "znalosti: seznam témat")
    err, d = k.tool("znalosti", tema="konvence-pudorysu")
    check(not err and "Překlady" in d.get("text", ""), "znalosti: text tématu")
    check(not err and d.get("hlavicky", [{}])[0].get("oblast") == "styl", "znalosti: hlavička tématu (oblast styl)")
    err, d = k.tool("znalosti", tema="../../CLAUDE")
    check(err, "znalosti: téma mimo složku odmítnuto")
    err, d = k.tool("znalosti", tema="postup")
    check(not err and d["text"].index("Postup kreslení") < d["text"].index("KANCELÁŘ") and len(d.get("varovani", [])) == 1,
          "znalosti: místní doplněk za základem + varování na novější generátor")
    err, d = k.tool("znalosti")
    check("kancelar" in d.get("temata", []), "znalosti: místní téma v seznamu")
    res = k.rpc("resources/list")["result"]["resources"]
    check(any(x["uri"] == "znalosti://postup" for x in res), "resources/list: znalosti://postup")
    rr = k.rpc("resources/read", {"uri": "znalosti://chyby"})
    check("Chyby" in rr["result"]["contents"][0]["text"] and not rr["result"]["contents"][0]["text"].startswith("---"),
          "resources/read: text bez hlavičky")
    check("error" in k.rpc("resources/read", {"uri": "file:///C:/Windows/win.ini"}), "resources/read: cizí URI odmítnuto")
    check(k.rpc("bogus/method").get("error", {}).get("code") == -32601, "neznámá metoda → -32601")
    k.close()

    try:
        kroky.program_hladina('X" (command "_.QUIT")', 7, "Continuous", 25, True, "")
        check(False, "jméno hladiny s uvozovkou odmítnuto")
    except ValueError:
        check(True, "jméno hladiny s uvozovkou odmítnuto")
    check(generator.lstr('a"b\\c (x)') == '"a\\"b\\\\c (x)"', "text pro AutoLISP escapuje uvozovky a zpětná lomítka")
    check(generator.lstr("Obývací") == '"Ob\\U+00FDvac\\U+00ED"', "čeština jako \\U+XXXX")
    try:
        bezpecnost.cesta(os.path.join(tmp, "..", "unik.dwg"), (".dwg",))
        check(False, "cesta s .. mimo povolenou složku odmítnuta")
    except PermissionError:
        check(True, "cesta s .. mimo povolenou složku odmítnuta")

    print("== úpravy modelu")
    m = model_domu()
    telo, m2, info = kroky.posun_zdi(m, "Z2", [1000, 0])
    z = {w["id"]: w for w in m2["zdi"]}
    check(z["Z2"]["osa"] == [[7225.0, 225.0], [7225.0, 4225.0]], "posun_zed: osa posunuté zdi")
    check(z["Z1"]["osa"][1] == [7225.0, 225.0] and z["Z1"]["osa"][0] == [225, 225], "posun_zed: navazující zeď se protáhne")
    kk = {x["id"]: x for x in m2["koty"]}
    check(kk["K1"]["body"][-1] == [7450.0, 0.0] and kk["K1"]["body"][2] == [2925, 0], "posun_zed: body kót v okně posunuty, ostatní ne")
    check(kk["K3"]["cara"] == 8300.0, "posun_zed: kótovací čára rovnoběžné kóty jde se zdí")
    check(m2["otvory"][0]["od"] == 1500, "posun_zed: okno v jiné zdi zůstane")
    check(any("vk:natahni" in t for t in telo), "posun_zed: AutoCAD natahuje (STRETCH)")
    try:
        kroky.posun_zdi(m, "Z2", [0, 500])
        check(False, "posun podél osy odmítnut")
    except ValueError:
        check(True, "posun podél osy odmítnut")
    telo, m3, _ = kroky.tloustka_zdi(m, "Z3", 600, "vnitrni")
    z3 = {w["id"]: w for w in m3["zdi"]}["Z3"]
    check(z3["tloustka"] == 600 and z3["osa"][0][1] == 4300.0 and z3["presah"] == [225.0, 225.0], "tloušťka: zeď roste ven, čela zůstanou")
    check({x["id"]: x for x in m3["koty"]}["K3"]["body"][1] == [6450.0, 4600.0], "tloušťka: kóta na vnějším líci se posune")
    telo, m4 = kroky.uprav_otvor(m, "O1", {"sirka": 1800})
    check({x["id"]: x for x in m4["koty"]}["K1"]["body"][2] == [3525.0, 0.0], "úprava okna: kóta na ostění jde s ním")
    telo, m5, sm = kroky.smaz(m, "Z1")
    check(sm == ["Z1", "O1"] and not m5["otvory"], "smazání zdi smaže i její otvory")
    key, el = kroky.prvek(m, "zed", {"osa": [[0, 0], [1000, 0]], "tloustka": 150})
    check(key == "zdi" and el["id"] == "Z5" and el["material"] == "nezname", "nová zeď dostane volné id")
    shutil.rmtree(tmp, ignore_errors=True)


def scenar(zive: bool):
    print(f"== scénář v AutoCADu ({'běžící AutoCAD, COM' if zive else 'bez okna, accoreconsole'})")
    tmp = tempfile.mkdtemp(prefix="vk_mcp_scenar_")
    env = dict(os.environ, PYTHONUTF8="1", VYKRESY_MCP_SLOZKY=tmp)
    dwg = os.path.join(tmp, "dum.dwg")
    k = Klient(env)
    k.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
    Z = {"zive": zive}
    err, d = k.tool("novy_vykres", dwg=dwg, nazev="Test MCP", **Z)
    check(not err, f"novy_vykres ({d.get('rezim')})")
    for w in model_domu()["zdi"]:
        err, d = k.tool("nakresli_zed", dwg=dwg, osa=w["osa"], tloustka=w["tloustka"], material="cihla", id=w["id"], **Z)
        check(not err, f"nakresli_zed {w['id']}")
    err, d = k.tool("vloz_otvor", dwg=dwg, zed="Z1", druh="okno", od=1500, sirka=1200, popis="120/150", id="O1", **Z)
    check(not err, "vloz_otvor O1")
    err, d = k.tool("kotuj_retez", dwg=dwg, smer="h", body=[[0, 0], [1725, 0], [2925, 0], [6450, 0]], cara=-1000, id="K1", **Z)
    check(not err, "kotuj_retez K1")
    err, d = k.tool("kotuj_retez", dwg=dwg, smer="v", body=[[6450, 0], [6450, 4450]], cara=7300, id="K3", **Z)
    check(not err, "kotuj_retez K3")
    err, d = k.tool("posun_zed", dwg=dwg, id="Z2", posun=[1000, 0], **Z)
    check(not err, "posun_zed Z2 o 1 m")
    err, d = k.tool("kontrola_kot", dwg=dwg, **Z)
    meri = {(x["kota"], x["usek"]): x["meri"] for x in d.get("koty", [])}
    check(meri.get(("K1", 3)) == 4525.0, f"po posunu kóta 3525 → {meri.get(('K1', 3))} (čekám 4525)")
    check(d.get("asociativnich") == d.get("kot") == 4 and not d.get("problemy"), f"kóty asociativní {d.get('asociativnich')}/{d.get('kot')}, problémy {d.get('problemy')}")
    err, d = k.tool("zmen_tloustku_zdi", dwg=dwg, id="Z3", tloustka=600, **Z)
    check(not err, "zmen_tloustku_zdi Z3 → 600")
    err, d = k.tool("uprav_otvor", dwg=dwg, id="O1", sirka=1800, popis="180/150", **Z)
    check(not err, "uprav_otvor O1 → 1800")
    err, d = k.tool("kontrola_kot", dwg=dwg, **Z)
    meri = {(x["kota"], x["usek"]): x["meri"] for x in d.get("koty", [])}
    check(meri.get(("K1", 2)) == 1800.0 and meri.get(("K3", 1)) == 4600.0 and not d.get("problemy"),
          f"kóty po úpravách: okno {meri.get(('K1', 2))}, výška {meri.get(('K3', 1))}, problémy {d.get('problemy')}")
    err, d = k.tool("rozvrzeni", dwg=dwg, format="A3", **Z)
    check(not err, "rozvrzeni A3")
    err, d = k.tool("tisk_pdf", dwg=dwg, pdf=os.path.join(tmp, "dum.pdf"))
    check(not err and os.path.isfile(os.path.join(tmp, "dum.pdf")), "tisk_pdf")
    err, d = k.tool("kontrola_dwg", dwg=dwg)
    check("Celkem nalezeno 0 chyb" in d.get("AUDIT", ""), f"AUDIT: {d.get('AUDIT')}")
    k.close()
    print("  výstupy:", tmp)


if __name__ == "__main__":
    test_bez_autocadu()
    if "--autocad" in sys.argv:
        scenar(False)
    if "--zive" in sys.argv:
        scenar(True)
    print("\nVÝSLEDEK:", "vše prošlo" if not FAILS else f"{len(FAILS)} chyb")
    sys.exit(1 if FAILS else 0)
