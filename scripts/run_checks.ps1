<#
.SYNOPSIS
  Run schema export, sample validation, guest_bio trace and the pytest suite.
.DESCRIPTION
  Exits non-zero on the first failing step so it can gate a pull request.
#>
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    New-Item -ItemType Directory -Force -Path schemas, docs/checks | Out-Null
    & $Python -m show_notes.cli schema --out schemas/show_notes.schema.json
    if ($LASTEXITCODE -ne 0) { throw "schema export failed" }
    & $Python -m show_notes.cli validate-samples
    if ($LASTEXITCODE -ne 0) { throw "sample validation failed" }
    & $Python -m show_notes.cli trace --out-md docs/checks/guest_bio_trace.md --out-csv docs/checks/guest_bio_trace.csv
    if ($LASTEXITCODE -ne 0) { throw "trace export failed" }
    & $Python -m pytest -v
    if ($LASTEXITCODE -ne 0) { throw "pytest failed" }
    Write-Host "all checks passed"
}
finally {
    Pop-Location
}
