# Jednoduchý lokální webový server pro aplikaci Výkresy do CAD.
# Spouští se přes "Spustit aplikaci.bat". Běží jen na tomto počítači (http://localhost).
# Pro telefon je potřeba HTTPS – viz NAVOD.md (GitHub Pages / Netlify).
param([int]$Port = 8765, [switch]$NoBrowser)
$Root = Split-Path -Parent $PSScriptRoot
$listener = New-Object System.Net.HttpListener
$listener.Prefixes.Add("http://localhost:$Port/")
try { $listener.Start() } catch {
  Write-Host "Port $Port je obsazený – aplikace už pravděpodobně běží."
  if (-not $NoBrowser) { Start-Process "http://localhost:$Port/" }
  exit
}
Write-Host ""
Write-Host "  Aplikace Výkresy do CAD běží na http://localhost:$Port/"
Write-Host "  Toto okno nechte otevřené. Zavřením okna aplikaci ukončíte."
Write-Host ""
if (-not $NoBrowser) { Start-Process "http://localhost:$Port/" }
$types = @{ '.html'='text/html; charset=utf-8'; '.js'='text/javascript; charset=utf-8'; '.mjs'='text/javascript; charset=utf-8';
            '.css'='text/css; charset=utf-8'; '.png'='image/png'; '.jpg'='image/jpeg'; '.svg'='image/svg+xml';
            '.json'='application/json; charset=utf-8'; '.webmanifest'='application/manifest+json; charset=utf-8';
            '.py'='text/x-python; charset=utf-8'; '.md'='text/plain; charset=utf-8'; '.txt'='text/plain; charset=utf-8';
            '.wasm'='application/wasm'; '.dxf'='application/dxf' }
$rootFull = [IO.Path]::GetFullPath($Root)
while ($listener.IsListening) {
  $ctx = $listener.GetContext()
  try {
    $path = [Uri]::UnescapeDataString($ctx.Request.Url.AbsolutePath.TrimStart('/'))
    if ($path -eq '') { $path = 'index.html' }
    $file = [IO.Path]::GetFullPath((Join-Path $Root $path))
    if ($file.StartsWith($rootFull) -and (Test-Path $file -PathType Leaf)) {
      $bytes = [IO.File]::ReadAllBytes($file)
      $ext = [IO.Path]::GetExtension($file).ToLower()
      $ctx.Response.ContentType = if ($types.ContainsKey($ext)) { $types[$ext] } else { 'application/octet-stream' }
      $ctx.Response.Headers.Add('Cache-Control', 'no-store')
      $ctx.Response.OutputStream.Write($bytes, 0, $bytes.Length)
    } else { $ctx.Response.StatusCode = 404 }
  } catch { $ctx.Response.StatusCode = 500 }
  $ctx.Response.Close()
}
