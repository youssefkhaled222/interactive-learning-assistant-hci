# Little Explorers — Phase IV team launch

**Date:** 13 December 2026 | **Final discussion:** Sunday 20 December 2026

Repository: https://github.com/youssefkhaled222/interactive-learning-assistant-hci
Shared integration branch: `feature/phase4-integration` (baseline `c6725d2`). Previous working Phase II remains on `feature/real-eye-tracking` (`cd70f47`). The six short-command helpers were committed on the new branch. This kit is planning documentation, not a feature implementation.

## Team allocation (proposed; confirm with each member tonight)

| Owner | Branch | Scope |
|---|---|---|
| Youssef | `feature/phase4-ui-ar` | UI, theme/avatar, AR overlay, navigation consumer |
| Malak | `feature/phase4-evaluation` | 10-user experiment, ANOVA, heuristics, evidence |
| Mostafa | `feature/phase4-actions` | YOLO, pinch reliability, genuine $1 object/skeleton recognition, thumb input |
| Mohamed Ramadan | `feature/phase4-context-crud` | CRUD, context service, backend event integration, session metrics; proposed backend integration coordinator |
| Ahmed | `feature/phase4-gaze` | Two-camera gaze, heatmap, adaptive layout signals, gaze navigation |
| Mariam | `feature/phase4-face` | Optional enrolled-user identification and expression cues, shared face-camera cooperation |

All help recruit/test participants. Each owner tests and documents their own component; integration coordinator reviews targeted PRs, not a blanket merge. Youssef owns shared frontend entry-point integration; Ramadan owns shared backend ingress and engine integration. Do not give the entire remaining workload to either person. Ahmed and Mariam must agree on one face-camera owner; Mostafa must not open camera 0 while YOLO owns it. Confirm that equipment and workload are realistic today.

## Branch workflow

After this documentation has been published to the shared branch, from an existing checkout:

```powershell
git fetch origin
git status --short
# Stop if there are uncommitted changes; preserve them before switching.
git switch -c YOUR_BRANCH origin/feature/phase4-integration
```

On a new Windows PC, clone `feature/phase4-integration` then make your own branch. Use `phase2/.\run setup` only if the PC is fresh (in PowerShell: `cd phase2` then `.\run setup`). Existing installations: do not reinstall without a reason. Run `cd phase2` then `.\run tests` before and after code changes. `.\run all` starts the verified hand game; `.\run bluetooth` starts BLE separately; `.\run pose` needs free camera 0 and local consented templates. See `phase2/DISCUSSION_QUICKSTART.md`.

Commit scoped files, check `git diff --cached --check`, push your own branch and open a PR **into `feature/phase4-integration`**, not main. No force pushes, raw participant data, biometric templates, personal identifiers, model binaries, node_modules, virtual environments or secrets. Don't apply old patches. Keep old phase branch untouched. Report exact commit, commands, observed results, limitations, and pending integration changes.

## Official rubric coverage (15 marks)

| Criterion | Marks | Owner |
|---|---:|---|
| Context-based content CRUD | 2 | Ramadan + Youssef (teacher UI) |
| Context-aware service from scenario | 1 | Ramadan, Youssef |
| Display AR object | 2 | Youssef |
| YOLO object detection/tracking | 1 | Mostafa |
| $1 action recognition for object and skeleton | 1 | Mostafa |
| Face identification/UserID | 1 | Mariam |
| Facial expression monitoring/adaptive interface | 1 | Mariam + Youssef |
| Gaze tracking heatmap/adaptive interface | 2 | Ahmed + Youssef |
| Experiments for 10 users | 1 | Malak + all |
| ANOVA results | 2 | Malak |
| Heuristic evaluation analysis | 1 | Malak + reviewers |

Source: provided CS484 Fall 2026 Phase IV grading form, page 1. Attendance signatures before discussion; confirm six-member form layout, submission format, exact session time and individual/team paper rule on Moodle/with instructor. Email: IEEE Overleaf paper (dataset, experiments, experimental results, system performance) needs Prof. Eman's approval next week; do not invent results.

## Schedule and gates

- Dec 13–14: review scope, confirm $1/AR expectations, consent/participant eligibility, paper review timing, hardware ownership and experimental conditions with staff. Start parallel work.
- Dec 15–16: runnable component demos, small PRs, contract review, first real gaze hardware test; reserve time for camera issues.
- Dec 17: integration freeze, full regression, hardware rehearsal, pilot study (pilot data kept separate).
- Dec 18: approved 10-user experiment and heuristic reviews. Start earlier if stable and approved.
- Dec 19: analyze real results, finish paper/approval and submission, rehearse with exact tested commit.
- Dec 20: final discussion. No fake data; if a requirement fails, report it honestly and prioritize demonstrated rubric coverage.

**Known baseline:** 198 Python tests + 22 React tests and successful build recorded in Phase II; original hand gameplay 5/5, BLE working on original laptop, DollarPy offline 9/10 on earlier dataset. Separate Pilot2 dataset 1/2; do not conflate. YOLO CPU experiment 2.5 to 10.88 FPS on Mostafa's laptop (model and image size both changed; short-run throughput not latency). Pinch still unreliable there; original laptop worked. Gaze implementation is present but physical validation remains pending. Counts and hardware must be rechecked after modifications.

Read `EVENT_CONTRACT.md` for proposed interfaces, `EXPERIMENT_PROTOCOL.md` for study plan, and your handoff in `handoffs/`. Contracts are proposals to implement, not features already supported by baseline.
