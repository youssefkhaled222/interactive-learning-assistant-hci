# Little Explorers — Phase IV integration takeover
**15 December 2026 | Youssef Khaled (247637) | Discussion: 20 December 2026**

## Authoritative state
Repository: https://github.com/youssefkhaled222/interactive-learning-assistant-hci
PR #3 https://github.com/youssefkhaled222/interactive-learning-assistant-hci/pull/3 merged into `feature/phase4-integration` at `a8437ec` (owner's screenshot). Personal branch `feature/phase4-ui-ar` ends at `ac63030`. Keep it as a checkpoint. Do not apply P1–P5 again, merge into main, force push, or recreate the project. The original Phase II baseline is `cd70f47` on `feature/real-eye-tracking`. Existing app directory remains `phase2`.

Youssef has completed his standalone frontend implementation. Youssef reports none of the other five members has started their Phase IV implementation yet. Ahmed is the recommended integration lead (Mostafa is the alternative), subject to explicit acceptance and repository permissions. Choose exactly one today. Ramadan remains the backend implementation and schema owner, not the overall merge coordinator. Integration, hardware validation and final evaluation are not complete. At the last reported `git fetch` before the merge, no other Phase IV feature branches were visible on origin. That does not mean teammates have done no local work. Confirm current status with each owner.

| Commit | Contribution |
|---|---|
| 2e064fb | Personalization |
| a2683e3 | AR Explorer Gems |
| db9c8e4 | Guarded navigation consumer |
| fd9add0 | Adaptive guidance |
| ac63030 | Teacher dashboard |

Last Windows pre-merge run: 198 Python + 77 frontend tests passed, 0 failures; production Vite build passed in 1.04 s. Youssef confirmed P1 and P2 physical/visual checks; P3–P5 tests do not establish actual sensor or CRUD integration. A fresh sandbox reconstruction from the 6c1cc72 archive plus all five hash-checked patches independently passed 77 frontend unit tests. No live repository verification beyond the supplied terminal and screenshot is claimed.

## Integrator's first steps (Windows PowerShell)
Use your existing local clone. If no clone exists, clone the repository using your authorized account. Do not run setup on a working environment. Replace the path below with YOUR local repo. Preserve existing uncommitted work; if status is not empty, stop and save it in an appropriate branch/commit before switching. Never reset hard or clean blindly.

```powershell
cd C:\Users\YOURNAME\Projects\interactive-learning-assistant-hci
git status --short
git fetch origin
git branch -r
git switch feature/phase4-integration
# If it does not exist locally, use instead: git switch --track origin/feature/phase4-integration
git pull --ff-only origin feature/phase4-integration
git log -1 --oneline
git merge-base --is-ancestor a8437ec HEAD
if ($LASTEXITCODE -ne 0) { throw 'Expected UI merge not found; inspect history.' }
cd phase2
.\run tests
```

If fresh PC only, run `.\run setup` from phase2 before tests. Baseline expectation at a8437ec: 198 backend, 77 frontend, Vite pass; subsequent valid team changes may increase counts. The test warnings about deliberately rejected BLE events, missing-test-file.task, bad countdown, disconnected WebSocket are expected when suite exits OK. Start `.\run all` then `.\run open` for baseline hand gameplay. Do not launch duplicate camera owners. `.\run help` lists commands. Read `docs/phase4/EVENT_CONTRACT.md` and `EXPERIMENT_PROTOCOL.md` from current repo, plus the updated individual role file in roles/. Old branch/setup and ownership instructions are historical and superseded by this handover.

## Integration workflow
1. Request each teammate's branch, commit, actual diff, tests, real hardware evidence and blockers. Review actual files against `feature/phase4-integration`. Do not assume proposals already exist in code.
2. Have each teammate update their own feature branch safely against the latest integration branch; resolve conflicts collaboratively. Open PRs into `feature/phase4-integration` only. Avoid parallel edits to server.py/engine.py or main.jsx; integrator coordinates both. Review and test each PR; no blind wholesale copying or overwriting working modules. Merge one scoped, tested PR at a time. Keep unready work in draft PRs.
3. Suggested dependency order (adjust to actual delivery): Ramadan's content/context and validated event broker; Mostafa's actions/thumb producers; Ahmed's calibrated gaze and heatmap; Mariam's optional enrolled face/expression cues; connect actual frontend contracts. If a combined PR depends on another, explicitly review dependency first. Do not replace existing hand selection or BLE flow unnecessarily.
4. Run `.\run tests` after each merge and physical checks for affected mode. Record tested commit, commands, hardware, result, known limitations. Check `git status --short` before each change. Keep integration branch runnable. If a merged change causes regression, coordinate a targeted revert PR, not history rewriting.
5. The designated Ahmed/Mostafa integrator owns final frontend wiring and any fixes previously reserved for Youssef, in consultation with module owners. No need to ask Youssef to perform routine merges. He retains his paper and any required individual discussion/approval tasks.

## Frontend compatibility checklist
Actual files in phase2/frontend/src; refer to source, not just this summary.

- Personalization: PersonalizationPanel.jsx, personalization.js, personalization.css. Optional boy/girl/skip; sky/bloom/neutral independent. Preserve local preferences only; no identity/difficulty/score coupling.
- AR: ARObjectOverlay.jsx, arGeometry.js, arMesh.js, arOverlay.css; CameraPreview.jsx and GazeGamePreview.jsx. Uses `object_detection_active === true`, `object_detection_source === 'yolo'`, `detected_objects` entries with `object` apple/cup/book, nonempty string `target_id`, normalized `box` x_min/y_min/x_max/y_max. State receipt and image load must be less than 2500 ms old. Preserve real image rectangle mapping. Existing detector watchdog must clear stale targets even when unrelated state broadcasts keep arriving. Independent frame/state channels can lag; no world-space tracking or exact synchronization claimed. Confirm instructor acceptance.
- Navigation: NavigationPanel.jsx, navigation.js, navigation.css. Broker must emit `phase4.navigation_event = {id,action,source,issued_at_ms}`. Positive safe integer monotonic ID, Unix epoch ms, supported actions confirm/back/next/choice_a/choice_b/skip (pause recognized but not routed), source `mediapipe-hand` or `mediapipe-gaze`. TTL 1000 ms, no future timestamp, ignore initial/reconnect snapshots, reject repeated/out-of-order IDs. Browser requires adult opt-in and connected live backend; gaze requires `backend.gaze_selection.calibrated === true`. Hand onboarding, choice A/B for modes, confirm/next progression, assisted eye calibration. Gameplay menu intents never score; use only existing mode.selected/game.next/game.restart commands. Producers must hold/release/rearm and not emit stale/duplicate inputs. Confirm actual action mappings with Mostafa and Ahmed. No fake sensor events for demonstration.
- Adaptation: AdaptiveGuidancePanel.jsx, adaptation.js, adaptation.css. `phase4.adaptation.hint_emphasis` and `next_emphasis` must be booleans. Opt-in and valid active state required; 1500 ms snapshot freshness, no demo/simulator state. Hint only during unblocked active game, Next only correct feedback with valid pending progression. Broker MUST expire stale underlying sensor cues, as unrelated fresh WebSocket packets do not imply sensor freshness. No raw expression labels shown, no score/difficulty changes, no control rearrangement. Ahmed supplies actual bounded heatmap renderer/format; integrate it, do not count current guidance panel as heatmap.
- CRUD: TeacherDashboard.jsx, teacherApi.js, teacherDashboard.css. Provisional API `http://127.0.0.1:8771/api/questions`. GET `?pack=guest|beginner|advanced`, POST, PATCH `/{id}`, DELETE `/{id}`. GET currently supports array or `{questions:[...]}`. Row id safe alphanumeric/hyphen/underscore, pack, prompt, answer, hint, choices (each of apple/book/cup exactly once), enabled boolean, order_index nonnegative integer. New drafts inactive. Mutations followed by fresh GET; timeout/rejection surfaced, no automatic mutation retry. Current client uses `credentials:'omit'`, JSON content type, no auth headers. Ramadan must agree actual authorization and CORS (Vite localhost/127.0.0.1 as appropriate); adapt transport in teacherApi.js to real contract. Adult confirmation is NOT authentication. Restrict API to loopback; validate server-side; enforce five active questions and transactional pack edits, immutable active-session snapshots and persistence. Test with disposable copy of DB and preserve seeds. Do not demonstrate editing on an active session. If replacement of an active question requires an atomic swap endpoint, implement/agreed with Ramadan rather than bypass validation.

## Physical / end-to-end acceptance
- [ ] Existing hand game completes five questions; correct/wrong feedback and Next/Restart, guest and real BLE profile; no local clicks award points.
- [ ] Themes/avatar, skip/reset and refresh; AR follows actual moving objects, resize, lost targets and camera shutdown; no AR correctness cue.
- [ ] Real thumb navigation progresses one screen per deliberate gesture; hold/release, back and inactive/stale mode tests; physical pinch selection unaffected.
- [ ] Real gaze two-camera calibration and dwell; display actual heatmap with valid sample counts, reject stale and invalid gaze. Confirm gaze navigation not confused with object selection.
- [ ] Actual YOLO tracking and genuine $1 for both object and skeleton trajectories (DollarPy/$P baseline is distinct).
- [ ] Consented adult enrolled identity, unknown/lost identity fallback and stable profile; no parallel face camera ownership. Expression cues only optional guidance, no definitive emotion inference. Test guide removal on expiry/loss.
- [ ] CRUD load/create/update/delete against actual service, rejection of invalid/unauthorized requests, DB restart persistence, content per context and session-snapshot behavior.
- [ ] Complete regression + build from final tested commit; record real hardware evidence with consent. No biometric files or participant data in Git.

## Team / rubric ownership
Mostafa: YOLO tracking (1), $1 object + skeleton (1), thumb navigation producer. Ramadan: content CRUD (2), context service (1), backend integration. Ahmed: gaze heatmap and adaptive interface (2), gaze producer/validation. Mariam: face identification (1), facial expression + adaptive interface (1). Malak: 10 users (1), ANOVA (2), heuristic evaluation (1). Youssef: AR (2) plus frontend contribution to shared criteria. Total 15; this is ownership mapping, not awarded grades.

## Research / deadline
15 Dec: confirm integrator and obtain branch updates, request Prof. Eman's preliminary review. 16 Dec: target integration. 17 Dec: freeze and pilot; 18 Dec: approved study; 19 Dec: results and approval/submission follow-up; 20 Dec: discussion. Targets, not guarantees. If delayed, report actual missing features and consult instructor promptly; no fabricated evidence. Malak leads formal experiments; protocol approval before recruitment. Proposed within-person A old flow with manual Next vs B improved touchless navigation; 5 AB/5 BA, 10 participants, 20 sessions, five questions each; primary session completion time. Keep real raw measurements protected. Record failures, missingness and actual tested commit. Obtain aggregate results, F/df/p/effect size, means/SD, paired uncertainty and heuristic findings. Never treat automated tests as users. All members assist as agreed; handover does not override individual academic obligations.
