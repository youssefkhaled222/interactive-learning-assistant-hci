# Phase IV Face Identification & Expression-Driven Adaptation (Mariam)

## Overview

This module adds **opt-in local face identification** and **uncertain visible facial expression cues** on `feature/phase4-face` without breaking existing Phase II BLE, Guest, gesture, or gaze workflows.

Implemented components:

- `phase2/backend/face_profiles.py`: local-only consented adult demo enrollment, canonical geometric landmark feature extraction, threshold + margin matching (unknown -> Guest), and immediate deletion / withdrawal.
- `phase2/backend/face_monitor.py`: debounced `face.identified` and `expression.observed` state machine (`FaceMonitorState`), MediaPipe blendshape + geometric expression cue estimator (`smile` / `frown` / `neutral` / `unknown`), broker freshness/sequence gate (`FaceEventGate`), and standalone enrollment/live CLI.
- `phase2/backend/gaze_tracker.py` (`--with-face`): shares Ahmed's face-facing camera (`--camera 1`) and single `FaceLandmarker` pass when both gaze and face monitoring run concurrently (never opens the same camera twice).
- `phase2/backend/sensor_events.py`, `phase2/backend/engine.py`, `phase2/backend/server.py`: strict TCP validation, per-source positive `frame_sequence` tracking + 3.0s watchdog expiry, context precedence (`locked active session > confirmed face > verified BLE > Guest`), and reversible `phase4.adaptation` flags (`hint_emphasis`, `next_emphasis`) consumed by Youssef's `AdaptiveGuidancePanel` and `adaptation.js`.

## Privacy & Consent Rules

- **Explicit opt-in only:** `--enroll` requires `--consenting-adult`. Use only consenting adult demo profiles unless an instructor/guardian-approved child protocol is in place.
- **No raw biometrics stored or broadcast:** Only normalized facial landmark geometry ratios are persisted locally in `phase2/templates/local/face_profiles.json` (gitignored). No camera frames, face images, real names, or demographic/gender attributes are saved or sent over TCP/WebSocket.
- **Unknown stays Guest:** Below-threshold, ambiguous, multi-face, or missing-face frames map to `user_id: null` (`guest`).
- **Immediate withdrawal:** `--delete USER_ID` or `--withdraw-all` deletes enrolled profiles immediately.
- **Uncertain expression cues:** `expression.observed` reports visible surface cues (`smile`, `frown`, `neutral`, `unknown`) with bounded scores `[0, 1]`, never definitive internal emotions.

## Run Commands (Windows PowerShell from `phase2/`)

Ensure `models/face_landmarker.task` is downloaded first (`.\Download-Gaze-Model.cmd`).

1. **Enroll a consenting adult demo profile** (when camera 1 is free):
   ```powershell
   .\.venv\Scripts\python.exe backend\face_monitor.py --enroll learner_01 --level beginner --consenting-adult --camera 1
   ```
2. **List or delete/withdraw local profiles:**
   ```powershell
   .\.venv\Scripts\python.exe backend\face_monitor.py --list
   .\.venv\Scripts\python.exe backend\face_monitor.py --delete learner_01
   .\.venv\Scripts\python.exe backend\face_monitor.py --withdraw-all
   ```
3. **Run backend + UI** (standard terminals):
   ```powershell
   .\run backend
   .\run ui
   ```
4. **Run face identification & expression monitoring:**
   - **Shared with Ahmed's gaze camera (camera 1, single `VideoCapture`):**
     ```powershell
     .\.venv\Scripts\python.exe backend\gaze_tracker.py --camera 1 --with-face
     ```
   - **Standalone (when gaze tracker is not running on camera 1):**
     ```powershell
     .\.venv\Scripts\python.exe backend\face_monitor.py --camera 1
     ```
5. **Run automated tests:**
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests
   ```

## Limitations & Pending Coordination

- **Physical camera evaluation:** Automated tests verify geometric invariance, debouncing, deletion, schema validation, context precedence, reversible adaptation, and loopback TCP/WebSocket integration using synthetic landmarks and mocked/loopback sockets. Live webcam accuracy and lighting robustness must be tested on the discussion laptop with two physical cameras (and never reported with invented accuracy numbers).
- **Frontend verification:** React unit tests (`npm test`) and `npm run build` require Node.js in `phase2/frontend` (not installed on this test machine; Youssef's `adaptation.test.mjs` and `main.jsx` already consume `phase4.adaptation`).
- **Shared integration:** Coordinates with Ramadan's backend contract (`phase4` state and context precedence) and Ahmed's camera 1 ownership (`--with-face`).
