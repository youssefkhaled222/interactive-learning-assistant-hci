@echo off
cd /d "%~dp0"
if not exist "models\face_landmarker.task" (
    echo Face model missing. First run Download-Gaze-Model.cmd
    exit /b 2
)
call "%~dp0Run-HCI.cmd"
start "HCI Face + Gaze (second camera)" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0launchers\face-gaze.ps1"
echo The FIFTH terminal runs shared Face Recognition + Expressions + Gaze on HCI_GAZE_CAMERA (default 1).
echo YOLO keeps HCI_YOLO_CAMERA (default 0). Run ".\run cameras" first if unsure which index is Camo Studio.
echo Open http://127.0.0.1:5173
