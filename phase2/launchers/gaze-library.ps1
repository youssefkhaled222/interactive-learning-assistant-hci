$ErrorActionPreference = 'Stop'

$phase2 = Split-Path -Parent $PSScriptRoot
$projectRoot = Split-Path -Parent $phase2

$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    $python = Join-Path $phase2 '.venv\Scripts\python.exe'
}
$tracker = Join-Path $phase2 'backend\gaze_tracker_library.py'

if (-not (Test-Path $python)) {
    Write-Host "Python not found: $python" -ForegroundColor Red
    exit 2
}

if (-not (Test-Path $tracker)) {
    Write-Host "Gaze tracker not found: $tracker" -ForegroundColor Red
    exit 2
}

Write-Host 'Starting GazeTracking library on Camera 1...' -ForegroundColor Cyan
Write-Host 'Camera 0 is reserved exclusively for YOLO.'
Write-Host "Python: $python"
Write-Host "Tracker: $tracker"
Write-Host 'Press Ctrl+C to stop the gaze tracker.'

& $python $tracker --camera 1

if ($LASTEXITCODE -ne 0) {
    Write-Host "Gaze tracker stopped with exit code $LASTEXITCODE" -ForegroundColor Yellow
}
