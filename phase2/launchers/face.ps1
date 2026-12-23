$ErrorActionPreference = 'Stop'
$phase = Split-Path -Parent $PSScriptRoot
Set-Location $phase
$model = Join-Path $phase 'models\face_landmarker.task'
if (-not (Test-Path -LiteralPath $model)) {
    Write-Host 'Face model missing. Run .\Download-Gaze-Model.cmd first.' -ForegroundColor Yellow
    exit 2
}
$camera = 1
if ($env:HCI_GAZE_CAMERA -match '^\d+$') { $camera = [int]$env:HCI_GAZE_CAMERA }
$backend = 'auto'
if ($env:HCI_GAZE_BACKEND -in @('auto', 'msmf', 'dshow')) { $backend = $env:HCI_GAZE_BACKEND }
Write-Host "[HCI Face] Starting standalone Face ID + Expressions on camera $camera (backend=$backend)." -ForegroundColor Cyan
Write-Host 'Note: If Gaze is also running, STOP this and use .\run face-gaze or .\run full so one process shares the face camera.' -ForegroundColor Yellow
& (Join-Path $phase '.venv\Scripts\python.exe') 'backend\face_monitor.py' --camera $camera --model $model --backend $backend
if ($LASTEXITCODE -ne 0) {
    Write-Host "Face monitor stopped with exit code $LASTEXITCODE" -ForegroundColor Yellow
}
