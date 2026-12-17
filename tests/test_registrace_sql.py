"""Statická kontrola migrace registrace s platbou (zápis 43) – bez databáze.

python tests/test_registrace_sql.py

Kontroluje text supabase/migrace/20261217_04_registrace_platby.sql a navazujících souborů:
  * každá politika dat appky (projekty, skeny, cteni, vysledky, operace) i bucketu „vykresy“ vyžaduje ma_pristup()
    v USING i WITH CHECK – nejen přihlášení,
  * tabulka platby: RLS zapnutá, klient má jen SELECT (žádný insert/update/delete), politika jen na select,
  * platba_zalozit smí jen service_role; potvrzení/zrušení/seznam kontrolují je_spravce(),
  * všechny funkce security definer mají pevné search_path a odebrané právo PUBLIC,
  * trvalý přístup se stávajícím účtům dává jen při přidání sloupce (opakované spuštění ho nerozdá),
  * domluvené schéma platby (sloupce pro session „QR platba a ověření“),
  * Edge Function zalozit-platbu nebere číslo účtu odjinud než z tajemství a do repa nepatří čísla účtů.
Skutečné chování RLS v Postgresu ověřuje supabase/testy/rls_registrace.sql (spustit v SQL editoru, vše se vrátí zpět).
"""
import os
import re
import sys

KOREN = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
MIG = os.path.join(KOREN, "supabase", "migrace", "20261217_04_registrace_platby.sql")
FN = os.path.join(KOREN, "supabase", "functions", "zalozit-platbu", "index.ts")
SQLTEST = os.path.join(KOREN, "supabase", "testy", "rls_registrace.sql")

rows = []


def ok(name, cond, detail=""):
    rows.append((name, bool(cond), detail))
    print(("OK    " if cond else "CHYBA ") + name + (f" – {detail}" if detail else ""))


def bez_komentaru(s):
    return re.sub(r"--[^\n]*", "", s)


def main():
    sql = re.sub(r"[ \t]+", " ", bez_komentaru(open(MIG, encoding="utf-8").read()))
    low = sql.lower()

    # ---- politiky dat appky: smyčka přes tabulky s ma_pristup v using i with check
    m = re.search(r"foreach t in array array\[([^\]]+)\] loop(.*?)end loop", low, re.S)
    tabs = re.findall(r"'(\w+)'", m.group(1)) if m else []
    ok("RLS dat: všech 5 tabulek ve smyčce", sorted(tabs) == sorted(["projekty", "skeny", "cteni", "vysledky", "operace"]), ", ".join(tabs))
    body = m.group(2) if m else ""
    ok("RLS dat: using i with check vyžadují ma_pristup()",
       body.count("public.ma_pristup()") == 2 and "using (user_id = (select auth.uid()) and" in body and "with check (user_id = (select auth.uid()) and" in body)
    ok("RLS dat: stará politika „vlastni“ se nahrazuje (drop + create)", "drop policy if exists vlastni" in body and "create policy vlastni" in body)

    # ---- Storage
    pol = re.findall(r"create policy (vykresy_vlastni_\w+) on storage\.objects(.*?);", low, re.S)
    ok("Storage: 4 politiky (select, insert, update, delete)", len(pol) == 4, ", ".join(p[0] for p in pol))
    for name, txt in pol:
        need = 2 if "update" in name else 1
        ok(f"Storage {name}: složka = user_id a ma_pristup()", txt.count("public.ma_pristup()") == need and "(storage.foldername(name))[1] = (select auth.uid())::text" in txt)

    # ---- platby
    ok("platby: RLS zapnutá", "alter table public.platby enable row level security" in low)
    ok("platby: odebrána všechna práva anon/authenticated", "revoke all on public.platby from anon, authenticated" in low)
    grants = re.findall(r"grant ([\w, ]+) on public\.platby to ([\w, ]+);", low)
    ok("platby: klient má jen SELECT", grants == [("select", "authenticated")], str(grants))
    pp = re.findall(r"create policy (\w+) on public\.platby for (\w+)", low)
    ok("platby: jediná politika a jen pro select", pp == [("platby_vlastni", "select")], str(pp))
    for col in ["id uuid primary key", "user_id uuid not null references auth.users", "vs text not null unique",
                "castka numeric", "mena text", "stav text not null default 'ceka' check (stav in ('ceka', 'zaplaceno', 'zruseno'))",
                "vytvoreno timestamptz", "zaplaceno_at timestamptz", "zdroj_overeni text", "bankovni_id text unique"]:
        ok(f"platby: sloupec „{col.split()[0]}“ podle domluvy", col in low, col)
    ok("platby: nejvýš jedna čekající na uživatele", "on public.platby (user_id) where stav = 'ceka'" in low)
    ok("platby: user_id/vs/castka se po založení nemění (trigger)", "platba_nemenna" in low and "before update on public.platby" in low)

    # ---- funkce
    funcs = re.findall(r"create or replace function public\.(\w+)\((.*?)\)\s*(returns.*?)\$\$(.*?)\$\$;", sql, re.S | re.I)
    names = [f[0] for f in funcs]
    for f in ["ma_pristup", "je_spravce", "stav_pristupu", "platba_zalozit", "platby_cekajici", "platba_potvrdit", "platba_zrusit", "novy_uzivatel", "platby_hlidac"]:
        ok(f"funkce {f} existuje", f in names)
    for name, args, hdr, body in funcs:
        h = hdr.lower()
        if "security definer" in h:
            ok(f"{name}: security definer s pevným search_path", "set search_path = public" in h)
        ok(f"{name}: odebráno právo PUBLIC", re.search(rf"revoke all on function public\.{name}\([^)]*\) from public", low) is not None)
        if name in ("platby_cekajici", "platba_potvrdit", "platba_zrusit"):
            ok(f"{name}: kontroluje je_spravce()", "if not public.je_spravce() then raise" in body.lower())
    gz = re.findall(r"grant execute on function public\.platba_zalozit\(uuid\) to ([\w, ]+);", low)
    ok("platba_zalozit: execute jen service_role", gz == ["service_role"], str(gz))
    ok("platba_zalozit: authenticated nesmí", "revoke all on function public.platba_zalozit(uuid) from public, anon, authenticated" in low)
    ma = next((f for f in funcs if f[0] == "ma_pristup"), None)
    ok("ma_pristup(uzivatel uuid default auth.uid())", ma and re.sub(r"\s+", " ", ma[1].strip().lower()) == "uzivatel uuid default auth.uid()", ma and ma[1])
    ok("ma_pristup: cizí uživatel jen service role / správce / SQL editor", ma and "service_role" in ma[3] and "je_spravce()" in ma[3] and "authenticator" in ma[3])
    ok("ma_pristup: platnost ve dnech z nastavení", ma and "platnost_dni is null or p.zaplaceno_at + make_interval(days => n.platnost_dni) > now()" in ma[3])

    # ---- trvalý přístup jen při prvním spuštění
    m2 = re.search(r"if not exists \(select 1 from information_schema\.columns(.*?)end if;", low, re.S)
    ok("trvalý přístup stávajícím účtům jen při přidání sloupce", m2 and "add column trvaly_pristup" in m2.group(1) and "update public.profily set trvaly_pristup = true" in m2.group(1))
    ok("profily: uživatel nedostal update", not re.search(r"grant [\w, ]*update[\w, ]* on public\.profily", low))

    # ---- nastavení
    ok("nastaveni: cena 500, platnost null (jednorázově), doklad potvrzeni",
       "cena numeric(10, 2) not null default 500" in low and "platnost_dni int check" in low and "default 'potvrzeni'" in low)
    ok("nastaveni: klient jen čte", "grant select on public.nastaveni to anon, authenticated" in low and not re.search(r"grant [\w, ]*(insert|update)[\w, ]* on public\.nastaveni", low))

    # ---- Edge Function a tajemství
    ts = open(FN, encoding="utf-8").read()
    ok("zalozit-platbu: účet jen z tajemství UCET_IBAN / UCET_CISLO", 'env("UCET_IBAN")' in ts and 'env("UCET_CISLO")' in ts)
    ok("zalozit-platbu: ověřuje uživatele přes /auth/v1/user", "/auth/v1/user" in ts)
    ok("zalozit-platbu: VS z databáze (platba_zalozit), ne z požadavku", "rpc/platba_zalozit" in ts and "req.json" not in ts)

    # ---- žádná čísla účtů v repu (kromě testovacího nulového IBAN)
    hits = []
    for base in ["js", "supabase", "index.html", "NAVOD.md", os.path.join("docs", "vyvoj", "2026-12-17_43_registrace-platba.md")]:
        p = os.path.join(KOREN, base)
        files = [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs if f.endswith((".js", ".ts", ".sql", ".html", ".md"))]
        for f in files:
            if not os.path.exists(f):
                continue
            t = open(f, encoding="utf-8", errors="replace").read()
            for mm in re.finditer(r"\bCZ\d{2}(?:\s?\d{4}){5}\b", t):
                if mm.group(0).replace(" ", "") not in ("CZ3200000000000000001234",):
                    hits.append(f"{os.path.relpath(f, KOREN)}: {mm.group(0)}")
            for mm in re.finditer(r"\b\d{6,10}/\d{4}\b", t):
                hits.append(f"{os.path.relpath(f, KOREN)}: {mm.group(0)}")
    ok("v repu žádné skutečné číslo účtu / IBAN", not hits, "; ".join(hits[:5]))

    ok("SQL test RLS existuje (supabase/testy/rls_registrace.sql)", os.path.exists(SQLTEST))

    n_ok = sum(1 for r in rows if r[1])
    print(f"\nTEST MIGRACE REGISTRACE: {'VŠE PROŠLO' if n_ok == len(rows) else 'SELHALO'} {n_ok}/{len(rows)}")
    return 0 if n_ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
