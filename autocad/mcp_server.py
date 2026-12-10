"""MCP server „vykresy-autocad“: Claude přes něj nechá AutoCAD nakreslit model výkresu a uložit DWG.

Jen standardní knihovna Pythonu (MCP přes stdio, JSON-RPC 2.0) – nic se neinstaluje.

Registrace v Claude Code (jednou, v PowerShellu):
    claude mcp add vykresy-autocad -- python "C:\\...\\autocad\\mcp_server.py"

Nástroje:
    nakresli_dwg       model → DWG bez okna (accoreconsole), vrátí souhrn a kontrolu
    kontrola_dwg       z čeho se DWG skládá (hladiny, bloky, asociativní kóty a šrafy, AUDIT)
    tisk_pdf           vytiskne rozvržení DWG do PDF (náhled tisku)
    autocad_stav       běží AutoCAD? jaké výkresy má otevřené
    otevri_v_autocadu  otevře DWG v běžícím AutoCADu (bez dialogu)
    nakresli_zive      nakreslí model v novém výkresu běžícího AutoCADu „na očích“
    popis_modelu       formát modelu výkresu (docs/model-vykresu.md)
    prikaz_autocadu    pošle příkaz do aktivního výkresu – jen když je nastaveno VYKRESY_MCP_PRIKAZY=1
"""
from __future__ import annotations

import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from vykresy_acad import generator, kontrola, kresli, zive  # noqa: E402

PROTOCOL = "2025-06-18"
DOC = os.path.join(os.path.dirname(HERE), "docs", "model-vykresu.md")

MODEL_ARGS = {
    "model": {"type": "object", "description": "model výkresu (formát vykresy-model, viz popis_modelu)"},
    "model_cesta": {"type": "string", "description": "nebo cesta k JSON souboru s modelem"},
}

TOOLS = [
    {"name": "nakresli_dwg", "description": "Nakreslí model výkresu v AutoCADu bez okna (accoreconsole) nativními příkazy "
     "(zdi jako polylinie s asociativní šrafou, bloky oken a dveří, asociativní kóty, rozvržení s výřezem) a uloží DWG.",
     "inputSchema": {"type": "object", "properties": dict(MODEL_ARGS, vystup_dwg={"type": "string", "description": "cesta k výslednému DWG"},
                                                          kontrola={"type": "boolean", "description": "po uložení zkontrolovat DWG (výchozí ano)"}),
                     "required": ["vystup_dwg"]}},
    {"name": "kontrola_dwg", "description": "Otevře DWG bez okna a vypíše entity podle typu a hladiny, bloky, asociativní kóty a šrafy, rozvržení, výsledek AUDIT.",
     "inputSchema": {"type": "object", "properties": {"dwg": {"type": "string"}}, "required": ["dwg"]}},
    {"name": "tisk_pdf", "description": "Vytiskne rozvržení DWG do PDF podle uloženého nastavení stránky (DWG To PDF, monochrome.ctb).",
     "inputSchema": {"type": "object", "properties": {"dwg": {"type": "string"}, "pdf": {"type": "string"},
                                                     "rozvrzeni": {"type": "string"}}, "required": ["dwg", "pdf"]}},
    {"name": "autocad_stav", "description": "Zjistí, jestli běží AutoCAD a jaké výkresy má otevřené.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "otevri_v_autocadu", "description": "Otevře DWG v běžícím AutoCADu (bez dialogu Otevřít).",
     "inputSchema": {"type": "object", "properties": {"dwg": {"type": "string"}, "jen_cteni": {"type": "boolean"}}, "required": ["dwg"]}},
    {"name": "nakresli_zive", "description": "Založí nový výkres v běžícím AutoCADu a nechá v něm model nakreslit před očima uživatele; volitelně uloží DWG.",
     "inputSchema": {"type": "object", "properties": dict(MODEL_ARGS, vystup_dwg={"type": "string"})}},
    {"name": "popis_modelu", "description": "Vrátí popis formátu modelu výkresu (JSON) – co musí model obsahovat.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "prikaz_autocadu", "description": "Pošle příkaz nebo výraz AutoLISPu do aktivního výkresu běžícího AutoCADu. "
     "Vypnuto, dokud uživatel nenastaví proměnnou prostředí VYKRESY_MCP_PRIKAZY=1.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
]


def _model(args):
    if isinstance(args.get("model"), dict):
        return args["model"]
    if args.get("model_cesta"):
        return generator.load_model(args["model_cesta"])
    raise ValueError("chybí model nebo model_cesta")


def call_tool(name: str, a: dict):
    if name == "nakresli_dwg":
        r = kresli.model_to_dwg(_model(a), a["vystup_dwg"])
        if r["ok"] and a.get("kontrola", True):
            r["kontrola"] = kontrola.check_dwg(r["dwg"])
        return r
    if name == "kontrola_dwg":
        return kontrola.check_dwg(a["dwg"])
    if name == "tisk_pdf":
        return kontrola.plot_pdf(a["dwg"], a["pdf"], a.get("rozvrzeni"))
    if name == "autocad_stav":
        return zive.stav()
    if name == "otevri_v_autocadu":
        return zive.otevri(a["dwg"], bool(a.get("jen_cteni")))
    if name == "nakresli_zive":
        return zive.nakresli_zive(_model(a), a.get("vystup_dwg"))
    if name == "popis_modelu":
        with open(DOC, encoding="utf-8") as f:
            return {"popis": f.read()}
    if name == "prikaz_autocadu":
        if os.environ.get("VYKRESY_MCP_PRIKAZY") != "1":
            return {"ok": False, "chyba": "Volné příkazy jsou vypnuté. Uživatel je může povolit proměnnou VYKRESY_MCP_PRIKAZY=1."}
        return zive.posli_prikaz(a["text"])
    raise KeyError(f"neznámý nástroj {name}")


def handle(msg: dict):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", PROTOCOL) if params.get("protocolVersion") else PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "vykresy-autocad", "version": "0.1.0"},
                "instructions": "Kreslení čistě překresleného stavebního výkresu v AutoCADu. Nejdřív popis_modelu, pak nakresli_dwg; "
                                "výsledek ověř kontrola_dwg a tisk_pdf."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        try:
            res = call_tool(name, args)
            err = isinstance(res, dict) and res.get("ok") is False
            return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}], "isError": bool(err)}
        except Exception as e:  # noqa: BLE001 – chyba nástroje se vrací Claudovi, server běží dál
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
