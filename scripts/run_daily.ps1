<#
.SYNOPSIS
    Runs the Olist pipeline once (next pending batch), for Windows Task Scheduler.

.DESCRIPTION
    Uses the project's virtual environment and .env configuration. Output is appended
    to logs/pipeline.log by the pipeline itself; this script also exits with the
    pipeline's exit code so Task Scheduler reports failures.

.PARAMETER Batches
    Number of pending batches to process (default 1 = one "daily" increment).

.PARAMETER Export
    Also export the star schema to data/marts as CSV for Power BI.

.EXAMPLE
    .\scripts\run_daily.ps1
    .\scripts\run_daily.ps1 -Batches 3 -Export
#>
[CmdletBinding()]
param(
    [ValidateRange(1, 1000)]
    [int]$Batches = 1,
    [switch]$Export
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    Write-Error "Virtual environment not found at $python. See README > Installation."
    exit 1
}

Push-Location $repoRoot
try {
    & $python -m olist_pipeline run --batches $Batches
    $code = $LASTEXITCODE
    if ($code -eq 0 -and $Export) {
        & $python -m olist_pipeline export
        $code = $LASTEXITCODE
    }
}
finally {
    Pop-Location
}
exit $code
