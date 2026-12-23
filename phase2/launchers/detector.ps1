$ErrorActionPreference = 'Stop'
$phase = Split-Path -Parent $PSScriptRoot
Set-Location $phase

$candidates = @()
if ($env:HCI_DETECTOR_PYTHON) { $candidates += $env:HCI_DETECTOR_PYTHON }
$candidates += (Join-Path $HOME 'Projects\.venv-hci-detector\Scripts\python.exe')
$candidates += (Join-Path $phase '.venv-detector\Scripts\python.exe')
$candidates += (Join-Path $phase '.venv\Scripts\python.exe')

$python = $null
foreach ($cand in $candidates) {
    if ($cand -and (Test-Path -LiteralPath $cand)) {
        & $cand -c "import ultralytics" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $python = $cand
            break
        }
    }
}
if (-not $python) {
    throw "Missing YOLO Python environment with ultralytics. Checked: $($candidates -join ', ')"
}

$camera = 0
if ($env:HCI_YOLO_CAMERA -match '^\d+$') { $camera = [int]$env:HCI_YOLO_CAMERA }
$backend = 'auto'
if ($env:HCI_YOLO_BACKEND -in @('auto', 'msmf', 'dshow')) { $backend = $env:HCI_YOLO_BACKEND }

$model = Join-Path $phase 'yolo11s.pt'
if (-not (Test-Path -LiteralPath $model)) { $model = 'yolo11s.pt' }

Write-Host "[HCI 3/4] Real YOLO11s model (CPU), camera index $camera (backend=$backend), local preview 8767." -ForegroundColor Cyan
Write-Host "Using Python: $python"
& $python 'backend\object_detector.py' --model $model --camera $camera --backend $backend --device cpu --image-size 640 --publish --stream --no-window
if ($LASTEXITCODE -ne 0) {
    Write-Host "YOLO detector stopped with exit code $LASTEXITCODE" -ForegroundColor Yellow
}
