# ingest.ps1 (optional): copy a camera card into your raw footage folder, then index the new files.
# Works with any camera that writes a DCIM folder (DJI, GoPro, Sony, Canon...). Phone footage: just
# copy the files into the raw folder yourself and run `.venv\Scripts\python -m indexer run --new-only`.
#
# - Finds the card by looking for a DCIM folder on any drive except C: (no hard-coded letter).
# - Copies every DCIM subfolder FLAT into the raw folder; files already copied are skipped.
# - Never deletes or overwrites anything in the raw folder.
# - Folders come from config/settings.yaml unless you pass -Raw / -Cache.

param(
    [string]$Raw   = '',
    [string]$Cache = '',
    [switch]$NoIndex
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $repo '.venv\Scripts\python.exe'

if (-not $Raw -or -not $Cache) {
    Push-Location $repo
    $cfg = & $py -c "from indexer.config import RAW, CACHE; print(RAW); print(CACHE)"
    Pop-Location
    if (-not $Raw)   { $Raw   = $cfg[0] }
    if (-not $Cache) { $Cache = $cfg[1] }
}

$card = Get-PSDrive -PSProvider FileSystem |
    Where-Object { $_.Root -ne 'C:\' -and (Test-Path (Join-Path $_.Root 'DCIM')) } |
    Select-Object -First 1
if (-not $card) { Write-Error 'No camera card found (no drive with a DCIM folder).' }
$dcim = Join-Path $card.Root 'DCIM'
Write-Host "Camera card: $dcim"

$logDir = Join-Path $Cache 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ("ingest_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))

foreach ($sub in Get-ChildItem $dcim -Directory) {
    Write-Host "Copying $($sub.Name) ..."
    robocopy $sub.FullName $Raw *.MP4 *.JPG *.DNG /XC /XN /XO /R:1 /W:1 /NP /NDL /TEE /LOG+:"$log" | Out-Null
    # robocopy exit codes 0-7 are success; 8+ means at least one failure
    if ($LASTEXITCODE -ge 8) { Write-Error "robocopy failed on $($sub.Name) (code $LASTEXITCODE). See $log" }
}
Write-Host "Copy log: $log"

if (-not $NoIndex) {
    Push-Location $repo
    & $py -m indexer run --new-only
    Pop-Location
}
