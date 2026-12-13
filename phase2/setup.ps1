# Fresh Windows 10/11 computer only. Never replaces an existing .venv.
$ErrorActionPreference = 'Stop'
$phase = $PSScriptRoot
Set-Location $phase

Write-Host 'Little Explorers - fresh Windows dependency setup.' -ForegroundColor Cyan
Write-Host 'Needs: Python 3.11 (py launcher), Node/npm, Git and internet access.'

if (-not (Get-Command 'py.exe' -ErrorAction SilentlyContinue)) { throw 'Python launcher py.exe not found. Install Python 3.11 first.' }
& py.exe -3.11 --version
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 not installed. Install Python 3.11 (not 3.13/3.14) and retry.' }
if (-not (Get-Command 'npm.cmd' -ErrorAction SilentlyContinue)) { throw 'npm.cmd missing. Install Node.js LTS and retry.' }
if (-not (Get-Command 'git.exe' -ErrorAction SilentlyContinue)) { throw 'Git missing. Install Git for Windows and retry.' }
$python = Join-Path $phase '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $python) {
    throw 'A local Python .venv already exists. Setup intentionally will not modify it. Use .\run tests, or prepare a clean copy.'
}

Write-Host '1/5 Creating Python 3.11 app environment...' -ForegroundColor Cyan
& py.exe -3.11 -m venv '.venv'
if ($LASTEXITCODE -ne 0) { throw 'Creating app virtual environment failed.' }
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
Write-Host '2/5 Installing backend, MediaPipe Pose/Hands, DollarPy, and Bleak...' -ForegroundColor Cyan
& $python -m pip install -r 'requirements-core.txt' -r 'requirements-mostafa.txt' -r 'requirements-bluetooth.txt'
if ($LASTEXITCODE -ne 0) { throw 'Application dependencies failed to install. See pip output; avoid blindly reinstalling.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Conflicting application dependencies detected.' }

Write-Host '3/5 Preparing separate YOLO environment...' -ForegroundColor Cyan
$detectorEnv = Join-Path $HOME 'Projects\.venv-hci-detector'
$detectorPython = Join-Path $detectorEnv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $detectorPython)) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $detectorEnv) -Force | Out-Null
    & py.exe -3.11 -m venv $detectorEnv
    if ($LASTEXITCODE -ne 0) { throw 'Creating detector virtual environment failed.' }
    & $detectorPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'Detector pip setup failed.' }
    & $detectorPython -m pip install ultralytics opencv-python
    if ($LASTEXITCODE -ne 0) { throw 'Detector dependencies failed.' }
} else {
    Write-Host 'Existing YOLO environment detected; leaving it untouched. Confirm ultralytics works before the demo.'
}

Write-Host '4/5 Downloading official MediaPipe hand and pose models...' -ForegroundColor Cyan
& $python 'backend\download_tracker_model.py' --kind hand
if ($LASTEXITCODE -ne 0) { throw 'Hand model download/verification failed.' }
& $python 'backend\download_tracker_model.py' --kind pose
if ($LASTEXITCODE -ne 0) { throw 'Pose model download/verification failed.' }

Write-Host '5/5 Installing frontend and checking software...' -ForegroundColor Cyan
Push-Location 'frontend'
try {
    & npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed. Verify frontend/package-lock.json is present.' }
} finally { Pop-Location }
& "$phase\Run-HCI-Tests.cmd"
if ($LASTEXITCODE -ne 0) { throw 'Software test suite failed; inspect the output before presenting.' }
Write-Host 'SETUP COMPLETE. Start the game with: .\run all' -ForegroundColor Green
Write-Host 'YOLO may download yolo11s.pt on its first launch; internet is needed for that first use.'
Write-Host 'The local pose recording templates are NOT in the source ZIP; transfer only consented samples separately or use the original tester computer.'
