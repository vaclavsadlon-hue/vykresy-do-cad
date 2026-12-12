"""MCP server „vykresy-autocad“: Claude přes něj projektuje a kreslí v AutoCADu jako projektant.

Jen standardní knihovna Pythonu (MCP přes stdio, JSON-RPC 2.0, protokol 2025-06-18) – nic se neinstaluje.
Registrace: soubor .mcp.json v kořeni projektu (Claude Code), návod pro Claude Desktop v autocad/README.md.

Skupiny nástrojů:
  znalosti     znalosti (zkušenosti z hotových výkresů, složka autocad/znalosti)
  celý výkres  popis_modelu, novy_vykres, nakresli_dwg, model_vykresu
  po krocích   nakresli_osu, nakresli_zed, vloz_otvor, kotuj_retez, napis_text, popis_mistnosti,
               srafuj_plochu, nakresli_caru, nastav_hladinu
  úpravy       posun_zed, protahni_zed, zmen_tloustku_zdi, uprav_otvor, vymen_blok, smaz_prvek
  dotazy       seznam_objektu, seznam_hladin, seznam_bloku, rozmery, kontrola_kot, kontrola_dwg
  list, tisk   rozvrzeni, tisk_pdf
  AutoCAD      autocad_stav, otevri_v_autocadu

Každý krok jde do výkresu otevřeného v běžícím AutoCADu (COM, uživatel vidí kreslení a vrátí krok
jedním Zpět), jinak bez okna přes accoreconsole (výkres se otevře, změní a uloží). Bezpečnost: soubory jen
v povolených složkách (vykresy_acad/bezpecnost.py), žádný nástroj pro libovolný příkaz, AutoLISP ani shell,
bezpečnostní nastavení AutoCADu (SECURELOAD) se nemění.
"""
from __future__ import annotations

import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from vykresy_acad import beh, bezpecnost, generator, kancelar_acad, kontrola, kresli, kroky, zive  # noqa: E402
from vykresy_acad.bezpecnost import PRIPONY_DWG, PRIPONY_MODEL, PRIPONY_PDF  # noqa: E402

PROTOCOL = "2025-06-18"
VERSION = "0.3.0"
DOC = os.path.join(os.path.dirname(HERE), "docs", "model-acad.md")
ZNALOSTI = os.path.join(HERE, "znalosti")   # zkušenosti z hotových výkresů (téma = soubor tema.md)

# ------------------------------------------------------------------ schémata
BOD = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2, "description": "[x, y] v mm, y nahoru"}
BODY = {"type": "array", "items": BOD}
DWG = {"type": "string", "description": "cesta k DWG (jen v povolených složkách, viz autocad/README.md)"}
ZIVE = {"type": "boolean", "description": "true = kreslit v běžícím AutoCADu (výkres se otevře), false = bez okna; "
                                         "výchozí: v AutoCADu, když je tam výkres otevřený, jinak bez okna"}
ID = {"type": "string", "description": "volitelné id prvku (jinak se přidělí samo, např. Z8, K3)"}
NEJISTE = {"nejiste": {"type": "boolean", "description": "nejisté čtení → značka v netisknuté hladině KONTROLA"},
           "poznamka": {"type": "string"}}
STYL = {"type": ["boolean", "string", "object"],
        "description": "styl kanceláře (zápis 40): true = styl z knihovny učení (projekty-uceni/_knihovna/styl_kancelare.json), "
                       "cesta k styl_kancelare.json, nebo false = standardní hladiny appky. Výkres pak má hladiny, kótovací styl "
                       "podle měřítka (M50 …) a písmo kanceláře; styl se uloží do x.vk.json a drží ho i další kroky."}
MATERIAL = {"type": "string", "enum": list(generator.MATERIALS), "description": "materiál (nezname = bez šrafy)"}


def _schema(props: dict, req: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": req, "additionalProperties": False}


def _krok_schema(props: dict, req: list[str]) -> dict:
    return _schema(dict({"dwg": DWG, "zive": ZIVE}, **props), ["dwg"] + req)


OTVOR_PROPS = {"zed": {"type": "string", "description": "id zdi"},
               "druh": {"type": "string", "enum": ["okno", "dvere", "dvere_dvojite", "otvor"]},
               "od": {"type": "number", "description": "mm od začátku osy zdi (osa[0]) k bližšímu ostění"},
               "sirka": {"type": "number", "description": "stavební šířka otvoru v mm"},
               "vyska": {"type": "number"}, "parapet": {"type": "number"},
               "popis": {"type": "string", "description": "popis z výkresu, např. 120/150 nebo 80/197 L"},
               "pant": {"type": "string", "enum": ["od", "do"], "description": "dveře: pant u ostění blíž začátku / konci osy"},
               "strana": {"type": "string", "enum": ["vlevo", "vpravo"], "description": "dveře: kam se křídlo otevírá (ve směru osy)"},
               "popis_strana": {"type": "string", "enum": ["vlevo", "vpravo"]}}

TOOLS = [
    # celý výkres
    {"name": "popis_modelu", "description": "Formát modelu výkresu (vykresy-acad): co obsahují zdi, otvory, kóty, místnosti … Přečti před kreslením.",
     "inputSchema": _schema({}, [])},
    {"name": "znalosti", "description": "Zkušenosti z hotových výkresů: postup, konvence půdorysu (šrafy, okna, dveře, překlady, kóty), "
     "převod vektorového PDF, známé chyby. Základ u serveru + místní složka kanceláře (VYKRESY_MCP_ZNALOSTI). Bez tématu vrátí seznam témat. Přečti před kreslením spolu s popis_modelu.",
     "inputSchema": _schema({"tema": {"type": "string", "description": "název tématu ze seznamu, např. postup nebo konvence-pudorysu"}}, [])},
    {"name": "novy_vykres", "description": "Založí nový prázdný výkres (DWG ze šablony acadiso, hladiny, styly KOTY a CZ, bloky) a jeho model x.vk.json. "
     "S zive=true ho založí v běžícím AutoCADu.",
     "inputSchema": _krok_schema({"nazev": {"type": "string"}, "meritko": {"type": "number", "description": "1:meritko, výchozí 100"},
                                  "format": {"type": "string", "enum": list(generator.SHEETS)},
                                  "druh": {"type": "string", "description": "pudorys, rez, pohled, …"},
                                  "razitko": {"type": "object", "description": "akce, vykres, datum, cislo, zdroj"}, "styl": STYL}, [])},
    {"name": "nakresli_dwg", "description": "Nakreslí celý model výkresu najednou nativními příkazy (zdi s asociativní šrafou, bloky oken a dveří, "
     "asociativní kóty, místnosti, rozvržení s výřezem) a uloží DWG a model x.vk.json. Model z appky (vykresy-model) se převede sám.",
     "inputSchema": _krok_schema({"model": {"type": "object", "description": "model výkresu (viz popis_modelu)"},
                                  "model_cesta": {"type": "string", "description": "nebo cesta k JSON s modelem"},
                                  "kontrola": {"type": "boolean", "description": "po uložení DWG zkontrolovat (výchozí ano, jen bez okna)"},
                                  "styl": STYL}, [])},
    {"name": "model_vykresu", "description": "Vrátí model výkresu (x.vk.json): všechny prvky s id, osami zdí, tloušťkami, kótami.",
     "inputSchema": _schema({"dwg": DWG}, ["dwg"])},
    # po krocích
    {"name": "nakresli_osu", "description": "Osa konstrukce: čerchovaná čára v hladině OSY a kroužek s označením (blok OSA).",
     "inputSchema": _krok_schema({"oznaceni": {"type": "string"}, "p1": BOD, "p2": BOD,
                                  "znacka": {"type": "string", "enum": ["p1", "p2", "obe", "zadna"]}, "id": ID}, ["p1", "p2"])},
    {"name": "nakresli_zed", "description": "Zeď jako osa + tloušťka. AutoCAD zdi sjednotí (nosné, příčky se napojí), vyřízne otvory, "
     "nakreslí obrysy (ZDIVO_NOSNE 0,70 / ZDIVO_PRICKY 0,35) a asociativní šrafu materiálu; kóty se znovu navážou.",
     "inputSchema": _krok_schema(dict({"osa": {"type": "array", "items": BOD, "minItems": 2, "maxItems": 2,
                                               "description": "střednice od průsečíku os po průsečík os"},
                                       "tloustka": {"type": "number"}, "material": MATERIAL,
                                       "nosna": {"type": "boolean", "description": "výchozí: tloušťka ≥ 250"},
                                       "presah": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2,
                                                  "description": "přesah za konce osy (výchozí tloušťka/2; volné čelo = 0)"},
                                       "id": ID}, **NEJISTE), ["osa", "tloustka"])},
    {"name": "vloz_otvor", "description": "Okno, dveře nebo prázdný otvor ve zdi: výřez ve zdi + blok OKNO_šířkaxtloušťka / DVERE_šířka s atributy a popis.",
     "inputSchema": _krok_schema(dict(OTVOR_PROPS, id=ID, **NEJISTE), ["zed", "od", "sirka"])},
    {"name": "kotuj_retez", "description": "Řetězec kót (DIMLINEAR + DIMCONTINUE, styl KOTY). Body leží na rozích kresby → kóty jsou asociativní "
     "a po úpravě zdi se přepočítají.",
     "inputSchema": _krok_schema(dict({"smer": {"type": "string", "enum": ["h", "v", "sikma"]}, "body": BODY,
                                       "cara": {"type": "number", "description": "poloha kótovací čáry: y (h), x (v), odsazení (sikma)"},
                                       "texty": {"type": "array", "items": {"type": ["string", "null"]},
                                                 "description": "jen když se text na papíře liší od skutečného rozměru"},
                                       "hledat": {"type": "boolean", "description": "body leží na kótovací čáře, počátky pomocných čar najít na kresbě"},
                                       "id": ID}, **NEJISTE), ["smer", "body", "cara"])},
    {"name": "napis_text", "description": "Text (výška v mm na papíře), volitelně v rámečku – značky prvků do hladiny OZNACENI.",
     "inputSchema": _krok_schema({"text": {"type": "string"}, "p": BOD, "vyska": {"type": "number"}, "rot": {"type": "number"},
                                  "vrstva": {"type": "string", "enum": list(generator.LAYERS)},
                                  "ramecek": {"type": "string", "enum": ["kruh", "obdelnik"]}, "id": ID}, ["text", "p"])},
    {"name": "popis_mistnosti", "description": "Popis místnosti: blok MISTNOST s atributy číslo, název, plocha (m²), podlaha.",
     "inputSchema": _krok_schema({"cislo": {"type": "string"}, "nazev": {"type": "string"}, "plocha": {"type": "number"},
                                  "podlaha": {"type": "string"}, "p": BOD, "id": ID}, ["p"])},
    {"name": "srafuj_plochu", "description": "Šrafa plochy mimo zdi (podlaha v řezu, základ): obrys v hladině HRANY_POHLED + asociativní šrafa materiálu.",
     "inputSchema": _krok_schema({"material": MATERIAL, "obrys": BODY, "id": ID}, ["obrys"])},
    {"name": "nakresli_caru", "description": "Čára nebo polylinie podle druhu do správné hladiny (skrytá hrana, hrana nad, izolace, schody …).",
     "inputSchema": _krok_schema({"druh": {"type": "string", "enum": list(generator.LINE_LAYER)}, "body": BODY,
                                  "uzavrena": {"type": "boolean"}, "id": ID}, ["body"])},
    {"name": "nastav_hladinu", "description": "Založí nebo změní hladinu (barva ACI, typ čáry, tloušťka v 1/100 mm, tisk, popis).",
     "inputSchema": _krok_schema({"nazev": {"type": "string"}, "barva": {"type": "integer"},
                                  "typ_cary": {"type": "string", "enum": ["Continuous"] + [n for n, _, _ in generator.LINETYPES]},
                                  "tloustka": {"type": "integer"}, "tisk": {"type": "boolean"}, "popis": {"type": "string"}}, ["nazev"])},
    # úpravy
    {"name": "posun_zed", "description": "Posune celou zeď kolmo na osu (STRETCH křížovým oknem): navazující zdi se protáhnou, okna ve zdi jdou s ní, "
     "asociativní kóty a šrafy přepočítá AutoCAD sám.",
     "inputSchema": _krok_schema({"id": {"type": "string"}, "posun": BOD}, ["id", "posun"])},
    {"name": "protahni_zed", "description": "Prodlouží (o > 0) nebo zkrátí volné čelo zdi na konci od/do (STRETCH kolem čela). Pro roh domu použij posun_zed.",
     "inputSchema": _krok_schema({"id": {"type": "string"}, "konec": {"type": "string", "enum": ["od", "do"]}, "o": {"type": "number"}},
                                 ["id", "konec", "o"])},
    {"name": "zmen_tloustku_zdi", "description": "Změní tloušťku zdi; zachovat = vnitrni (zeď roste ven), vnejsi, osa. Zdi, otvory a kóty se znovu sestaví.",
     "inputSchema": _krok_schema({"id": {"type": "string"}, "tloustka": {"type": "number"},
                                  "zachovat": {"type": "string", "enum": ["vnitrni", "vnejsi", "osa"]}}, ["id", "tloustka"])},
    {"name": "uprav_otvor", "description": "Změní otvor (šířka, poloha od, druh, popis, pant …): nový výřez a blok.",
     "inputSchema": _krok_schema(dict(OTVOR_PROPS, id={"type": "string"}), ["id"])},
    {"name": "vymen_blok", "description": "Vymění blok u vložení podle id otvoru nebo původního jména bloku (atributy zůstanou). "
     "Bloky OKNO_šířkaxtloušťka a DVERE_šířka umí server vytvořit. Mění jen vzhled, výřez ve zdi ne (na to je uprav_otvor).",
     "inputSchema": _krok_schema({"novy_blok": {"type": "string"}, "id": {"type": "string"}, "puvodni_blok": {"type": "string"}}, ["novy_blok"])},
    {"name": "smaz_prvek", "description": "Smaže prvek podle id (zeď i s jejími otvory, otvor, kóta, osa, text, místnost …).",
     "inputSchema": _krok_schema({"id": {"type": "string"}}, ["id"])},
    # dotazy
    {"name": "seznam_objektu", "description": "Prvky ve výkresu podle id (entity, hladiny, bloky, rozsah) a souhrn entit podle typu a hladiny.",
     "inputSchema": _krok_schema({}, [])},
    {"name": "seznam_hladin", "description": "Hladiny: barva, typ čáry, tloušťka, tisk, stav, počet entit, popis.",
     "inputSchema": _krok_schema({}, [])},
    {"name": "seznam_bloku", "description": "Definice bloků, počet vložení a atributy.",
     "inputSchema": _krok_schema({}, [])},
    {"name": "rozmery", "description": "Rozměry: rozsah výkresu, délky a tloušťky zdí, otvory; s id i rozsah prvku ve výkresu.",
     "inputSchema": _krok_schema({"id": {"type": "string"}}, [])},
    {"name": "kontrola_kot", "description": "Každá kóta: co měří, co ukazuje, jestli je asociativní a jestli sedí na model (po úpravě zdi ověří přepočet).",
     "inputSchema": _krok_schema({}, [])},
    {"name": "kontrola_dwg", "description": "Otevře DWG bez okna: entity podle typu a hladiny, bloky, asociativní kóty a šrafy, rozvržení, AUDIT.",
     "inputSchema": _schema({"dwg": DWG}, ["dwg"])},
    # list a tisk
    {"name": "rozvrzeni", "description": "Rozvržení listu (A4–A0) se zamčeným výřezem v měřítku modelu, nastavením tisku (DWG To PDF, monochrome.ctb) a razítkem.",
     "inputSchema": _krok_schema({"format": {"type": "string", "enum": list(generator.SHEETS)},
                                  "razitko": {"type": "object", "description": "akce, vykres, datum, cislo, zdroj"}}, [])},
    {"name": "tisk_pdf", "description": "Vytiskne rozvržení DWG do PDF podle uloženého nastavení stránky.",
     "inputSchema": _schema({"dwg": DWG, "pdf": {"type": "string"}, "rozvrzeni": {"type": "string"}}, ["dwg", "pdf"])},
    # AutoCAD
    {"name": "autocad_stav", "description": "Běží AutoCAD? Jaké výkresy má otevřené?", "inputSchema": _schema({}, [])},
    {"name": "otevri_v_autocadu", "description": "Otevře DWG v běžícím AutoCADu bez dialogu Otevřít (další kroky pak jdou tam).",
     "inputSchema": _schema({"dwg": DWG, "jen_cteni": {"type": "boolean"}}, ["dwg"])},
]
TOOL_NAMES = {t["name"] for t in TOOLS}

INSTRUCTIONS = (
    "Kreslení stavebních výkresů v AutoCADu jako projektant. Model z appky má blok popis (zdroj, styl, necteno, nejista, znalosti): přečti ho první a nedokresluj nic z necteno. "
    "Postup: znalosti (postup; konvence-pudorysu je styl, jen když ho předloha nebo popis.styl má) a popis_modelu → novy_vykres (nebo nakresli_dwg s celým modelem) → "
    "osy, zdi, otvory, kóty, místnosti → rozvrzeni → kontrola_kot / kontrola_dwg → tisk_pdf. Rozměry v mm, y nahoru, rozměry z kót. "
    "Úpravy dělej nástroji posun_zed / protahni_zed / zmen_tloustku_zdi (kóty se přepočítají) a pak ověř kontrola_kot. "
    "Prvky se odkazují id z model_vykresu nebo seznam_objektu. Soubory jen v povolených složkách.")

KROK_DRUH = {"nakresli_osu": "osa", "nakresli_zed": "zed", "vloz_otvor": "otvor", "kotuj_retez": "kota", "napis_text": "text",
             "popis_mistnosti": "mistnost", "srafuj_plochu": "srafa", "nakresli_caru": "cara"}


# ------------------------------------------------------------------ provedení
def _dwg(a, zapis=True):
    return bezpecnost.cesta(a.get("dwg") or a.get("vystup_dwg") or "", PRIPONY_DWG, zapis=zapis)


def _existujici(dwg):
    if not os.path.isfile(dwg):
        raise FileNotFoundError(f"výkres neexistuje: {dwg} (založ ho novy_vykres)")
    return dwg


def _zive(a):
    v = a.get("zive")
    return None if v is None else bool(v)


def _krok(dwg, m, telo, a, zmena=True, novy=False, info=None):
    S = float(m.get("meritko", 100))
    if zmena:
        telo = list(telo) + kancelar_acad.radky(m)      # výkres se stylem kanceláře: nové prvky taky do hladin kanceláře
    r = beh.spust(dwg, telo, S, zmena=zmena, zive_rezim=_zive(a), novy=novy)
    if zmena and r.get("ok"):
        r["model"] = kroky.uloz(dwg, m)
    if info:
        r.update(info)
    return r


def _ciste(r: dict) -> dict:
    """odpověď pro Clauda: bez syrových řádků dotazu"""
    r = dict(r)
    r.pop("radky", None)
    if not r.get("varovani"):
        r.pop("varovani", None)
    return r


def _model_arg(a):
    if isinstance(a.get("model"), dict):
        return a["model"]
    if a.get("model_cesta"):
        return generator.load_model(bezpecnost.cesta(a["model_cesta"], PRIPONY_MODEL, zapis=False))
    raise ValueError("chybí model nebo model_cesta")


def _hlavicka(text: str) -> tuple[dict, str]:
    """YAML front matter mezi --- (jen řádky klíč: hodnota) → (hlavička, text bez ní)"""
    if not text.startswith("---"):
        return {}, text
    konec = text.find("\n---", 3)
    if konec < 0:
        return {}, text
    h = {}
    for r in text[3:konec].strip().splitlines():
        if ":" in r:
            k, v = r.split(":", 1)
            h[k.strip()] = v.strip().strip('"')
    return h, text[konec + 4:].lstrip("\n")


def _verze(v: str) -> tuple:
    return tuple(int(x) for x in v.split(".") if x.isdigit())


def _slozky_znalosti() -> list[tuple[str, str]]:
    """(původ, složka): základ vedle serveru, pak místní (VYKRESY_MCP_ZNALOSTI, jinak Dokumenty\\Vykresy\\znalosti)"""
    env = os.environ.get("VYKRESY_MCP_ZNALOSTI", "")
    mistni = [s.strip() for s in env.split(";") if s.strip()] or \
        [os.path.join(os.path.expanduser("~"), "Documents", "Vykresy", "znalosti")]
    return [("zaklad", ZNALOSTI)] + [("mistni", d) for d in mistni if os.path.isdir(d)]


def _temata() -> dict:
    """téma → seznam (původ, cesta) v pořadí vrstev; jen soubory *.md přímo ve složce"""
    out: dict[str, list] = {}
    for puvod, d in _slozky_znalosti():
        for f in sorted(os.listdir(d)):
            if f.endswith(".md") and f != "README.md" and os.path.isfile(os.path.join(d, f)):
                out.setdefault(f[:-3], []).append((puvod, os.path.join(d, f)))
    return out


def _cti_tema(tema: str, soubory: list) -> dict:
    casti, hlavicky, varovani = [], [], []
    for puvod, cesta in soubory:
        with open(cesta, encoding="utf-8") as f:
            h, text = _hlavicka(f.read())
        h["puvod"] = puvod
        hlavicky.append(h)
        g = h.get("generator", "")
        if g.startswith(">=") and _verze(g[2:]) > _verze(VERSION):
            varovani.append(f"{tema} ({puvod}) platí pro generátor {g}, server je {VERSION}: některé klíče modelu nemusí znát")
        casti.append(text if puvod == "zaklad" else f"\n---\n## Místní doplněk ({os.path.basename(os.path.dirname(cesta))})\n\n{text}")
    r = {"tema": tema, "hlavicky": hlavicky, "text": "\n".join(casti)}
    if varovani:
        r["varovani"] = varovani
    return r


def _znalosti(tema):
    temata = _temata()
    if not tema:
        with open(os.path.join(ZNALOSTI, "README.md"), encoding="utf-8") as f:
            _, prehled = _hlavicka(f.read())
        seznam = []
        for t, soubory in temata.items():
            with open(soubory[0][1], encoding="utf-8") as f:
                h, _ = _hlavicka(f.read())
            seznam.append({"tema": t, "oblast": h.get("oblast", ""), "pro": h.get("pro", ""), "verze": h.get("verze", ""),
                           "puvod": [p for p, _ in soubory]})
        return {"temata": sorted(temata), "seznam": seznam, "prehled": prehled,
                "slozky": [{"puvod": p, "slozka": d} for p, d in _slozky_znalosti()]}
    tema = str(tema).strip().removesuffix(".md")
    if tema not in temata:               # jen soubory ze složek znalostí, žádné cesty
        raise ValueError(f"neznámé téma {tema!r}, témata: {', '.join(sorted(temata))}")
    return _cti_tema(tema, temata[tema])


def _resources() -> list:
    out = [{"uri": "znalosti://README", "name": "znalosti", "title": "Znalosti pro kreslení – přehled",
            "mimeType": "text/markdown"}]
    for t in sorted(_temata()):
        out.append({"uri": f"znalosti://{t}", "name": t, "title": f"Znalosti: {t}", "mimeType": "text/markdown"})
    return out


def _resource_read(uri: str) -> dict:
    if not isinstance(uri, str) or not uri.startswith("znalosti://"):
        raise ValueError(f"neznámý zdroj {uri!r}")
    t = uri[len("znalosti://"):]
    if t == "README":
        with open(os.path.join(ZNALOSTI, "README.md"), encoding="utf-8") as f:
            text = _hlavicka(f.read())[1]
    else:
        text = _znalosti(t)["text"]
    return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": text}]}


def _styl(a, m: dict, puvodni=None) -> dict:
    """styl kanceláře do modelu: parametr styl, jinak ten, který nesl model (i model z appky)"""
    if "styl" in a:
        st = kancelar_acad.z_argumentu(a["styl"], lambda p: bezpecnost.cesta(p, PRIPONY_MODEL, zapis=False))
    else:
        st = (puvodni or {}).get("styl_kancelare") or m.get("styl_kancelare")
    m.pop("styl_kancelare", None)
    if st:
        m["styl_kancelare"] = st
    return m


def call_tool(name: str, a: dict):
    if name not in TOOL_NAMES:
        raise KeyError(f"neznámý nástroj {name}")
    if name == "popis_modelu":
        with open(DOC, encoding="utf-8") as f:
            return {"popis": f.read()}
    if name == "znalosti":
        return _znalosti(a.get("tema"))
    if name == "autocad_stav":
        return zive.stav()
    if name == "otevri_v_autocadu":
        return zive.otevri(_existujici(_dwg(a, zapis=False)), bool(a.get("jen_cteni")))
    if name == "kontrola_dwg":
        return kontrola.check_dwg(_dwg(a, zapis=False))
    if name == "tisk_pdf":
        dwg = _dwg(a, zapis=False)
        pdf = bezpecnost.cesta(a["pdf"], PRIPONY_PDF)
        lo = a.get("rozvrzeni")
        if lo is not None and (not isinstance(lo, str) or len(lo) > 64 or any(c in lo for c in '"\\')):
            raise ValueError("neplatné jméno rozvržení")
        return kontrola.plot_pdf(dwg, pdf, lo)
    if name == "model_vykresu":
        return kroky.nacti(_existujici(_dwg(a, zapis=False)))

    if name == "novy_vykres":
        dwg = _dwg(a)
        if os.path.exists(dwg):
            raise FileExistsError(f"výkres už existuje: {dwg} (nepřepisuji ho)")
        fmt = a.get("format", "A3")
        if fmt not in generator.SHEETS:
            raise ValueError(f"neznámý formát {fmt}")
        raz = {k: kroky._text(v, k, 120) for k, v in (a.get("razitko") or {}).items() if k in ("akce", "vykres", "datum", "cislo", "zdroj")}
        m = kroky.prazdny(kroky._text(a.get("nazev"), "název", 120), kroky._cislo(a.get("meritko", 100), "měřítko", 1, 5000),
                          fmt, kroky._text(a.get("druh", "pudorys"), "druh", 40), raz)
        _styl(a, m)
        zr = _zive(a)
        r = beh.spust(dwg, kroky.program_novy(m) + kancelar_acad.radky(m), float(m["meritko"]), zmena=True, zive_rezim=bool(zr), novy=True)
        if r.get("ok"):
            r["model"] = kroky.uloz(dwg, m)
        r["dwg"] = dwg
        return _ciste(r)

    if name == "nakresli_dwg":
        dwg = _dwg(a)
        puvodni = _model_arg(a)
        m = _styl(a, kroky.normalizuj(puvodni), puvodni)
        if a.get("zive"):
            if os.path.exists(dwg):
                raise FileExistsError(f"výkres už existuje: {dwg} – v běžícím AutoCADu kreslím jen do nového výkresu")
            r = beh.spust(dwg, kroky.program_cely(m) + kancelar_acad.radky(m), float(m.get("meritko", 100)), zmena=True, zive_rezim=True, novy=True)
            if r.get("ok"):
                r["model"] = kroky.uloz(dwg, m)
            return _ciste(r)
        if zive.je_otevreny(dwg):
            raise PermissionError("výkres je otevřený v AutoCADu – zavři ho, nebo kresli do nového souboru")
        r = kresli.model_to_dwg(m, dwg)
        if r["ok"]:
            r["model"] = kroky.uloz(dwg, m)
            if a.get("kontrola", True):
                r["kontrola"] = kontrola.check_dwg(r["dwg"])
        return r

    # ---------------- kroky na existujícím výkresu
    dwg = _existujici(_dwg(a))
    m = kroky.nacti(dwg)

    if name in KROK_DRUH:
        key, el = kroky.prvek(m, KROK_DRUH[name], a)
        if key == "otvory" and el["zed"] not in {w["id"] for w in m["zdi"]}:
            raise KeyError(f"zeď {el['zed']} v modelu není")
        m2 = dict(m)
        m2[key] = list(m.get(key, [])) + [el]
        return _ciste(_krok(dwg, m2, kroky.program_prvek(m2, key, el["id"]), a, info={"id": el["id"]}))
    if name == "nastav_hladinu":
        telo = kroky.program_hladina(a["nazev"], a.get("barva", 7), a.get("typ_cary", "Continuous"), a.get("tloustka", -3),
                                     a.get("tisk", True), a.get("popis", ""))
        return _ciste(_krok(dwg, m, telo, a))
    if name == "posun_zed":
        telo, m2, info = kroky.posun_zdi(m, bezpecnost.ident(a["id"]), a["posun"])
        return _ciste(_krok(dwg, m2, telo, a, info=info))
    if name == "protahni_zed":
        telo, m2, info = kroky.protahni_zed(m, bezpecnost.ident(a["id"]), a["konec"], a["o"])
        return _ciste(_krok(dwg, m2, telo, a, info=info))
    if name == "zmen_tloustku_zdi":
        telo, m2, info = kroky.tloustka_zdi(m, bezpecnost.ident(a["id"]), a["tloustka"], a.get("zachovat", "vnitrni"))
        return _ciste(_krok(dwg, m2, telo, a, info=info))
    if name == "uprav_otvor":
        zm = {k: a.get(k) for k in OTVOR_PROPS}
        telo, m2 = kroky.uprav_otvor(m, bezpecnost.ident(a["id"]), zm)
        return _ciste(_krok(dwg, m2, telo, a))
    if name == "vymen_blok":
        telo = kroky.program_vymena_bloku(m, a["novy_blok"], a.get("id"), a.get("puvodni_blok"))
        return _ciste(_krok(dwg, m, telo, a))
    if name == "smaz_prvek":
        telo, m2, smazano = kroky.smaz(m, bezpecnost.ident(a["id"]))
        return _ciste(_krok(dwg, m2, telo, a, info={"smazano": smazano}))
    if name == "rozvrzeni":
        m2 = dict(m)
        fmt = a.get("format") or (m.get("list") or {}).get("format", "A3")
        if fmt not in generator.SHEETS:
            raise ValueError(f"neznámý formát {fmt}")
        m2["list"] = dict(m.get("list") or {}, format=fmt)
        if a.get("razitko"):
            m2["razitko"] = dict(m.get("razitko") or {}, **{k: kroky._text(v, k, 120) for k, v in a["razitko"].items()
                                                              if k in ("akce", "vykres", "datum", "cislo", "zdroj")})
        return _ciste(_krok(dwg, m2, kroky.program_rozvrzeni(m2), a))

    # dotazy (výkres se nemění)
    if name == "seznam_objektu":
        r = _krok(dwg, m, ["(vk:dotaz-objekty)"], a, zmena=False)
        r.update(kroky.objekty(r.get("radky", {}).get("OBJ", [])))
        return _ciste(r)
    if name == "seznam_hladin":
        r = _krok(dwg, m, ["(vk:dotaz-hladiny)"], a, zmena=False)
        r["hladiny"] = kroky.hladiny(r.get("radky", {}).get("HLADINA", []))
        return _ciste(r)
    if name == "seznam_bloku":
        r = _krok(dwg, m, ["(vk:dotaz-bloky)"], a, zmena=False)
        r["bloky"] = kroky.bloky(r.get("radky", {}).get("BLOK", []))
        return _ciste(r)
    if name == "kontrola_kot":
        r = _krok(dwg, m, ["(vk:dotaz-koty)"], a, zmena=False)
        r.update(kroky.kontrola_kot(m, r.get("radky", {}).get("KOTA", [])))
        return _ciste(r)
    if name == "rozmery":
        ident = bezpecnost.ident(a["id"]) if a.get("id") else None
        r = _krok(dwg, m, ["(vk:dotaz-rozsah)"] + (["(vk:dotaz-objekty)"] if ident else []), a, zmena=False)
        r.update(kroky.rozmery(m, r["hodnoty"].get("ROZSAH"), kroky.objekty(r.get("radky", {}).get("OBJ", [])), ident))
        return _ciste(r)
    raise KeyError(f"nástroj {name} není dokončený")


def handle(msg: dict):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}},
                "serverInfo": {"name": "vykresy-autocad", "version": VERSION},
                "instructions": INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "resources/list":
        return {"resources": _resources()}
    if method == "resources/read":
        return _resource_read(params.get("uri"))     # neznámý zdroj → ValueError → chyba -32603
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        try:
            res = call_tool(name, args)
            err = isinstance(res, dict) and res.get("ok") is False
            return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}], "isError": bool(err)}
        except Exception as e:  # noqa: BLE001 – chyba nástroje se vrací Claudovi, server běží dál
            sys.stderr.write(traceback.format_exc())
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if mid is None:
        return None          # notifikace (notifications/initialized …)
    raise LookupError(method)


def main():
    stdin = sys.stdin.buffer
    out = sys.stdout.buffer
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw.decode("utf-8"))
        except ValueError:
            out.write(b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"parse error"}}\n')
            out.flush()
            continue
        if not isinstance(msg, dict):
            continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is None:
                continue
            reply = {"jsonrpc": "2.0", "id": mid, "result": res}
        except LookupError as e:
            reply = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"neznámá metoda {e}"}}
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(traceback.format_exc())
            reply = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
        out.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
        out.flush()


if __name__ == "__main__":
    main()
