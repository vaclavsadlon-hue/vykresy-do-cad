"""Ovládání běžícího AutoCADu přes COM (ActiveX) z PowerShellu – bez instalace balíčků (pywin32 netřeba).

Použití: otevřít DWG bez dialogu Otevřít, založit nový výkres a nechat v něm program v AutoLISPu
nakreslit výkres „na očích“ uživatele, uložit DWG. Uživatelovy otevřené výkresy se nemění:
všechno se děje v dokumentu, který tento modul sám otevřel nebo založil.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile

from . import accore, generator

PS_HEAD = r'''
$ErrorActionPreference = "Stop"
# AutoCAD odmítá volání COM, když zrovna pracuje (RPC_E_CALL_REJECTED) – zkusit znovu
function Invoke-AcadRetry([scriptblock]$sb) {
  for ($i = 0; $i -lt 200; $i++) {
    try { return & $sb } catch {
      if ($_.Exception.HResult -eq -2147418111 -or $_.Exception.InnerException.HResult -eq -2147418111) { Start-Sleep -Milliseconds 300 } else { throw }
    }
  }
  throw "AutoCAD je zaneprázdněný (odmítá volání)"
}
try { $acad = [Runtime.InteropServices.Marshal]::GetActiveObject("AutoCAD.Application") }
catch { $out = @{ ok = $false; chyba = "AutoCAD neběží (spusť ho, nebo použij kreslení bez okna)" }; $out | ConvertTo-Json -Compress; exit 0 }
'''


def _ps(body: str, timeout: float = 600.0) -> dict:
    script = PS_HEAD + body
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8-sig") as f:
        f.write(script)
        path = f.name
    try:
        cp = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path],
                            capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
    return "'" + str(s).replace("'", "''") + "'"


def stav() -> dict:
    return _ps(r'''
$docs = @(); foreach ($d in $acad.Documents) { $docs += $d.FullName }
@{ ok = $true; verze = $acad.Version; aktivni = $acad.ActiveDocument.FullName; dokumenty = $docs } | ConvertTo-Json -Compress
''')


def otevri(dwg: str, jen_cteni: bool = False) -> dict:
    """otevře DWG v běžícím AutoCADu (bez dialogu Otevřít) a zobrazí celý výkres"""
    return _ps(f'''
$acad.Visible = $true
$d = Invoke-AcadRetry {{ $acad.Documents.Open({_q(os.path.abspath(dwg))}, {"$true" if jen_cteni else "$false"}) }}
Invoke-AcadRetry {{ $d.Activate() }}
Invoke-AcadRetry {{ $acad.ZoomExtents() }}
@{{ ok = $true; dokument = $d.FullName }} | ConvertTo-Json -Compress
''')


def posli_prikaz(text: str) -> dict:
    """pošle text do příkazového řádku aktivního výkresu (jako by ho napsal uživatel)"""
    return _ps(f'''
$d = $acad.ActiveDocument
Invoke-AcadRetry {{ $d.SendCommand({_q(text)}) }}
@{{ ok = $true; dokument = $d.FullName }} | ConvertTo-Json -Compress
''')


def nakresli_zive(model: dict, out_dwg: str | None = None, sablona: str | None = None) -> dict:
    """založí nový výkres v běžícím AutoCADu a nechá ho nakreslit model „na očích“; volitelně uloží DWG"""
    prog, warn = generator.program(model, None)
    lines = generator.to_script_lines(prog)
    # celé výrazy po jednom: SendCommand je čte jako psaní z klávesnice
    forms, cur, depth, in_str = [], [], 0, False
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
            forms.append(" ".join(cur))
            cur = []
    tmp = tempfile.mkdtemp(prefix="vk_zive_")
    lst = os.path.join(tmp, "prikazy.json")
    with open(lst, "w", encoding="utf-8") as f:
        json.dump(forms, f)
    save = ""
    if out_dwg:
        save = f'''
Invoke-AcadRetry {{ $d.SaveAs({_q(os.path.abspath(out_dwg))}, 64) }}   # 64 = AutoCAD 2018 DWG
$ulozeno = $d.FullName'''
    tpl = sablona or accore.default_template()
    return _ps(f'''
$acad.Visible = $true
$d = Invoke-AcadRetry {{ $acad.Documents.Add({_q(tpl)}) }}
Invoke-AcadRetry {{ $d.Activate() }}
$forms = Get-Content -Raw -Encoding UTF8 {_q(lst)} | ConvertFrom-Json
foreach ($f in $forms) {{
  Invoke-AcadRetry {{ $d.SendCommand($f + "`n") }}
}}
$ulozeno = $null{save}
@{{ ok = $true; dokument = $d.FullName; prikazu = $forms.Count; ulozeno = $ulozeno; varovani = @({", ".join(_q(w) for w in warn)}) }} | ConvertTo-Json -Compress
''', timeout=1800)
