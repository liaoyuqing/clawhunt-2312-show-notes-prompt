<#
.SYNOPSIS
  Regenerate the five fictional samples with a fixed timestamp.
.DESCRIPTION
  Deterministic local provider only; no network access. Existing outputs are replaced.
#>
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    foreach ($key in @("ep01", "ep02", "ep03", "ep04", "ep05")) {
        & $Python -m show_notes.cli generate `
            --config "samples/project_configs/$key.json" `
            --transcript "samples/transcripts/$key.txt" `
            --chapters "samples/chapters/$key.chapters.json" `
            --out "samples/outputs/$key.show_notes.json" `
            --now "2026-12-07T00:00:00Z"
        if ($LASTEXITCODE -ne 0) { throw "generation failed for $key" }
    }
    & $Python -m show_notes.cli validate-samples
    if ($LASTEXITCODE -ne 0) { throw "generated samples failed validation" }
}
finally {
    Pop-Location
}
