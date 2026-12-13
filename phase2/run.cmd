@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "MODE=%~1"

if "%MODE%"=="" goto help
if /I "%MODE%"=="help" goto help

if /I "%MODE%"=="all" (
  call "%~dp0Run-HCI.cmd"
  exit /b %errorlevel%
)
if /I "%MODE%"=="tests" (
  call "%~dp0Run-HCI-Tests.cmd"
  exit /b %errorlevel%
)
if /I "%MODE%"=="open" (
  start "" "http://127.0.0.1:5173"
  exit /b 0
)
if /I "%MODE%"=="setup" (
  call "%~dp0setup.cmd"
  exit /b %errorlevel%
)
if /I "%MODE%"=="pack" (
  if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Missing Python environment. Use the already configured HCI computer.
    exit /b 2
  )
  "%~dp0.venv\Scripts\python.exe" "%~dp0pack_hci.py"
  exit /b %errorlevel%
)
if /I "%MODE%"=="backend" (
  start "HCI Backend" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\backend.ps1"
  exit /b 0
)
if /I "%MODE%"=="ui" (
  start "HCI React" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\frontend.ps1"
  exit /b 0
)
if /I "%MODE%"=="yolo" (
  start "HCI YOLO" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\detector.ps1"
  exit /b 0
)
if /I "%MODE%"=="hand" (
  start "HCI Hand" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\hand.ps1"
  exit /b 0
)
if /I "%MODE%"=="bluetooth" (
  start "HCI Bluetooth" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\discussion-tools.ps1" -Mode bluetooth
  exit /b 0
)
if /I "%MODE%"=="pose" (
  start "HCI Pose DollarPy" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\discussion-tools.ps1" -Mode pose
  exit /b 0
)
if /I "%MODE%"=="context" (
  start "HCI Context SIMULATOR" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\discussion-tools.ps1" -Mode context
  exit /b 0
)
echo Unknown command: %MODE%
:help
echo.
echo Little Explorers - SHORT WINDOWS COMMANDS
 echo Run from the phase2 folder: .\run all
 echo.
echo   .\run all         Start backend + React + YOLO + hand ^(4 windows^)
echo   .\run open        Open React in your browser
echo   .\run backend     Backend only ^(TCP 8765 / WebSocket 8766^)
echo   .\run ui          React only ^(port 5173^)
echo   .\run yolo        YOLO camera detector only
echo   .\run hand        MediaPipe pinch adapter only ^(needs YOLO^)
echo   .\run bluetooth   Real LightBlue BLE monitor ^(needs backend^)
echo   .\run pose        Real Pose + DollarPy ^(free camera 0 first^)
echo   .\run context     SIMULATED learner profile demo ^(needs backend + UI^)
echo   .\run tests       All Python / React tests and Vite build
echo   .\run pack        Create source ZIP in Downloads for WhatsApp
echo   .\run setup       Install deps/models ON A FRESH WINDOWS PC ONLY
echo   .\run help        Show this list
echo.
echo Stop each launched window with Ctrl+C. Leave gaze hardware testing deferred.
exit /b 1
