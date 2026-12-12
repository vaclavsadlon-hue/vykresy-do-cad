"""
Styl kanceláře ve výstupech (zápis 40): py/vykresy/kancelar.py → DXF z appky, AutoLISP pro AutoCAD.

python tests/test_styl_kancelare.py              # testy, DXF + PNG náhled do tests/out/
python tests/test_styl_kancelare.py --autocad    # navíc MCP server se stylem v AutoCADu bez okna
python tests/test_styl_kancelare.py --styl CESTA # navíc skutečný styl (např. projekty-uceni/_knihovna/styl_kancelare.json)

Ověřuje se syntetickým stylem tests/styl_kancelare_test.json (smyšlené názvy):
  - načtení a kontrola (neplatný formát, zlé jméno hladiny, netisknutá hladina jako cíl, kótovací styl podle měřítka, písmo),
  - bez stylu je DXF beze změny (stejný text jako dřív),
  - se stylem: hladiny kanceláře (jméno, barva, typ a tloušťka čáry), žádná entita na přejmenované hladině appky,
    kóty ve stylu K50 / M100 (šikmé čárky, DIMSCALE), písmo ISOCPEUR, audit bez chyb, PNG náhled,
  - příkazy jádra export_package a model_json se stylem (model pro AutoCAD nese styl s sebou),
  - AutoLISP dovětek pro AutoCAD (autocad/vykresy_acad/kancelar_acad.py): jen ASCII, jména hladin escapovaná.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "py"))
sys.path.insert(0, os.path.join(ROOT, "autocad"))
sys.path.insert(0, HERE)

import ezdxf  # noqa: E402

from vykresy import dxfout, kancelar  # noqa: E402

D = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "out")
STYL = os.path.join(HERE, "styl_kancelare_test.json")      # smyšlený styl (tests/data je mimo git)
_state = {}


def _model():
    if "model" not in _state:
        import cv2
        import fake_ai
        from vykresy import api
        sheet = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
        assert sheet is not None, "chybí tests/data/vykres_300dpi.png – spusťte python tests/make_synthetic.py"
        gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
        api._set_sheet(sheet, 300.0, (420.0, 297.0), "test")
        api.c_reconstruct(fake_ai.make(gt, 300.0, sigma_pct=0.3, seed=1))
        _state["model"] = api.S["model"]
    return _state["model"]


def _doc(text):
    import io
    return ezdxf.read(io.StringIO(text))


def test_nacteni_a_kontrola():
    assert kancelar.nacti(None) is None and kancelar.nacti("") is None
    for bad, msg in (('{"format": "neco"}', "není styl"), ("{nejson", "JSON"), ('[1]', "objekt")):
        try:
            kancelar.nacti(bad)
            raise AssertionError("měla být chyba")
        except ValueError as e:
            assert msg in str(e), e
    st = kancelar.nacti_soubor(STYL)
    assert st.hladina("ZDIVO_NOSNE")["name"] == "10 zeď tlustá"
    assert st.hladina("ZDIVO_NOSNE")["lw"] == 50 and st.hladina("ZDIVO_NOSNE")["color"] == 210
    assert st.hladina("SRAFA_CIHLA")["name"] == "12 šrafy"           # šrafy materiálů → společná hladina šraf
    assert st.hladina("DVERE")["name"] == "OTVORY_DVERE"             # DVERE null → okna, jen když se jmenují i po dveřích
    assert st.hladina("RAZITKO") is None                             # RAMEČEK se netiskne → razítko zůstane
    assert st.hladina("KONTROLA") is None                            # pomocné hladiny nikdy
    assert st.hladina("MISTNOSTI")["name"] == "30 popis"             # fallback na TEXT
    assert st.hladina("SCHODY") is None
    assert "zlá\"hladina" not in st.hladiny                           # zlé jméno vyřazeno
    k50, k100 = st.koty(50), st.koty(100)
    assert k50["name"] == "K50" and k50["dimscale"] == 50 and k50["dimblk"] == "_OBLIQUE" and k50["dimdsep"] == ","
    assert k100["name"] == "M100" and k100["dimscale"] == 100 and k100["dimtxt"] == 2.5 and k100["dimgap"] == 0.6
    assert st.pismo == {"name": "ISOCPEUR", "font": "isocpeur.ttf", "width": 1.0}
    kp = kancelar.nacti(st.kompaktni())                               # kompaktní styl (do modelu pro AutoCAD) dá totéž
    assert kp.hladina("ZDIVO_NOSNE") == st.hladina("ZDIVO_NOSNE") and kp.koty(50) == k50 and kp.pismo == st.pismo


def test_bez_stylu_beze_zmeny():
    m = _model()
    a, _ = dxfout.export(m, "x_sken.png", (100, 100))
    b, rep = dxfout.export(m, "x_sken.png", (100, 100), styl=None)
    assert "styl_kancelare" not in rep
    da, db = _doc(a), _doc(b)
    assert "ZDIVO_NOSNE" in db.layers and "KOTY" in db.dimstyles and "CZ" in db.styles
    assert sorted(L.dxf.name for L in da.layers) == sorted(L.dxf.name for L in db.layers)
    assert len(da.modelspace()) == len(db.modelspace())


def _export_styl(m, styl, name):
    text, rep = dxfout.export(m, f"{name}_sken.png", (100, 100), styl=styl)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{name}.dxf")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path, rep


def _overit_dxf(path, st, S):
    doc = ezdxf.readfile(path)
    aud = doc.audit()
    assert not aud.errors, [str(e.message) for e in aud.errors]
    msp = doc.modelspace()
    used = {e.dxf.layer for e in msp}
    plot = {L.dxf.name: bool(L.dxf.plot) for L in doc.layers}
    mapa = st.mapa(dxfout.KEEP_LAYERS | {n for n, *_ in dxfout.LAYERS}, None)
    for app, L in mapa.items():
        assert app not in used, f"entita zůstala na hladině appky {app}"
        if L["name"] in doc.layers:
            lay = doc.layers.get(L["name"])
            assert lay.dxf.color == L["color"], (L["name"], lay.dxf.color)
            if L["lw"] is not None:
                assert lay.dxf.lineweight == L["lw"]
            if L["linetype"]:
                assert lay.dxf.linetype.upper() == L["linetype"].upper()
    k = st.koty(S)
    dims = list(msp.query("DIMENSION"))
    assert dims and all(d.dxf.dimstyle == k["name"] for d in dims), {d.dxf.dimstyle for d in dims}
    ds = doc.dimstyles.get(k["name"])
    assert ds.dxf.dimscale == S and ds.dxf.dimtxt == k["dimtxt"]
    assert ds.dxf.dimblk.upper().lstrip("_") == k["dimblk"].lstrip("_")
    assert "KOTY" not in doc.dimstyles
    if st.pismo:
        assert st.pismo["name"] in doc.styles and doc.styles.get(st.pismo["name"]).dxf.font == st.pismo["font"]
        assert doc.header["$TEXTSTYLE"] == st.pismo["name"] and ds.dxf.dimtxsty == st.pismo["name"]
        texts = list(msp.query("TEXT MTEXT"))
        assert texts and all(t.dxf.style != "CZ" for t in texts)
    return {"entit": len(msp), "hladiny_pouzite": sorted(used), "koty": len(dims), "audit_chyb": len(aud.errors),
            "audit_oprav": len(aud.fixes), "plot": {n: plot[n] for n in sorted(used)}}


def _png(path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    except Exception:  # noqa: BLE001
        return None
    doc = ezdxf.readfile(path)
    fig = plt.figure(figsize=(16, 11), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ctx = RenderContext(doc)
    Frontend(ctx, MatplotlibBackend(ax)).draw_layout(doc.modelspace(), finalize=True)
    png = path[:-4] + ".png"
    fig.savefig(png, dpi=100, facecolor="white")
    plt.close(fig)
    return png


def test_dxf_se_stylem():
    st = kancelar.nacti_soubor(STYL)
    m = _model()
    S = float(m.get("scale_den") or 100)
    path, rep = _export_styl(m, st, "styl_kancelare_test")
    assert rep["errors"] == 0 and rep["styl_kancelare"]["koty"] == st.koty(S)["name"]
    info = _overit_dxf(path, st, S)
    info["png"] = _png(path)
    _state["dxf"] = info
    # jiné měřítko → jiný kótovací styl (K50 je ve stylu přímo)
    m50 = dict(m, scale_den=50)
    path50, _ = _export_styl(m50, st, "styl_kancelare_test_1-50")
    _overit_dxf(path50, st, 50.0)


def test_api_balik_a_model():
    from vykresy import api
    _model()
    styl = json.load(open(STYL, encoding="utf-8"))
    meta, blob = api.c_export_package("styltest", image="none", pack="files", styl=styl)
    f = next(x for x in meta["files"] if x["role"] == "dxf")
    doc = _doc(blob[f["offset"]:f["offset"] + f["size"]].decode("utf-8"))
    assert "10 zeď tlustá" in doc.layers and "ZDIVO_NOSNE" not in doc.layers
    assert meta["report"]["styl_kancelare"]["pismo"] == "ISOCPEUR"
    mj = next(x for x in meta["files"] if x["role"] == "model")
    model = json.loads(blob[mj["offset"]:mj["offset"] + mj["size"]].decode("utf-8"))
    assert model["styl_kancelare"]["format"] == kancelar.FORMAT
    # bez stylu model styl nenese
    meta2, blob2 = api.c_export_package("styltest", image="none", pack="files")
    mj2 = next(x for x in meta2["files"] if x["role"] == "model")
    assert "styl_kancelare" not in json.loads(blob2[mj2["offset"]:mj2["offset"] + mj2["size"]].decode("utf-8"))
    # chybný styl = česká chyba, ne pád
    try:
        api.c_export_package("styltest", image="none", pack="files", styl={"format": "jiny"})
        raise AssertionError("měla být chyba")
    except ValueError as e:
        assert "styl kanceláře" in str(e)


def test_autocad_lisp():
    from vykresy_acad import generator, kancelar_acad
    st = kancelar.nacti_soubor(STYL)
    lisp = kancelar_acad.program(st, 100.0)
    lisp.encode("ascii")
    assert "(vk:kancelar" in lisp and "\\U+0161" in lisp          # š z „12 šrafy“ jako \U+0161
    assert "zl\\U+00E1\\\"" not in lisp                             # zlé jméno vůbec nepřišlo
    gm = json.load(open(os.path.join(ROOT, "autocad", "priklady", "synteticky_model.json"), encoding="utf-8"))
    if gm:
        prog, _ = generator.program(gm, "C:/x/y.dwg", styl=st)
        assert prog.index("(vk:kancelar") < prog.index("(vk:dokonci")
        prog0, _ = generator.program(gm, "C:/x/y.dwg")
        assert "(vk:kancelar" not in prog0
        gm2 = dict(gm, styl_kancelare=st.kompaktni())                 # styl uložený v modelu (x.vk.json / model z appky)
        assert "(vk:kancelar" in generator.program(gm2, "C:/x/y.dwg")[0]


def test_drobnosti_uceni():
    """zápis 38: palce v hlavičce s kótami v mm, běžná slova ve slovníku, razítko jako rámeček / tabulka z čar"""
    import tempfile
    sys.path.insert(0, os.path.join(ROOT, "nastroje", "uceni"))
    import pravda
    import slovnik
    import styl as ustyl
    tmp = tempfile.mkdtemp(prefix="vk_drobnosti_")

    def vykres(ins, delky):
        doc = ezdxf.new("R2013", setup=True)
        doc.header["$INSUNITS"] = ins
        msp = doc.modelspace()
        x = 0.0
        for d in delky:
            msp.add_line((x, 0), (x + d, 0))
            msp.add_linear_dim(base=(x, -500 if d > 100 else -10), p1=(x, 0), p2=(x + d, 0)).render()
            x += d
        path = os.path.join(tmp, f"v{ins}_{len(delky)}_{int(delky[0])}.dxf")
        doc.saveas(path)
        return path
    a = pravda.Extractor(vykres(1, [2500, 7500, 1200, 900])).collect()
    assert a.f == 1.0 and "nesedí" in a.units_src, a.units_src            # palce v hlavičce, kóty v mm
    b = pravda.Extractor(vykres(1, [36, 48, 30])).collect()
    assert b.f == 25.4, b.units_src                                         # skutečné palce zůstanou
    c = pravda.Extractor(vykres(4, [2500, 7500])).collect()
    assert c.f == 1.0 and "nesedí" not in c.units_src
    d = pravda.Extractor(vykres(1, [2500, 7500]), units="cm").collect()
    assert d.f == 10.0                                                       # info.json má přednost
    for tok, n, want in (("ČÁRA", 2, False), ("PRO", 3, False), ("ŘEZU", 2, False), ("NA", 1, False), ("ČV", 8, True),
                         ("AKU", 8, True), ("KZS", 2, True), ("WC", 2, True), ("tl.", 9, True), ("ž.b.", 2, True), ("ST1", 9, True)):
        assert slovnik._candidate(tok, n) == want, (tok, n)
    # razítko jako tabulka z čar v papíru (bez bloku, bez hladiny razítka)
    doc = ezdxf.new("R2013")
    ps = doc.layouts.new("A3")
    x0, y0 = 255.0, 0.0
    for y in (0, 15, 40, 51, 60):
        ps.add_line((x0, y), (410, y))
    for x in (255, 360, 410):
        ps.add_line((x, 0), (x, 60))
    for i, (x, y) in enumerate(((257, 11), (257, 36), (361, 22), (361, 12), (288, 47))):
        ps.add_text(f"pole {i}", height=1.875, dxfattribs={"insert": (x, y), "style": "Standard"})
    ps.add_text("poznámka mimo razítko", height=2.5, dxfattribs={"insert": (20, 280)})
    t = ustyl._frame_title(doc)
    assert t and t["typ"] == "tabulka_z_car" and t["rozmer"] == [155.0, 60.0] and t["texty"] == 5, t
    # rámeček v hladině RAMECEK
    doc2 = ezdxf.new("R2013")
    doc2.layers.add("RAMECEK")
    ps2 = doc2.layouts.new("A3")
    ps2.add_lwpolyline([(230, 5), (415, 5), (415, 45), (230, 45)], close=True, dxfattribs={"layer": "RAMECEK"})
    for i in range(4):
        ps2.add_text(f"p{i}", height=2.5, dxfattribs={"insert": (240, 10 + 8 * i)})
    t2 = ustyl._frame_title(doc2)
    assert t2 and t2["typ"] == "ramecek" and t2["layer"] == "RAMECEK" and t2["rozmer"] == [185.0, 40.0], t2
    m = ustyl.merge([{"hladiny": [], "koty": [], "pisma": [], "bloky": [], "rozvrzeni": [], "zdroj": [str(i)], "jednotky": "mm",
                      "razitko": r} for i, r in enumerate([dict(t2), dict(t), dict(t), None])])
    assert m["razitko"]["typ"] == "tabulka_z_car" and m["razitko"]["vyskyt"] == 2      # nejčastější, ne první


def scenar_mcp():
    """MCP server se stylem bez okna (accoreconsole): nový výkres se stylem → zdi, okno, kóty, posun zdi → hladiny kanceláře"""
    import shutil
    import tempfile
    import test_autocad_mcp as T
    tmp = tempfile.mkdtemp(prefix="vk_mcp_styl_")
    styl = os.path.join(tmp, "styl_kancelare.json")
    shutil.copyfile(STYL, styl)
    env = dict(os.environ, PYTHONUTF8="1", VYKRESY_MCP_SLOZKY=tmp)
    dwg = os.path.join(tmp, "dum.dwg")
    k = T.Klient(env)
    k.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
    Z = {"zive": False}
    vysl = {}
    err, d = k.tool("novy_vykres", dwg=dwg, nazev="Test stylu", styl=styl, **Z)
    assert not err, d
    for w in T.model_domu()["zdi"]:
        err, d = k.tool("nakresli_zed", dwg=dwg, osa=w["osa"], tloustka=w["tloustka"], material="cihla", id=w["id"], **Z)
        assert not err, d
    err, d = k.tool("vloz_otvor", dwg=dwg, zed="Z1", druh="okno", od=1500, sirka=1200, popis="120/150", id="O1", **Z)
    assert not err, d
    err, d = k.tool("kotuj_retez", dwg=dwg, smer="h", body=[[0, 0], [1725, 0], [2925, 0], [6450, 0]], cara=-1000, id="K1", **Z)
    assert not err, d
    err, d = k.tool("posun_zed", dwg=dwg, id="Z2", posun=[1000, 0], **Z)
    assert not err, d
    err, d = k.tool("kontrola_kot", dwg=dwg, **Z)
    meri = {(x["kota"], x["usek"]): x["meri"] for x in d.get("koty", [])}
    assert meri.get(("K1", 3)) == 4525.0 and not d.get("problemy") and d.get("asociativnich") == d.get("kot"), d
    vysl["koty"] = f"{d.get('asociativnich')}/{d.get('kot')} asociativních, po posunu 3525 → {meri.get(('K1', 3))}"
    err, d = k.tool("seznam_hladin", dwg=dwg, **Z)
    hl = {h["nazev"] if "nazev" in h else h.get("jmeno"): h for h in d.get("hladiny", [])}
    plne = {n for n, h in hl.items() if (h.get("entit") or h.get("pocet") or 0) > 0}
    for app in ("ZDIVO_NOSNE", "KOTY", "OKNA", "SRAFA_CIHLA"):
        assert app not in plne, (app, sorted(plne))
    for kanc in ("10 zeď tlustá", "20 kóty", "OTVORY_DVERE", "12 šrafy"):
        assert kanc in plne, (kanc, sorted(plne))
    vysl["hladiny"] = sorted(plne)
    err, d = k.tool("kontrola_dwg", dwg=dwg)
    assert "Celkem nalezeno 0 chyb" in d.get("AUDIT", "") and d.get("DIMSTYLE") == "M100" and d.get("TEXTSTYLE") == "ISOCPEUR", d
    vysl["audit"] = d.get("AUDIT")
    model = json.load(open(os.path.join(tmp, "dum.vk.json"), encoding="utf-8"))
    assert model["styl_kancelare"]["format"] == kancelar.FORMAT
    # celý model najednou se stylem z modelu
    gm = os.path.join(tmp, "synt.json")
    shutil.copyfile(os.path.join(ROOT, "autocad", "priklady", "synteticky_model.json"), gm)
    err, d = k.tool("nakresli_dwg", dwg=os.path.join(tmp, "cely.dwg"), model_cesta=gm, styl=styl, **Z)
    assert not err and d["kontrola"]["DIMSTYLE"] == "M100" and "0 chyb" in d["kontrola"]["AUDIT"], d
    assert "20 kóty" in d["kontrola"]["VRSTVY"] and d["kontrola"]["KOTY"] == "(20 20)", d["kontrola"]
    vysl["nakresli_dwg"] = d["hodnoty"].get("KANCELAR")
    k.close()
    _state["mcp"] = vysl
    print("  výstupy:", tmp)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--styl", help="skutečný styl kanceláře (jen lokálně, necommitovat)")
    ap.add_argument("--autocad", action="store_true", help="navíc scénář MCP serveru v AutoCADu bez okna")
    a = ap.parse_args()
    tests = [test_nacteni_a_kontrola, test_bez_stylu_beze_zmeny, test_dxf_se_stylem, test_api_balik_a_model, test_autocad_lisp,
             test_drobnosti_uceni]
    if a.autocad:
        tests.append(scenar_mcp)
    bad = 0
    for t in tests:
        try:
            t()
            print(f"OK    {t.__name__}")
        except Exception as e:  # noqa: BLE001
            bad += 1
            import traceback
            traceback.print_exc()
            print(f"CHYBA {t.__name__}: {e}")
    if "dxf" in _state:
        d = _state["dxf"]
        print(f"DXF se stylem: {d['entit']} entit, {d['koty']} kót, audit {d['audit_chyb']} chyb / {d['audit_oprav']} oprav, PNG {d['png']}")
        print("  hladiny:", ", ".join(d["hladiny_pouzite"]))
    if "mcp" in _state:
        print("MCP se stylem:", json.dumps(_state["mcp"], ensure_ascii=False))
    if a.styl:
        st = kancelar.nacti_soubor(a.styl)
        m = _model()
        S = float(m.get("scale_den") or 100)
        path, rep = _export_styl(m, st, "styl_kancelare_skutecny")
        info = _overit_dxf(path, st, S)
        info["png"] = _png(path)
        print("skutečný styl:", json.dumps(st.souhrn(S), ensure_ascii=False))
        print(f"  DXF {path}: {info['entit']} entit, {info['koty']} kót, audit {info['audit_chyb']} chyb, PNG {info['png']}")
        print("  hladiny:", ", ".join(info["hladiny_pouzite"]))
    print("VÝSLEDEK:", "vše prošlo" if not bad else f"{bad} chyb")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
