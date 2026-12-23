# Little Explorers — Phase IV Local Integration Summary

**Branch:** `feature/phase4-integrated` (created from `feature/phase4-face` @ `4178f14`, which descends from `origin/feature/phase4-integration` @ `a8437ec`)  
**Date:** 23 December 2026  
**Course:** CS484 Fall 2026 — Phase IV (15 marks)  
**Evaluation PDF build reference:** `94f3bb1` (MSA University, 23 Dec 2026)

---

## 1. Sources Integrated in This Branch

| Source | Status in `feature/phase4-integrated` | Notes |
|---|---|---|
| Existing repo (`origin/feature/phase4-integration` @ `a8437ec`) | Present | Youssef's PR #3: personalization, 3D AR explorer gems, guarded navigation consumer, adaptive guidance, teacher dashboard. |
| Mariam's `feature/phase4-face` (`4178f14` + working-tree edits) | Integrated & preserved | Opt-in face identification, expanded expression cues (`smile`, `sad`, `cry`, `frown`, `surprised`, `neutral`, `unknown`), `FaceCheckScreen`, `FaceStatusPanel`, `ChildPerkBanner`, live face HTTP service (`:8772`), shared face-camera hook in `gaze_tracker.py --with-face`. |
| `Phase4_Ramadan_CRUD.zip` (`phase4-context-crud.patch`, `CONTENT_API.md`) | Integrated & wired | SQLite `content_store.py`, loopback HTTP `content_api.py` (`:8771`), Windows WinSock RST fix (`_drain_body`), immutable per-session snapshots in `engine.py`, `attach_content_store()` in `server.py`, `.\run content` / `.\run content-edit`, plus `swap()` & live `content_source`/`content_revision` wired in `teacherApi.js` and `TeacherDashboard.jsx`. |
| `Little-Explorers-Full-Project.zip` (Mostafa's Phase IV modules) | Integrated | Self-contained `$1` unistroke recognizer (`unistroke.py`), object & skeleton trajectory channels (`gesture_channels.py`), debounced thumb navigation (`thumb_navigation.py`), plus unit tests (`test_unistroke.py`, `test_gesture_channels.py`, `test_thumb_navigation.py`, `test_pinch_reliability.py`). |
| Ahmed's GazeTracking & screen-gaze files | Integrated side-by-side | Upgraded MediaPipe `gaze_calibration.py` (4-target preview model + strict fixation/separation checks), added `gaze_tracking_calibration.py`, `gaze_tracker_library.py` (kept separate from MediaPipe `gaze_tracker.py` so `--with-face` on `:8772` stays intact!), `launchers/gaze-library.ps1` (`.\run gaze-lib`), and merged `gaze.screen_point` / `screen_gaze` / `GAZE_SOURCES` / `:5175` origin into `sensor_events.py` and `server.py`. |
| `HCI_Phase4_Team_Kit_v1.zip` (`docs/phase4/*`) | Preserved | Original v1 contract, protocol, README, blank CSV, and member handoffs remain in `docs/phase4/`. |
| `Little_Explorers_Team_Handover_v2.zip` | Added under `docs/phase4/handover_v2/` | Authoritative v2 handover (`START_HERE.md`, `EVENT_CONTRACT_PROPOSAL.md`, `EXPERIMENT_PROTOCOL_PROPOSAL.md`, `PAPER_FINALIZATION.md`, updated `roles/*.md`, regression logs). |
| CS484 Grading Rubric (15 marks) & Evaluation PDF (`94f3bb1`) | Documented below | Numbers copied directly from the supplied PDF without modification or fabrication. |

> **Scope note:** `gaze_tracker_library.py` imports the external `gaze_tracking_lib` package (not supplied in the ZIP/paste); install it before running `.\run gaze-lib`. MediaPipe `gaze_tracker.py` remains the active shared-camera tracker supporting `--with-face` (`:8772`). A bounded frontend gaze heatmap renderer was not included in the uploaded files and is not fabricated here.

---

## 2. Local Service & Port Map (No Conflicts)

| Service | Host / Port | Owner / File |
|---|---|---|
| Sensor ingest (TCP JSONL) | `127.0.0.1:8765` | `phase2/backend/server.py` |
| Browser state/commands (WebSocket) | `ws://127.0.0.1:8766` | `phase2/backend/server.py` |
| YOLO preview HTTP | `127.0.0.1:8767` | Object detector preview |
| Gaze calibration HTTP | `127.0.0.1:8770` | `phase2/backend/gaze_tracker.py` |
| Content CRUD API (SQLite HTTP) | `127.0.0.1:8771` | `phase2/backend/content_api.py` (`.\run content` / `.\run content-edit`) |
| Face Check / opt-in enrollment HTTP | `127.0.0.1:8772` | `phase2/backend/face_monitor.py` (via `gaze_tracker.py --with-face`) |
| React UI (Vite) | `http://127.0.0.1:5173` | `phase2/frontend/` (`.\run ui`) |

`server.py` runs both `sync_local_face_profiles(engine)` and `attach_content_store()` at startup (`HCI_CONTENT_DB=off` disables SQLite and keeps built-in packs). Editing a pack in SQLite never mutates an active session; changes take effect on the next session start (`game.restart`, learner switch, device loss, or mode change).

---

## 3. CS484 Grading Rubric Traceability (15 Marks)

| Rubric Criterion | Marks | Status in This Repo / Evidence |
|---|---:|---|
| CRUD Content based on the Context | 2 | **Integrated locally:** SQLite `content_store.py`, HTTP `content_api.py` (`:8771`), `TeacherDashboard.jsx` + `teacherApi.js` (including atomic `POST /api/questions/swap` UI and live `content_source`/`content_revision`). |
| Applying context awareness service from Scenario | 1 | **Integrated locally:** `engine.py` handles Guest / Beginner / Advanced context switching across BLE and opt-in enrolled face profiles with immutable per-session content snapshots and no repeated session resets. |
| Display AR Object | 2 | **Integrated locally:** `ARObjectOverlay.jsx`, `arGeometry.js`, `arMesh.js` render camera-registered 3D AR explorer gems over fresh YOLO detections. |
| Object Detection & Tracking using YOLO | 1 | **Baseline present in repo:** `object_detector.py`, `object_tracking.py` (camera 0 ownership). Physical FPS/pinch improvements on Mostafa's branch should be merged separately when available. |
| Action Recognition using `$1` for both Objects and Skeleton | 1 | **Integrated locally:** `unistroke.py`, `gesture_channels.py` (`object` & `skeleton` channels), `thumb_navigation.py`, and tests (`test_unistroke.py`, `test_gesture_channels.py`, `test_thumb_navigation.py`, `test_pinch_reliability.py`). Live producer wiring into camera loops remains separate. |
| Capture user ID using Face Identification | 1 | **Integrated locally:** `face_profiles.py`, `face_monitor.py`, `FaceCheckScreen.jsx`, `FaceStatusPanel.jsx`, `faceClient.js`, opt-in local enrollment (`:8772`), unknown → BLE/Guest fallback. Physical demo & consent verification remain required. |
| Facial Expression monitoring and Adaptive interface based on current emotion | 1 | **Integrated locally:** `expression.observed` (`smile`, `sad`, `cry`, `frown`, `surprised`, `neutral`, `unknown`) drives reversible `phase4.adaptation` (`hint_emphasis` / `next_emphasis`) consumed by `AdaptiveGuidancePanel.jsx` and `main.jsx`. |
| Gaze Tracking Heatmap & Adaptive interface | 2 | **Mostly integrated:** Upgraded MediaPipe `gaze_calibration.py`, added `gaze_tracking_calibration.py` + `gaze_tracker_library.py` (`.\run gaze-lib`) + `gaze.screen_point` / `screen_gaze` broker state in `sensor_events.py` & `server.py`. Requires external `gaze_tracking_lib` for library runtime and a frontend heatmap renderer if not yet delivered. |
| Record Experiments for 10 users | 1 | **Reported in supplied PDF (`94f3bb1`):** 10 participants, 20 recorded sessions (P01–P05 A-B, P06–P10 B-A), 7 complete pairs. Raw participant data intentionally kept outside Git. |
| Writing results of the Experiments using ANOVA | 2 | **Reported in supplied PDF (`94f3bb1`):** Repeated-measures ANOVA summary below. Verify against raw records with Malak/Prof. Eman. |
| Analysis the Heuristic Evaluation based on your App | 1 | **Reported in supplied PDF (`94f3bb1`):** Updated Nielsen 10 heuristics table below. Final physical sign-off remains with Ahmed. |

---

## 4. Verified Evaluation Results (from Supplied PDF — Build `94f3bb1`, 23 Dec 2026)

> Numbers below are transcribed verbatim from the supplied 5-page PDF (`LITTLE EXPLORERS / CS484 / PHASE IV`). Per the PDF provenance note, Youssef confirmed genuine recorded measurements, participant consent, and Prof. Eman's study approval; the build label was corrected to `94f3bb1` and `P04-B`'s failure text corrected to camera malfunction. Approval records have not been independently inspected.

### Primary Outcome & Completion (A: manual feedback controls, B: thumb gestures)

| Measure | A: manual | B: touchless |
|---|---|---|
| Recorded sessions | 10 | 10 |
| Completed | 10/10 (100%) | 7/10 (70%) |
| Timeout / stopped / technical failure | 0 / 0 / 0 | 1 / 1 / 1 |
| All completed sessions: mean (SD) s | 139.41 (11.88) | 164.51 (11.56) |
| Complete pairs only: mean (SD) s | 133.00 (6.24) | 164.51 (11.56) |

### Repeated-Measures ANOVA (Primary outcome: elapsed seconds, successful paired sessions)

| Statistic | Result |
|---|---|
| Paired sample size | 7 |
| Mean difference (B − A) | 31.51 s (+23.7% vs paired A mean) |
| 95% confidence interval | 21.15 to 41.88 s |
| ANOVA F(1, 6) | 55.38 |
| p-value | 0.000303 (p < 0.001) |
| Partial eta squared | 0.902 |
| Paired Cohen dz | 2.813 |
| Shapiro-Wilk p (exploratory) | 0.701 |

**Interpretation:** Reject H0 for completion time among the 7 complete pairs — all 7 paired B times exceeded A. Excluding incomplete sessions can bias time comparisons; sample is small and success-conditioned.

### Descriptive Secondary Metrics (all 10 recorded sessions per condition)

| Measure | A | B |
|---|---:|---:|
| Questions completed (total / planned) | 50/50 | 44/50 |
| First-try correct (total) | 43 | 32 |
| Wrong attempts (total) | 9 | 17 |
| Unintended activations (total) | 1 | 10 |
| Tracking interruptions (total) | 0 | 11 |
| Navigation attempts (total) | 56 | 66 |
| Ease rating median (available n=9 each) | 5 | 3 |

*Note: Secondary counts are descriptive only (not separate ANOVAs). The 3 incomplete B sessions reduced question exposure, so raw first-try totals must not be treated as recognition accuracy.*

### Updated Nielsen's Ten Heuristics (Scale: 0–4)

| Heuristic | Severity | Evidence / Recommended Action |
|---|---:|---|
| Visibility of status | 1 | Status/tracking indicators exist; make camera interruption and recovery instructions prominent. |
| Match with real world | 2 | Familiar apple/book/cup prompts; replace developer wording (e.g., "not sent to backend") with child-friendly cues. |
| User control and freedom | 2 | Home and reset exist; add explicit resume/restart for partially finished sessions. |
| Consistency and standards | 3 | Clickable reference cards look like scoring controls but only preview answers; separate previews from real input. |
| Error prevention | 2 | Replay/readiness guards exist; B recorded 10 unintended actions. Investigate triggers and test rearming. |
| Recognition rather than recall | 2 | Tutorial/labels exist; thumb direction and rearm require recall. Add in-game visual reminder. |
| Flexibility and efficiency | 3 | Manual and touchless paths exist, but B was slower and 3 B sessions did not finish. Improve speed/reliability. |
| Aesthetic/minimal design | 2 | Earlier inspection found primary buttons below fold. Prioritize game actions and collapse diagnostics. |
| Error recovery | 3 | B had 11 tracking interruptions and one camera-related failure. Improve recovery and explicit restart/retention guidance. |
| Help and documentation | 2 | Tutorial and startup guide exist; add brief contextual help during feedback. |

---

## 5. Verification & Run Commands (Windows PowerShell, from `phase2/`)

```powershell
.\run tests          # Run full Python unittest suite, React unit tests, and Vite build
.\run all            # Start backend (8765/8766), React UI (5173), YOLO (8767), hand adapter
.\run content-edit   # Start SQLite teacher CRUD API on 127.0.0.1:8771 with edits enabled
.\run open           # Open http://127.0.0.1:5173
```

To run with built-in packs only (bypassing SQLite): set `$env:HCI_CONTENT_DB="off"` before starting `server.py`.

To merge remaining external branches later (Mostafa's `$1`/thumb actions, Ahmed's gaze heatmap), pull them into feature branches, open PRs into the integration branch, resolve any shared-file edits cleanly, and re-run `.\run tests` plus physical hardware checks.
