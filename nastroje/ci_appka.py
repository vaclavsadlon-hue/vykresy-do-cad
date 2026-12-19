"""
Testy appky v headless prohlížeči (CI i lokálně) – BEZ API Claude a bez ostrého Supabase.

python tests/make_synthetic.py        (test spolehlivosti potřebuje tests/data/foto.jpg)
python nastroje/ci_appka.py           všechny testy
python nastroje/ci_appka.py uspora    jen vybrané (spolehlivost, historie, odolnost, uspora, balik_cc, registrace, platba_qr, overeni_platby, mcp_soubor, sken_stazeni, dve_zarizeni)
python nastroje/ci_appka.py --jen-server    jen statický server (testy pak pustit ručně v prohlížeči)

Potřebuje:  pip install playwright==1.55.0  &&  python -m playwright install chromium

Spustí si vlastní statický server nad kořenem projektu. Každý test běží v čistém kontextu prohlížeče
(prázdné IndexedDB i localStorage). Pyodide a knihovny z CDN se ukládají do --cache, aby je CI
nestahovalo pokaždé znovu. Výsledky, konzole a snímky stránek jdou do --out.
Návratový kód 0 = všechny testy prošly.
"""
import argparse
import functools
import hashlib
import json
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CDN_HOSTS = ("cdn.jsdelivr.net", "cdnjs.cloudflare.com", "pypi.org", "files.pythonhosted.org")

# název → (stránka, skript vložený po načtení, výraz „hotovo“, výraz s výsledkem, limit v sekundách)
TESTS = {
    "spolehlivost": ("index.html?cloud=fake", "nastroje/test_spolehlivost.js",
                     "() => window.TEST_SPOL && window.TEST_SPOL.running === false", "() => window.TEST_SPOL", 1200),
    "historie": ("nastroje/test_historie.html", None,
                 "() => !!window.TEST_VYSLEDEK", "() => window.TEST_VYSLEDEK", 600),
    "odolnost": ("nastroje/test_odolnost.html", None,
                 "() => !!window.TEST_VYSLEDEK", "() => window.TEST_VYSLEDEK", 600),
    "uspora": ("nastroje/test_uspora.html", None,
               "() => !!window.TEST_VYSLEDEK", "() => window.TEST_VYSLEDEK", 600),
    # zápis 42: balík pro Claude Code (stažení, shoda se zadáním appky, sloučení JS = Python, import cteni.json)
    "balik_cc": ("index.html?cloud=fake", "nastroje/test_balik_cc.js",
                 "() => window.TEST_BALIK_CC && window.TEST_BALIK_CC.running === false", "() => window.TEST_BALIK_CC", 900),
    # zápis 43: registrace s platbou, zámek (UI i RLS falešného backendu), automatické odemčení, správce
    "registrace": ("index.html?cloud=fake&fakedb=registrace", "nastroje/test_registrace.js",
                   "() => window.TEST_REGISTRACE && window.TEST_REGISTRACE.running === false", "() => window.TEST_REGISTRACE", 300),
    # zápis 44: QR platba (SPAYD) – obrázky QR se navíc dekódují přes OpenCV zpět (nastroje/dekoduj_qr.py)
    "platba_qr": ("nastroje/test_platba_qr.html", None,
                  "() => !!window.TEST_VYSLEDEK", "() => window.TEST_VYSLEDEK", 120),
    # zápis 44: párování příchozích plateb (Edge Function overeni-platby) na simulovaných výpisech
    "overeni_platby": ("nastroje/test_overeni_platby.html", None,
                       "() => !!window.TEST_VYSLEDEK", "() => window.TEST_VYSLEDEK", 120),
    # zápis 45: instalační soubor MCP – obecná / plná verze ze soukromého bucketu (zástupné ma_pristup)
    "mcp_soubor": ("index.html?cloud=fake", "nastroje/test_mcp_soubor.js",
                   "() => window.TEST_MCP_SOUBOR && window.TEST_MCP_SOUBOR.running === false", "() => window.TEST_MCP_SOUBOR", 300),
    # zápis 46: stažení skenu hned po naskenování bez čtení (PDF 1:1, PNG s DPI, sdílení, velký list)
    "sken_stazeni": ("index.html?cloud=fake", "nastroje/test_sken_stazeni.js",
                     "() => window.TEST_SKEN && window.TEST_SKEN.running === false", "() => window.TEST_SKEN", 600),
    # zápis 47: dvě zařízení jednoho účtu – A naskenuje (offline, utržené nahrání), B otevře, přečte a exportuje
    "dve_zarizeni": ("index.html?cloud=fake&fakedb=dvezarizeni", "nastroje/test_dve_zarizeni.js",
                     "() => window.TEST_DVE_ZARIZENI && window.TEST_DVE_ZARIZENI.running === false", "() => window.TEST_DVE_ZARIZENI", 600),
}


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"    # drží spojení; s výchozím HTTP/1.0 prohlížeč u větších skriptů hlásil reset
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
                      ".wasm": "application/wasm", ".py": "text/x-python",
                      ".webmanifest": "application/manifest+json"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 128     # výchozí fronta 5 nestačí na souběžné načtení skriptů (reset spojení)


def make_server(port):
    return Server(("127.0.0.1", port), functools.partial(Handler, directory=ROOT))


def start_server(port):
    server = make_server(port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def cdn_route(cache_dir):
    """Odpovědi z CDN ukládá na disk. Když uložení nebo stažení selže, nechá požadavek projít do sítě."""
    def handle(route):
        req = route.request
        if req.method != "GET":
            return route.continue_()
        key = os.path.join(cache_dir, hashlib.sha256(req.url.encode()).hexdigest())
        try:
            if os.path.exists(key + ".json"):
                with open(key + ".json", encoding="utf-8") as f:
                    meta = json.load(f)
                return route.fulfill(status=200, headers=meta["headers"], path=key + ".bin")
            resp = route.fetch()
            if resp.status != 200:
                return route.fulfill(response=resp)
            body = resp.body()
            # tělo je už rozbalené – hlavičky o kompresi a délce by neseděly
            headers = {k: v for k, v in resp.headers.items()
                       if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
            with open(key + ".bin", "wb") as f:
                f.write(body)
            with open(key + ".json", "w", encoding="utf-8") as f:
                json.dump({"url": req.url, "headers": headers}, f)
            return route.fulfill(status=200, headers=headers, body=body)
        except Exception as e:  # noqa: BLE001 – cache je jen zrychlení
            print(f"  (cache CDN: {urlsplit(req.url).path}: {e})", flush=True)
            return route.continue_()
    return handle


def failures(result):
    """Seznam neúspěšných kontrol z TEST_SPOL (rows) i TEST_VYSLEDEK (fails)."""
    if result.get("fails"):
        return [str(f) for f in result["fails"]]
    return [f"{r[0]} – {r[2]}" for r in result.get("rows", []) if isinstance(r, list) and len(r) > 2 and not r[1]]


def run_test(browser, base, name, args):
    page_url, script, done, get, limit = TESTS[name]
    context = browser.new_context(viewport={"width": 390, "height": 844}, locale="cs-CZ", service_workers="block")
    if args.cache_cdn:   # vypnuto: v CI (run 48970013866) cache přes route rozbila importScripts pyodide.js ve workeru
        context.route(lambda url: urlsplit(url).hostname in CDN_HOSTS, cdn_route(args.cache))
    page = context.new_page()
    log = []
    page.on("console", lambda m: log.append(f"[{m.type}] {m.text}"))
    page.on("pageerror", lambda e: log.append(f"[pageerror] {e}"))
    started = time.time()
    result, error = None, None
    try:
        page.goto(base + page_url, wait_until="load", timeout=120_000)
        if script:
            page.wait_for_function("() => typeof App !== 'undefined' && !!App._debug && typeof PY !== 'undefined'", timeout=120_000)
            page.wait_for_timeout(2000)      # doběhnutí startu appky (úložiště, přihlášení)
            page.add_script_tag(url=base + script)
        page.wait_for_function(done, timeout=limit * 1000, polling=500)
        result = page.evaluate(get)
    except Exception as e:  # noqa: BLE001
        error = str(e)
        try:                                 # rozpracované řádky, ať je vidět, kde to uvázlo
            result = page.evaluate(get)
        except Exception:  # noqa: BLE001
            pass
    try:
        page.screenshot(path=os.path.join(args.out, name + ".png"), full_page=True)
    except Exception:  # noqa: BLE001
        pass
    context.close()
    with open(os.path.join(args.out, name + ".log"), "w", encoding="utf-8") as f:
        f.write("\n".join(log))
    with open(os.path.join(args.out, name + ".json"), "w", encoding="utf-8") as f:
        json.dump({"error": error, "result": result}, f, ensure_ascii=False, indent=1)

    if result and result.get("qr"):          # QR obrázky z testu přečíst zpět čtečkou (OpenCV)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dekoduj_qr import over
        chyby_qr = over(result["qr"])
        result["qr_dekodovano"] = len(result["qr"]) - len({c.split(" ")[1] for c in chyby_qr})
        if chyby_qr:
            result["pass"] = False
            result["fails"] = list(result.get("fails") or []) + chyby_qr
        for q in result["qr"]:
            q.pop("png", None)               # do JSON s výsledky obrázky nepatří (jsou v .png snímku stránky)
        with open(os.path.join(args.out, name + ".json"), "w", encoding="utf-8") as f:
            json.dump({"error": error, "result": result}, f, ensure_ascii=False, indent=1)

    passed = error is None and bool(result and result.get("pass"))
    rows = len((result or {}).get("rows") or [])
    print(f"{'OK  ' if passed else 'CHYBA'} {name}  ({time.time() - started:.0f} s, řádků {rows})", flush=True)
    if not passed:
        if error:
            print("   ", error.splitlines()[0])
        if result:
            for line in failures(result)[:30]:
                print("    -", line[:300])
            if result.get("crash"):
                print(result["crash"])
        for line in log[-25:]:
            print("    |", line[:300])
    return passed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tests", nargs="*", help="výchozí: " + " ".join(TESTS))
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--cache", default=os.path.join(ROOT, "tests", "data", "cdn-cache"))
    ap.add_argument("--out", default=os.path.join(ROOT, "tests", "data", "out", "appka"))
    ap.add_argument("--channel", default=None, help="např. msedge nebo chrome – nainstalovaný prohlížeč místo Chromia")
    ap.add_argument("--cache-cdn", action="store_true", help="zkusit ukládat CDN do --cache (pokusné, ve workeru dělalo chyby)")
    ap.add_argument("--jen-server", action="store_true", help="jen spustit statický server (ruční testy v prohlížeči)")
    args = ap.parse_args()
    if args.jen_server:
        print(f"http://localhost:{args.port}/  (Ctrl+C ukončí)", flush=True)
        make_server(args.port).serve_forever()
    names = args.tests or list(TESTS)
    unknown = [n for n in names if n not in TESTS]
    if unknown:
        ap.error("neznámý test: " + ", ".join(unknown))
    if {"spolehlivost", "sken_stazeni", "balik_cc"} & set(names) and not os.path.exists(os.path.join(ROOT, "tests", "data", "foto.jpg")):
        sys.exit("Chybí tests/data/foto.jpg – spusťte python tests/make_synthetic.py")
    os.makedirs(args.cache, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)

    from playwright.sync_api import sync_playwright

    server = start_server(args.port)
    base = f"http://localhost:{args.port}/"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel=args.channel)
            results = [run_test(browser, base, n, args) for n in names]
            browser.close()
    finally:
        server.shutdown()
    print(f"PASS {sum(results)}/{len(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
