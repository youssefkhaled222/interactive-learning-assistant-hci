# Little Explorers — Windows Discussion Quick Start

This helper is an **add-on** to the existing tested Phase II branch. It does not edit the Python, React, BLE, YOLO or gaze implementation.

## On the already-working discussion laptop

Open PowerShell in `interactive-learning-assistant-hci\phase2`:

```powershell
.\run all          # Launch 4 windows: backend, React, YOLO, hand
.\run open         # Open browser
.\run bluetooth    # Additional REAL LightBlue BLE scan (with backend running)
.\run tests        # 198 Python / 22 React expected baseline + build
```

Other choices:

```powershell
.\run backend      # TCP 8765 / WebSocket 8766
.\run ui           # Vite React on localhost:5173
.\run yolo         # Camera 0; do not start beside pose on same webcam
.\run hand         # Requires YOLO camera preview
.\run pose         # STOP YOLO first; needs consent, model and local training data
.\run context      # SIMULATOR, only to show different learner question packs
.\run pack         # Create complete SOURCE ZIP in Downloads for WhatsApp
.\run help
```

**Do not start `pose` alongside the four-window `all` session** when there is only one object-facing webcam. Close previous spawned windows (`Ctrl+C`) before starting Pose separately. A live Pose/DollarPy demonstration needs actual trained templates and adult consent. A recorded `90%` offline evaluation is **not** the same as a new live test.

For a socket/pose demonstration with just one camera, run `.\run backend`, `.\run ui`, then `.\run pose`. The last gesture will update backend/React tracking status, but it is *not* a YOLO object answer.

**Malak's LightBlue setup:** Her phone should advertise as `hci-test-device`, with readable GATT characteristic `00002222-0000-1000-8000-00805f9b34fb` containing UTF-8 `demo-device-beginner`. On Mostafa's laptop, turn on Bluetooth and run `.\run all`, then `.\run bluetooth` in another terminal. Both processes must run on Mostafa's own computer because TCP is loopback-only. The phone does not have to be paired beforehand if the characteristic allows an unauthenticated read. Only the real Bluetooth scan demonstrates actual BLE; `.\run context` uses simulator events, not hardware.

## Share the source in WhatsApp

On the existing laptop, run `.\run pack`. The command creates a ZIP named `LittleExplorers_PhaseII_<commit>.zip` in Downloads. It includes committed project source and these short-command helper files. It **does not** include local models, .venv, node_modules, local training recordings, or private data. Don't manually ZIP your entire work folder including .venv.

On a different Windows laptop:

1. Extract the ZIP into a normal local folder, e.g. `C:\Users\<user>\Projects\LittleExplorers`.
2. Install Python **3.11**, Node.js/npm and Git for Windows, if absent. Internet is required for initial installs and model downloads.
3. Open `phase2` in VS Code and run `.\run setup` **once on a fresh copy without an existing `phase2\.venv`**. This installs two separate Python environments (one for YOLO), the React dependencies, downloads hand and pose models, and runs automated tests. On Windows with different package versions/hardware, setup may need diagnosis; it is not guaranteed to succeed on every machine.
4. Run `.\run all`, then `.\run open`. YOLO might download `yolo11s.pt` on its first run. Use one camera facing real apple, book, cup.
5. Run `.\run bluetooth` as a fifth window when Malak's phone is advertising nearby.

The ZIP lacks `.git` history: it is ideal for opening/running in VS Code, not for Git commits/PRs. To contribute code, the teammate should clone the feature branch from GitHub instead. If using their own already-working laptop setup, do **not** run setup over it.

## Eye tracking

Experimental two-camera gaze feature remains in the source branch but has **no accepted physical validation yet**. It is deliberately not included in the short discussion launcher; defer its test to the later project stage. Do not present it as physically validated.

## Academic items

Official Phase II grading sheet does not explicitly require PowerPoint or a new written report. Confirm Moodle/TA upload rules separately. Bring completed grading form (with student signatures), Phase I scenario/PACT/survey, project repository/Figma links, and live graded demonstrations.
