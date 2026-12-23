> Historical proposal, not proof of implementation. START_HERE.md describes the current P5 frontend expectations and supersedes old ownership or unsupported actions (Pause is not routed).

# Phase IV shared integration contract — proposal v1

Based on source inspected at `c6725d2`: `phase2/backend/sensor_events.py`, `ui_commands.py`, `engine.py`, `object_tracking.py`, `server.py`, `gaze_dwell.py`, and React `main.jsx` / `CameraPreview.jsx`. This document does not change those files. Agree on schema before implementation; Ramadan owns backend wiring; designated Ahmed/Mostafa lead coordinates remaining shared UI wiring. Component owners write their modules and tests. Submit interface changes explicitly.

## Preserve current contract

TCP newline-delimited JSON on localhost 8765; ACK `{ "ok": true }` or error. WebSocket localhost 8766 broadcasts `{ "type": "state", "payload": {...} }`. Browser commands: `{ "type":"command", "action":"mode.selected", "payload":{"mode":"gesture"} }`, `game.next`, `game.restart`. Existing browser allow-list must continue rejecting raw `game.select`, identity, camera and sensor events. Source labels are not cryptographic authentication; local classroom prototype only. YOLO preview HTTP 8767, face calibration HTTP 8770, Vite 5173. Keep existing keys and behavior, extend additively.

Existing `objects.detected` carries `active`, `detections` (class, confidence, normalized `box` with x_min/y_min/x_max/y_max). Tracker adds stable temporary `target_id` in `detected_objects` state. Current classes apple/book/cup. `hand.pointer` carries x/y normalized **object image** coordinates, pinching and frame_sequence. `gaze.point` carries calibrated x/y **object image** coordinates and frame_sequence. Do NOT repurpose those coordinates as viewport positions. Game scoring remains in backend gate + Engine.

## Proposed new sensor events (strict validation at broker)

All use `type`, `source`, required fields below; reject unknown fields, wrong types, nonfinite values. Numeric coordinates [0,1]. Each producer is responsible for real hardware input, and clearly label simulations. Add tests for malformed/replayed events. No raw images in TCP/WS. Sequence numbers positive, tracked per source with reset after reconnect/expiry; broker generates its own monotonic navigation IDs.

| Type | Required fields | Producer | Consumer |
|---|---|---|---|
| `action.recognized` | `channel`: `object` or `skeleton`; `name`: `circle` or `zigzag` (agreed template labels); `score`: number [0,1] similarity; `frame_sequence`: integer; `target_id`: string for object, null for skeleton | Mostafa | Backend status, evaluation; does not score game |
| `navigation.intent` | `action`: `confirm`, `back`, `pause`, `next`, `choice_a`, `choice_b`, `skip`; `frame_sequence`: integer | Mostafa (`mediapipe-hand`) or Ahmed (`mediapipe-gaze`) | Broker validates and emits one-shot navigation state |
| `gaze.screen_point` | `x`, `y`: normalized viewport or both null; `calibrated`: bool; `frame_sequence`: integer | Ahmed, trusted local gaze adapter after mapping | Heatmap and navigation support, never directly an object selection |
| `face.identified` | `user_id`: enrolled pseudonymous ID or null for unknown; `frame_sequence`: integer | Mariam | Context resolver, debounced identity; enrollment and recognition opt-in, no raw biometrics |
| `expression.observed` | `cue`: `smile`, `frown`, `neutral`, `unknown`; `score`: number [0,1] if known, null otherwise; `frame_sequence`: integer | Mariam | Adaptive guidance; uncertain visible cue, not inferred emotion as fact |

Proposed example:

```json
{"type":"navigation.intent","source":"mediapipe-hand","action":"next","frame_sequence":42}
```

Navigation must require intentional hold and release/rearm, no repeated actions for a held gesture. Reject incompatible mode, stale tracking, duplicate/out-of-order sequence, unsupported action. For onboarding before a mode is selected, permit guarded hand navigation only, or adult setup; eye calibration comes before eye navigation. Backend projects a unique `navigation_event` with `id`, `action`, `source`, `issued_at_ms`; UI ignores the initial snapshot/reconnect replay and consumes each ID once (only recent event, e.g. 1s TTL), only if action valid on current screen. `next` uses existing `game.next` command when awaiting_next; `back/pause/confirm` and selection options are local navigation actions, never fake game answers. Give clear on-screen feedback for recognized navigation. Gaze selectable controls should have dwell/rearm and be visibly separated from object selection; do not count ordinary glances. Ahmed and the designated integration lead agree how screen target rectangles are communicated to the trusted gaze service, and document mapping/geometry. If integration of dynamic gaze targets is not ready, use fixed screen zones for a limited demo and document limitation; never simulate success.

## Proposed state additions

Keep existing question/score/readiness/pack fields. New `phase4` object can contain: `identity_source` (`guest`, `ble`, `face`), `expression` (`cue`, `score`), `adaptation` (`hint_emphasis`, `next_emphasis`, `reason`), `last_action` (`channel`, `name`, `score`, `target_id`), `navigation_event` (above, or null), `gaze_heatmap` (bounded aggregated grid + sample count, calibration status). Field defaults neutral; missing fields must not crash old UI. No face images, raw face embeddings, full participant identifiers or unbounded gaze arrays in state. Heatmap should aggregate valid calibrated samples per screen/session and keep dimensions + sample count; distinguish invalid/lost tracking. Do not claim precision without physical calibration evidence.

Identity policy: explicitly chosen Guest or enrolled face identification is opt-in. No arbitrary person recognition or inferred gender. Use only locally consented adult demo enrollments unless instructor/guardian-approved child protocol exists. For known enrolled ID map to level; stable BLE and face detections must not repeatedly reset a session. Suggested precedence: explicit user choice/locked current session > confirmed face enrollment > verified BLE > Guest; defer automatic profile switch until session boundary or explicit confirmation. Document actual policy and test conflicts/device loss. Do not store gender for identification or difficulty. Personal theme is local preference; offer boy/girl/skip avatar and blue/pink/neutral themes to everyone.

## Content CRUD interface (proposal)

Ramadan implements local SQLite storage and a small loopback-only HTTP API (suggest 8771, check conflicts), with restricted origins, explicit teacher/admin controls, validation and parameterized SQL. Agree with the designated integration lead on endpoints before UI integration:

- `GET /api/questions?pack=guest|beginner|advanced` -> list question rows.
- `POST /api/questions` -> create; `PATCH /api/questions/{id}` -> edit; `DELETE /api/questions/{id}` -> deactivate/delete with safe pack validation.
- Row: id, pack, prompt, answer, hint, choices (apple/book/cup), enabled, order_index. Validate supported classes, nonempty text, unique choices, five-question active packs (can retain extra inactive rows). Use transaction for pack changes; preserve existing five valid seed questions per pack. Reject invalid operations with clear errors. Active session uses immutable snapshot so edits do not change answer mid-game. Persist across restart. Local-only classroom admin workflow is not production authentication; document protection/limits.

## UI and AR boundaries

Youssef implemented the existing `main.jsx` extensions, app-wide CSS, personalization/AR modules and teacher dashboard UI in merged PR #3; remaining shared frontend edits are coordinated by the designated integration lead. Others submit focused components/modules or precise integration notes; no competing edits to main.jsx. AR overlay follows current YOLO target_id and box on the **actual rendered image rectangle**, accounting for `object-fit: contain`, resize, mirroring and letterbox. Hide on stale/lost detection; no synthetic object score. Use visible original 3D mesh or supported course AR technology, confirm instructor acceptance; plain emoji feedback is not automatically AR. Keep assets small and licensed. UI adaptation should consume validated signals and remain reversible; avoid rapid layout changes during selection. Maintain accessible contrast, large controls, no compulsory gender choice.

## Camera ownership and performance

YOLO owns object camera 0 and publishes frames; hand tracker consumes its raw frames. Do not launch another capture on that camera. Mostafa's Pose can use a separate camera or separate demo session; do not pretend concurrent integration. Ahmed owns the face camera (usually 1). Mariam coordinates face processing from same captured frames via agreed local frame provider or shared module, not a second VideoCapture on camera 1. If simultaneous use fails, demonstrate modes separately and disclose. Test YOLO11n/416 against actual supported objects before changing default; preserve fallback YOLO11s/640. Browser snapshot polling currently 400ms; improve carefully with no overlapping requests and stale-frame recovery. Pinch fixes must preserve fresh target identity, release/rearm, correct-score logic and reject ambiguous targets. No blanket threshold lowering.

## Acceptance evidence

Each feature: real input where required, exact commit/command, result and limitations, tests for negative cases. Never count simulated sensor events as hardware proof. Baseline tests plus new focused tests; hardware tests on discussion machine. Malak collects real approved participant measurements only after protocol approval and feature freeze. No actual user data or biometric/gesture samples in Git; use anonymized aggregates and consented local storage. Log event provenance and run IDs; avoid fabricated experiment rows.
