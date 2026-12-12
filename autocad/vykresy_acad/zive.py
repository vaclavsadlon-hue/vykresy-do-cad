"""Ovládání běžícího AutoCADu přes COM (ActiveX) z PowerShellu – bez instalace balíčků (pywin32 netřeba).

Použití: otevřít DWG bez dialogu Otevřít, založit nový výkres a poslat do něj krok kreslení, který
sestavil generátor (výrazy AutoLISPu z knihovny vk_knihovna.lsp). Výsledky kroku zapisuje AutoCAD
do souboru v UTF-8 (vk:vystup-otevri) – COM SendCommand sám nic nevrací.

Pravidla:
  * pracuje se jen v dokumentu, který server sám založil nebo otevřel podle cesty (uživatelovy jiné
    výkresy se nemění),
  * když má uživatel v AutoCADu rozpracovaný příkaz, krok se nespustí (nic se mu nepřeruší),
  * každý krok je jedna skupina ZPĚT (_.UNDO _BE/_E): uživatel ho vrátí jedním U,
  * AutoCAD odmítá volání, když pracuje (RPC_E_CALL_REJECTED) – volání se opakuje.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile

PS_HEAD = r'''
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
# AutoCAD odmítá volání COM, když zrovna pracuje (RPC_E_CALL_REJECTED 0x80010001, RPC_E_SERVERCALL_RETRYLATER 0x8001010A) – zkusit znovu
function Invoke-AcadRetry([scriptblock]$sb) {
  for ($i = 0; $i -lt 300; $i++) {
    try { return & $sb } catch {
      $h = $_.Exception.HResult; $hi = $_.Exception.InnerException.HResult
      if ($h -eq -2147418111 -or $hi -eq -2147418111 -or $h -eq -2147417846 -or $hi -eq -2147417846) { Start-Sleep -Milliseconds 200 } else { throw }
    }
  }
  throw "AutoCAD je zaneprázdněný (odmítá volání)"
}
function Out-Json($o) { $o | ConvertTo-Json -Compress -Depth 5 }
try { $acad = [Runtime.InteropServices.Marshal]::GetActiveObject("AutoCAD.Application") }
catch { Out-Json @{ ok = $false; bezi = $false; chyba = "AutoCAD neběží (spusť ho, nebo kresli bez okna)" }; exit 0 }
function Find-Doc([string]$cesta) {
  foreach ($x in $acad.Documents) { if ($x.FullName -ieq $cesta) { return $x } }
  return $null
}
'''


def _ps(body: str, timeout: float = 600.0) -> dict:
    script = PS_HEAD + body
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8-sig") as f:
        f.write(script)
        path = f.name
    try:
        cp = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path],
                            capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"ok": False, "chyba": f"AutoCAD neodpověděl do {timeout:.0f} s"}
    finally:
        os.remove(path)
    txt = cp.stdout.decode("utf-8", errors="replace").strip().splitlines()
    for ln in reversed(txt):
        ln = ln.strip()
        if ln.startswith("{"):
            try:
                return json.loads(ln)
            except ValueError:
                break
    return {"ok": False, "chyba": (cp.stderr.decode("utf-8", errors="replace") or "\n".join(txt))[-800:]}


def _q(s: str) -> str:
    """řetězec pro PowerShell v jednoduchých uvozovkách (nic se v něm nevyhodnocuje)"""
    return "'" + str(s).replace("'", "''") + "'"


def stav() -> dict:
    return _ps(r'''
$docs = @(); foreach ($d in $acad.Documents) { $docs += $d.FullName }
$akt = $null; try { $akt = $acad.ActiveDocument.FullName } catch {}
Out-Json @{ ok = $true; bezi = $true; verze = $acad.Version; aktivni = $akt; dokumenty = $docs }
''', timeout=60)


def je_otevreny(dwg: str, st: dict | None = None) -> bool:
    st = st if st is not None else stav()
    if not st.get("ok"):
        return False
    docs = st.get("dokumenty") or []
    if isinstance(docs, str):
        docs = [docs]
    return any(os.path.normcase(os.path.abspath(d)) == os.path.normcase(os.path.abspath(dwg)) for d in docs if d)


def otevri(dwg: str, jen_cteni: bool = False) -> dict:
    """otevře DWG v běžícím AutoCADu (bez dialogu Otevřít) a zobrazí celý výkres; už otevřený jen aktivuje"""
    return _ps(f'''
$acad.Visible = $true
$d = Find-Doc {_q(os.path.abspath(dwg))}
if (-not $d) {{ $d = Invoke-AcadRetry {{ $acad.Documents.Open({_q(os.path.abspath(dwg))}, {"$true" if jen_cteni else "$false"}) }} }}
Invoke-AcadRetry {{ $d.Activate() }}
Invoke-AcadRetry {{ $acad.ZoomExtents() }}
Out-Json @{{ ok = $true; dokument = $d.FullName }}
''')


def novy(dwg: str, sablona: str) -> dict:
    """založí v běžícím AutoCADu nový výkres ze šablony a hned ho uloží jako dwg (formát 2018)"""
    return _ps(f'''
$acad.Visible = $true
$d = Find-Doc {_q(os.path.abspath(dwg))}
if ($d) {{ Out-Json @{{ ok = $false; chyba = "výkres je v AutoCADu už otevřený: " + $d.FullName }}; exit 0 }}
$d = Invoke-AcadRetry {{ $acad.Documents.Add({_q(sablona)}) }}
Invoke-AcadRetry {{ $d.Activate() }}
Invoke-AcadRetry {{ $d.SaveAs({_q(os.path.abspath(dwg))}, 64) }}   # 64 = AutoCAD 2018 DWG
Out-Json @{{ ok = $true; dokument = $d.FullName }}
''')


def formy(lines: list[str]) -> list[str]:
    """řádky programu → celé výrazy nejvyšší úrovně (SendCommand je čte jako psaní z klávesnice)"""
    out, cur, depth, in_str = [], [], 0, False
    for ln in lines:
        cur.append(ln)
        i = 0
        while i < len(ln):
            ch = ln[i]
            if in_str:
                if ch == "\\":
                    i += 1
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        if depth == 0 and not in_str:
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def spust(dwg: str, knihovna: list[str], verze: str, telo: list[str], vystup: str,
          zmena: bool = True, otevrit: bool = True, timeout: float = 900.0) -> dict:
    """pošle krok do výkresu dwg v běžícím AutoCADu, počká na konec (řádek VK|KONEC v souboru vystup)
    a výkres uloží (zmena). Knihovna se pošle jen tehdy, když ji výkres ještě nemá (USERS5 = verze)."""
    tmp = tempfile.mkdtemp(prefix="vk_zive_")
    lst = os.path.join(tmp, "prikazy.json")
    with open(lst, "w", encoding="utf-8") as f:
        json.dump({"knihovna": knihovna, "telo": telo}, f)
    save = "Invoke-AcadRetry { $d.Save() }; $ulozeno = $true" if zmena else ""
    return _ps(f'''
$cesta = {_q(os.path.abspath(dwg))}
$d = Find-Doc $cesta
if (-not $d) {{
  if (-not ${"true" if otevrit else "false"}) {{ Out-Json @{{ ok = $false; chyba = "výkres není v AutoCADu otevřený" }}; exit 0 }}
  $d = Invoke-AcadRetry {{ $acad.Documents.Open($cesta, $false) }}
}}
Invoke-AcadRetry {{ $d.Activate() }}
$cmd = Invoke-AcadRetry {{ $d.GetVariable("CMDACTIVE") }}
if (($cmd -band 1) -ne 0) {{ Out-Json @{{ ok = $false; zaneprazdneny = $true; chyba = "V AutoCADu běží rozpracovaný příkaz. Dokonči ho nebo stiskni Esc a zkus to znovu." }}; exit 0 }}
$data = Get-Content -Raw -Encoding UTF8 {_q(lst)} | ConvertFrom-Json
$ver = Invoke-AcadRetry {{ $d.GetVariable("USERS5") }}
$nacteno = $false
if ($ver -ne {_q(verze)}) {{
  foreach ($f in $data.knihovna) {{ Invoke-AcadRetry {{ $d.SendCommand($f + "`n") }} }}
  $nacteno = $true
}}
foreach ($f in $data.telo) {{ Invoke-AcadRetry {{ $d.SendCommand($f + "`n") }} }}
$vys = {_q(vystup)}
$hotovo = $false
$t0 = Get-Date
while (((Get-Date) - $t0).TotalSeconds -lt {int(timeout)}) {{
  if (Test-Path $vys) {{
    $c = $null; try {{ $c = [IO.File]::ReadAllText($vys) }} catch {{}}
    if ($c -and $c.Contains("VK|KONEC|1")) {{ $hotovo = $true; break }}
  }}
  Start-Sleep -Milliseconds 150
}}
$ulozeno = $false
if ($hotovo) {{ {save} }}
Out-Json @{{ ok = $hotovo; dokument = $d.FullName; knihovna_nactena = $nacteno; prikazu = $data.telo.Count; ulozeno = $ulozeno }}
''', timeout=timeout + 120)
