"""Statická kontrola migrace registrace s platbou (zápis 43) – bez databáze.

python tests/test_registrace_sql.py

Kontroluje text supabase/migrace/20261217_04_registrace_platby.sql a navazujících souborů:
  * každá politika dat appky (projekty, skeny, cteni, vysledky, operace) i bucketu „vykresy“ vyžaduje ma_pristup()
    v USING i WITH CHECK – nejen přihlášení,
  * tabulka platby: RLS zapnutá, klient má jen SELECT (žádný insert/update/delete), politika jen na select,
  * platba_zalozit smí jen service_role; potvrzení/zrušení/seznam kontrolují je_spravce(),
  * všechny funkce security definer mají pevné search_path a odebrané právo PUBLIC,
  * přístup zdarma (trvaly_pristup) dostane jen účet terkymamka, a to PŘED zapnutím zámku, v jedné transakci s pojistkou,
  * doklady: řada čísel bez mezer, údaje prodávajícího jen v tabulce bez práv klienta, vystavení triggerem,
    neplátce DPH jako výchozí, platby_kontrola pro session „QR platba a ověření“,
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
FN2 = os.path.join(KOREN, "supabase", "functions", "poslat-doklad", "index.ts")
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
    for f in ["ma_pristup", "je_spravce", "stav_pristupu", "platba_zalozit", "platby_cekajici", "platba_potvrdit", "platba_zrusit", "novy_uzivatel", "platby_hlidac",
              "vystavit_doklad", "platby_po_zaplaceni", "vystavit_chybejici_doklady", "nastav_fakturacni_udaje", "platby_ke_kontrole", "kontrola_vyresit"]:
        ok(f"funkce {f} existuje", f in names)
    for name, args, hdr, body in funcs:
        h = hdr.lower()
        if "security definer" in h:
            ok(f"{name}: security definer s pevným search_path", "set search_path = public" in h)
        ok(f"{name}: odebráno právo PUBLIC", re.search(rf"revoke all on function public\.{name}\([^)]*\) from public", low) is not None)
        if name in ("platby_cekajici", "platba_potvrdit", "platba_zrusit", "platby_ke_kontrole", "kontrola_vyresit"):
            ok(f"{name}: kontroluje je_spravce()", "if not public.je_spravce() then raise" in body.lower())
    gz = re.findall(r"grant execute on function public\.platba_zalozit\(uuid\) to ([\w, ]+);", low)
    ok("platba_zalozit: execute jen service_role", gz == ["service_role"], str(gz))
    ok("platba_zalozit: authenticated nesmí", "revoke all on function public.platba_zalozit(uuid) from public, anon, authenticated" in low)
    ma = next((f for f in funcs if f[0] == "ma_pristup"), None)
    ok("ma_pristup(uzivatel uuid default auth.uid())", ma and re.sub(r"\s+", " ", ma[1].strip().lower()) == "uzivatel uuid default auth.uid()", ma and ma[1])
    ok("ma_pristup: cizí uživatel jen service role / správce / SQL editor", ma and "service_role" in ma[3] and "je_spravce()" in ma[3] and "authenticator" in ma[3])
    ok("ma_pristup: platnost ve dnech z nastavení", ma and "platnost_dni is null or p.zaplaceno_at + make_interval(days => n.platnost_dni) > now()" in ma[3])

    # ---- přístup zdarma jen pro terkymamka, před zámkem, v jedné transakci
    ok("migrace v jedné transakci (begin … commit)", re.match(r"\s*begin;", low[low.find("begin;") - 1:]) and low.rstrip().endswith("commit;") and low.count("begin;") == 1)
    ok("nikdo jiný hromadně trvalý přístup nedostane", "update public.profily set trvaly_pristup = true" not in low and "set trvaly_pristup = true where" not in low)
    tk = re.findall(r"insert into public\.profily \(user_id, jmeno, trvaly_pristup\)(.*?);", low, re.S)
    ok("příznak zdarma jen pro terkymamka@vykresy.local (založí i chybějící profil)", len(tk) == 1 and "lower(u.email) = 'terkymamka@vykresy.local'" in tk[0] and "on conflict (user_id) do update set trvaly_pristup = true" in tk[0])
    i_flag, i_lock = low.find("insert into public.profily (user_id, jmeno, trvaly_pristup)"), low.find("foreach t in array")
    i_stor = low.find("create policy vykresy_vlastni_")
    ok("příznak terkymamka se nastaví PŘED zámkem (RLS dat i Storage)", 0 < i_flag < i_lock and i_flag < i_stor, f"{i_flag} < {i_lock}, {i_stor}")
    g = low.rfind("pojistka") if False else low.rfind("terkymamka@vykresy.local")
    ok("pojistka na konci: terkymamka bez přístupu → výjimka (rollback)", g > i_lock and "not public.ma_pristup(u)" in low[g:] and "raise exception" in low[g:] and low[g:].rstrip().endswith("commit;"))
    ok("v kódu appky žádné jméno terkymamka (jen příznak v DB)", all("terkymamka" not in open(os.path.join(KOREN, "js", f), encoding="utf-8").read().lower() for f in ("cloud.js", "app.js")))
    ok("profily: uživatel nedostal update", not re.search(r"grant [\w, ]*update[\w, ]* on public\.profily", low))

    # ---- nastavení
    ok("nastaveni: cena 500, platnost null (jednorázově, bez omezení), doklad faktura",
       "cena numeric(10, 2) not null default 500" in low and "platnost_dni int check" in low and "doklad text not null default 'faktura'" in low)
    ok("nastaveni: výchozí neplátce DPH, sazba jen jako nastavení", "dph_platce boolean not null default false" in low and "sazba_dph numeric(5, 2) not null default 21" in low)

    # ---- doklady
    ok("prodavajici: RLS bez politik a bez práv klienta", "alter table public.prodavajici enable row level security" in low
       and "revoke all on public.prodavajici from anon, authenticated" in low and "on public.prodavajici for" not in low
       and not re.search(r"grant [\w, ]+ on public\.prodavajici", low))
    ok("prodavajici: v migraci žádné vyplněné údaje (insert)", "insert into public.prodavajici" not in low)
    ok("doklady_rada: bez práv klienta", "revoke all on public.doklady_rada from anon, authenticated" in low and not re.search(r"grant [\w, ]+ on public\.doklady_rada", low))
    ok("doklady: klient jen čte vlastní (nebo správce)", re.findall(r"grant ([\w, ]+) on public\.doklady to ([\w, ]+);", low) == [("select", "authenticated")]
       and re.findall(r"create policy (\w+) on public\.doklady for (\w+)", low) == [("doklady_vlastni", "select")])
    ok("doklady: číslo jedinečné, (rok, pořadí) jedinečné, jeden doklad na platbu", "cislo text not null unique" in low and "unique (rok, poradi)" in low and "platba_id uuid unique references public.platby(id) on delete set null" in low)
    vd = next((f for f in funcs if f[0] == "vystavit_doklad"), None)
    vb = vd[3].lower() if vd else ""
    ok("vystavit_doklad: číslo z řady v téže transakci (bez mezer)", "on conflict (rok) do update set posledni = public.doklady_rada.posledni + 1" in vb and "lpad(c::text, 4, '0')" in vb)
    ok("vystavit_doklad: bez údajů prodávajícího nevystaví (číslo nespotřebuje)", vb.find("if not found or (n.dph_platce and s.dic is null)") < vb.find("insert into public.doklady_rada") and "return null" in vb)
    ok("vystavit_doklad: jen service_role", re.findall(r"grant execute on function public\.vystavit_doklad\(uuid\) to ([\w, ]+);", low) == ["service_role"])
    ok("vystavit_doklad: datum v časovém pásmu Prahy", "europe/prague" in vb)
    pz = next((f for f in funcs if f[0] == "platby_po_zaplaceni"), None)
    ok("trigger dokladu po zaplacení: chyba dokladu nezruší platbu", pz and "exception when others" in pz[3].lower()
       and "after update of stav on public.platby" in low and "new.stav = 'zaplaceno' and old.stav is distinct from 'zaplaceno'" in low)
    ok("stav_pristupu vrací seznam dokladů", "'doklady', coalesce((select jsonb_agg" in low)

    # ---- platby_kontrola (zapisuje overeni-platby, čte jen správce)
    ok("platby_kontrola: domluvené sloupce a unique (bankovni_id, duvod)", "create table if not exists public.platby_kontrola" in low and "unique (bankovni_id, duvod)" in low
       and "platba_id uuid references public.platby(id) on delete set null" in low and "duvod text not null" in low)
    ok("platby_kontrola: RLS bez politik a bez práv klienta", "alter table public.platby_kontrola enable row level security" in low
       and "revoke all on public.platby_kontrola from anon, authenticated" in low and "on public.platby_kontrola for" not in low)

    ok("nastaveni: klient jen čte", "grant select on public.nastaveni to anon, authenticated" in low and not re.search(r"grant [\w, ]*(insert|update)[\w, ]* on public\.nastaveni", low))

    # ---- Edge Function a tajemství
    ts = open(FN, encoding="utf-8").read()
    ok("zalozit-platbu: účet jen z tajemství UCET_IBAN / UCET_CISLO", 'env("UCET_IBAN")' in ts and 'env("UCET_CISLO")' in ts)
    ok("zalozit-platbu: ověřuje uživatele přes /auth/v1/user", "/auth/v1/user" in ts)
    ok("zalozit-platbu: VS z databáze (platba_zalozit), ne z požadavku", "rpc/platba_zalozit" in ts and "req.json" not in ts)
    t2 = open(FN2, encoding="utf-8").read()
    ok("poslat-doklad: klíč a odesílatel jen z tajemství", 'env("RESEND_API_KEY")' in t2 and 'env("MAIL_FROM")' in t2 and 'env("OWNER_EMAIL")' in t2)
    ok("poslat-doklad: příjemce jen e-mail účtu, doklad přes RLS volajícího", "to: [user.email]" in t2 and "/rest/v1/doklady?id=eq." in t2 and "anon, jwt" in t2 and "service_role" not in t2.lower().replace("supabase_service_role_key", ""))
    ok("poslat-doklad: kontrola PDF (hlavička, velikost)", '"%PDF-"' in t2 and "MAX_PDF" in t2)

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
