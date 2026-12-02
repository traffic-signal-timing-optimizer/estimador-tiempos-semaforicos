# Verificaciones locales (DEV01; DEV29): versiones fijadas, lint, formato, tipos, pruebas con su
# registro y cobertura, contratos y coherencia de la versión de ruff.
# Uso: powershell -ExecutionPolicy Bypass -File scripts/check.ps1 [-Entrega]
#   Sin -Entrega: el registro de pruebas queda solo en datos/reportes/evidencia (no versionado).
#   Con -Entrega: exige el árbol limpio y deja además informe.md y registro.json en docs/evidencia,
#   para guardarlos con el commit que se probó.
# Requiere el entorno creado con `uv sync --locked` (carpeta .venv), `uv` en la ruta y, desde
# DEV31 F3, PostgreSQL encendido y preparado con `python -m semaforo bd iniciar`: sin él, las
# pruebas de la base fallan (no se saltan).
# La validación falla si alguna prueba falla o si alguna se salta por un motivo no declarado en
# tests/evidence_lib.py (DECLARED_SKIPS). Sin SUMO, sus pruebas se saltan y la validación no se
# cumple: no se aprueba una entrega por un salto (documento 03).
param([switch]$Entrega)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$bin = Join-Path (Get-Location) ".venv\Scripts"
if (-not (Test-Path (Join-Path $bin "ruff.exe"))) {
    throw "No existe .venv. Ejecute 'uv sync' primero."
}

function Invoke-Step([string]$Name, [scriptblock]$Command) {
    Write-Output "==> $Name"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Falló: $Name" }
}

Invoke-Step "uv.lock coincide con pyproject.toml" { uv lock --check }
Invoke-Step "el entorno instalado coincide con uv.lock (si falla: uv sync --locked)" { uv sync --locked --check }
Invoke-Step "ruff check" { & "$bin\ruff.exe" check . }
Invoke-Step "ruff format --check" { & "$bin\ruff.exe" format --check . }
Invoke-Step "pyright" { & "$bin\pyright.exe" }
Invoke-Step "esquema de la base: diccionario y SQL al día" { & "$bin\python.exe" -B scripts\bd_esquema.py --comprobar }
$evidence = @("--cobertura", "--estricto")
if (-not $Entrega) { $evidence += @("--allow-dirty", "--sin-versionar") }
Invoke-Step "pytest con registro y cobertura" { & "$bin\python.exe" -B scripts\evidencia.py @evidence }
Invoke-Step "contratos de referencia" { & "$bin\python.exe" -B tools\contracts\validar_paquete.py | Select-String '"status"|"checks"|"omitted_checks"' }

Write-Output "==> código que .gitignore oculta a git"
$caches = '(^|/)(__pycache__|\.hypothesis|\.pytest_cache|\.ruff_cache)(/|$)'
# docs/presentaciones: guiones personales para asesores; se ignoran a propósito y no son código.
$personal = '^docs/presentaciones/'
$hidden = @(git ls-files --others --ignored --exclude-standard -- src tests schemas tools scripts docs |
    Where-Object { $_ -notmatch $caches -and $_ -notmatch $personal -and $_ -ne "tools/sumo/vigilar_sumo_baseline.json" })
if ($hidden.Count -gt 0) {
    throw "Archivos de código que .gitignore oculta a git: $($hidden -join ', ')"
}
Write-Output "OK: ningún archivo de código está ignorado"

Write-Output "==> versión de ruff: uv.lock frente a pre-commit"
$locked = [regex]::Match((Get-Content uv.lock -Raw), '(?m)^name = "ruff"\r?\nversion = "([^"]+)"').Groups[1].Value
$hook = [regex]::Match((Get-Content .pre-commit-config.yaml -Raw), 'rev: v(\S+)').Groups[1].Value
if (-not $locked -or $locked -ne $hook) {
    throw "ruff desalineado: uv.lock=$locked, .pre-commit-config.yaml=$hook"
}
Write-Output "OK ruff $locked"
Write-Output "Todas las verificaciones pasaron."
