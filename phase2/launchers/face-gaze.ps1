$ErrorActionPreference = 'Stop'
$phase = Split-Path -Parent $PSScriptRoot
Set-Location $phase
$model = Join-Path $phase 'models\face_landmarker.task'
if (-not (Test-Path $model)) {
    Write-Host 'Face model missing. Run .\Download-Gaze-Model.cmd first.' -ForegroundColor Yellow
    exit 2
}
$camera = 1
if ($env:HCI_GAZE_CAMERA -match '^\d+$') { $camera = [int]$env:HCI_GAZE_CAMERA }
$yoloCamera = 0
if ($env:HCI_YOLO_CAMERA -match '^\d+$') { $yoloCamera = [int]$env:HCI_YOLO_CAMERA }
if ($camera -eq $yoloCamera) {
    Write-Host "NOTE: HCI_GAZE_CAMERA ($camera) equals HCI_YOLO_CAMERA ($yoloCamera); sharing live YOLO stream (:8767) automatically if YOLO is running." -ForegroundColor Cyan
}
$backend = 'auto'
if ($env:HCI_GAZE_BACKEND -in @('auto', 'msmf', 'dshow')) { $backend = $env:HCI_GAZE_BACKEND }
Write-Host "[HCI Face+Gaze] Starting shared face camera $camera (backend=$backend, Camo Studio ready)." -ForegroundColor Cyan
Write-Host 'Gaze calibration: http://127.0.0.1:8770 | Face Check & enrollment: http://127.0.0.1:8772'
& (Join-Path $phase '.venv\Scripts\python.exe') 'backend\gaze_tracker.py' --camera $camera --model $model --with-face --backend $backend
if ($LASTEXITCODE -ne 0) {
    Write-Host "Face+Gaze tracker stopped with exit code $LASTEXITCODE" -ForegroundColor Yellow
}
