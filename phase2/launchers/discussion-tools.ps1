param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('bluetooth', 'pose', 'context')]
    [string]$Mode
)

$ErrorActionPreference = 'Stop'
$phase = Split-Path -Parent $PSScriptRoot
Set-Location $phase
$python = Join-Path $phase '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Missing HCI Python environment: $python. On a new laptop, run '.\run setup' once."
}

switch ($Mode) {
    'bluetooth' {
        Write-Host 'REAL BLE: ensure backend runs and Malak is advertising hci-test-device in LightBlue.' -ForegroundColor Cyan
        Write-Host 'Expected readable characteristic value: demo-device-beginner'
        & $python 'backend\ble_monitor.py'
    }
    'pose' {
        Write-Host 'REAL POSE/DollarPy: STOP YOLO on webcam 0 before this test.' -ForegroundColor Yellow
        Write-Host 'Requires official Pose Landmarker model and genuine training samples.'
        $answer = Read-Host 'An adult has consented and camera 0 is free? Type YES to continue'
        if ($answer -cne 'YES') { Write-Host 'Pose demo cancelled.'; return }
        Write-Host 'When the preview opens, press SPACE to record one motion, then ESC to exit.' -ForegroundColor Cyan
        & $python 'backend\pose_tracker.py' '--camera' '0' '--channel' 'right_wrist' '--consenting-adult'
    }
    'context' {
        Write-Host 'SIMULATED events only. This demonstrates real context logic, NOT physical BLE discovery.' -ForegroundColor Yellow
        Write-Host 'Start backend and React first. Do NOT run alongside the real BLE monitor.'
        & $python 'backend\context_demo.py' '--delay' '5'
    }
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "Command exited with code $LASTEXITCODE" -ForegroundColor Yellow
}
