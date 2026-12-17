"""Nahraje plnou verzi instalačního souboru MCP (se stylem kanceláře) do soukromého bucketu Supabase (zápis 45).

  $env:SUPABASE_SERVICE_KEY = "<service / secret klíč ze Supabase>"     # jen v tomto okně PowerShellu
  python nastroje/nahraj_mcp_soubor.py "C:\\cesta\\NASTAVENI_AUTOCAD_MCP.md"
  python nastroje/nahraj_mcp_soubor.py SOUBOR --zkouska    # jen zkontroluje soubor, nic nenahraje
  Remove-Item Env:SUPABASE_SERVICE_KEY                       # po nahrání klíč z okna smazat

Co dělá:
  1. zkontroluje soubor (UTF-8, je to instalační soubor MCP, NENÍ to obecná verze z repa, má styl kanceláře),
  2. založí soukromý bucket `soukrome`, když chybí (jinak ho nechá),
  3. nahraje soubor jako `soukrome/NASTAVENI_AUTOCAD_MCP.md` (přepíše starší verzi),
  4. ověří: vytvoří podepsaný odkaz na 60 s, stáhne ho a porovná bajty.

Klíč se čte JEN z proměnné prostředí SUPABASE_SERVICE_KEY. Nikam se neukládá, nevypisuje a neposílá jinam
než na adresu projektu Supabase z js/config.js (nebo --url). Service klíč obchází RLS – nikdy ho nedávejte
do appky, do repa ani do souboru.
Politika čtení bucketu (jen účty s přístupem) je v supabase/migrace/20261217_09_soukrome_mcp_soubor.sql.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

KOREN = Path(__file__).resolve().parent.parent
BUCKET = "soukrome"
CIL = "NASTAVENI_AUTOCAD_MCP.md"
OBECNA = KOREN / "autocad" / "NASTAVENI_AUTOCAD_MCP_obecne.md"


def url_z_configu() -> str:
    t = (KOREN / "js" / "config.js").read_text(encoding="utf-8")
    m = re.search(r"url:\s*'([^']+)'", t)
    if not m:
        sys.exit("V js/config.js chybí url projektu Supabase – zadejte --url.")
    return m.group(1).rstrip("/")


def zkontroluj(data: bytes) -> list[str]:
    """Vrátí seznam problémů (prázdný = v pořádku)."""
    try:
        t = data.decode("utf-8")
    except UnicodeDecodeError:
        return ["soubor není v UTF-8"]
    chyby = []
    if "vykresy-autocad" not in t or "### Krok 6" not in t:
        chyby.append("nevypadá jako instalační soubor MCP (chybí „vykresy-autocad“ nebo „### Krok 6“)")
    if OBECNA.is_file() and data == OBECNA.read_bytes():
        chyby.append("to je obecná verze z repa – ta se nahrávat nemá, je veřejná")
    if '"format":"vykresy-styl-kancelare"' not in t.replace(" ", ""):
        chyby.append("v souboru není styl kanceláře (blok styl_kancelare.json) – plná verze ho má mít")
    if len(data) > 5 * 1024 * 1024:
        chyby.append("soubor je větší než 5 MB (limit bucketu)")
    return chyby


def pozadavek(metoda: str, url: str, klic: str, data: bytes | None = None, typ: str = "application/json",
              hlavicky: dict | None = None) -> tuple[int, bytes]:
    h = {"apikey": klic, "Authorization": "Bearer " + klic}
    if data is not None:
        h["Content-Type"] = typ
    h.update(hlavicky or {})
    req = urllib.request.Request(url, data=data, method=metoda, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def zprava(telo: bytes) -> str:
    try:
        j = json.loads(telo)
        return str(j.get("message") or j.get("error") or j)
    except ValueError:
        return telo[:200].decode("utf-8", "replace")


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):      # konzole Windows (cp1250) neumí → a uvozovky „“
        try:
            s.reconfigure(errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("soubor", help="plná verze NASTAVENI_AUTOCAD_MCP.md (se stylem kanceláře)")
    ap.add_argument("--url", help="adresa projektu Supabase (jinak z js/config.js)")
    ap.add_argument("--zkouska", action="store_true", help="jen zkontrolovat soubor, nic nenahrávat")
    a = ap.parse_args(argv)

    p = Path(a.soubor)
    if not p.is_file():
        print(f"Soubor {p} neexistuje.")
        return 2
    data = p.read_bytes()
    chyby = zkontroluj(data)
    if chyby:
        print("Soubor nejde nahrát:\n  - " + "\n  - ".join(chyby))
        return 2
    print(f"Soubor v pořádku: {p.name}, {len(data)} B.")
    if a.zkouska:
        print("Zkouška: nic se nenahrálo.")
        return 0

    klic = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    if not klic:
        print("Chybí proměnná prostředí SUPABASE_SERVICE_KEY (service / secret klíč ze Supabase → Project Settings → API Keys).\n"
              "Nastavte ji jen v tomto okně: $env:SUPABASE_SERVICE_KEY = \"...\"")
        return 2
    if klic.startswith("sb_publishable_"):
        print("To je veřejný (publishable) klíč – na nahrání do soukromého bucketu je potřeba service / secret klíč.")
        return 2
    base = (a.url or url_z_configu()).rstrip("/")
    print(f"Projekt: {base}")

    # 1. bucket (soukromý); když už existuje, Supabase vrátí 400/409 „already exists“ – to je v pořádku
    st, telo = pozadavek("POST", f"{base}/storage/v1/bucket", klic,
                         json.dumps({"id": BUCKET, "name": BUCKET, "public": False, "file_size_limit": 5242880}).encode())
    if st in (200, 201):
        print(f"Bucket {BUCKET} založený (soukromý).")
    elif "exist" in zprava(telo).lower() or st == 409:
        st2, t2 = pozadavek("GET", f"{base}/storage/v1/bucket/{BUCKET}", klic)
        if st2 == 200 and json.loads(t2).get("public"):
            print(f"POZOR: bucket {BUCKET} je VEŘEJNÝ. Nic jsem nenahrál. Přepněte ho v Supabase na soukromý "
                  "(nebo spusťte migraci 20261217_09_soukrome_mcp_soubor.sql) a zkuste to znovu.")
            return 3
        print(f"Bucket {BUCKET} už existuje (soukromý).")
    else:
        print(f"Bucket nejde založit ({st}): {zprava(telo)}")
        return 3

    # 2. nahrání (přepíše starší verzi)
    st, telo = pozadavek("POST", f"{base}/storage/v1/object/{BUCKET}/{CIL}", klic, data,
                         typ="text/markdown; charset=utf-8", hlavicky={"x-upsert": "true", "cache-control": "no-cache"})
    if st not in (200, 201):
        print(f"Nahrání selhalo ({st}): {zprava(telo)}")
        return 3
    print(f"Nahráno: {BUCKET}/{CIL}")

    # 3. ověření přes podepsaný odkaz (stejná cesta, jakou použije appka)
    st, telo = pozadavek("POST", f"{base}/storage/v1/object/sign/{BUCKET}/{CIL}", klic, json.dumps({"expiresIn": 60}).encode())
    if st != 200:
        print(f"Podepsaný odkaz nejde vytvořit ({st}): {zprava(telo)}")
        return 3
    odkaz = json.loads(telo).get("signedURL") or json.loads(telo).get("signedUrl")
    with urllib.request.urlopen(base + "/storage/v1" + odkaz, timeout=60) as r:
        zpet = r.read()
    if zpet != data:
        print(f"Ověření selhalo: stažený soubor ({len(zpet)} B) se liší od nahraného.")
        return 3
    print(f"Ověřeno: podepsaný odkaz vrací stejný soubor ({len(zpet)} B).\n"
          "Čtení mají jen účty s přístupem (politika soukrome_cteni_s_pristupem, funkce ma_pristup).\n"
          "Klíč teď smažte z okna: Remove-Item Env:SUPABASE_SERVICE_KEY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
