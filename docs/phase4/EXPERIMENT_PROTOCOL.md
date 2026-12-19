# Proposed evaluation protocol — approval required before recruitment/data collection

Owner: Malak. All team members assist. Rubric requires experiments for 10 users, ANOVA results and heuristic analysis. Confirm the exact study design, participant eligibility, recording meaning (numerical records versus video), consent and approval process with Prof. Eman/TA. Adults are a defensible preliminary sample only if approved; do not claim child usability. Children require appropriate guardian consent and institutional approval. No hidden filming or biometric collection for evaluation.

## Research question and conditions

Does an extended touchless-navigation interface change session completion time and usability compared with the Phase II interaction flow? Suggested within-participant two-condition study: A = old touchless object selection with manual Next; B = improved navigation with same game, content and scoring. Keep theme/difficulty, hardware and lighting constant; if testing a bundle of improvements, do not attribute the result to one feature. Alternatively compare hand vs gaze only if both work reliably and instructor approves. Finalize conditions before collecting data. Counterbalance A-B for five participants and B-A for five. Use matched five-question packs and comparable object arrangements. Record exact versions and settings. Pilot first, keep pilot observations separate. No substitution of synthetic logs for participants.

## Procedure

1. Assign P01–P10 pseudonymous IDs, approved consent and eligibility; explain withdrawal. Separate consent records from measurements. No names, faces or raw biometric data in analysis CSV.
2. Explain controls using a standardized tutorial; perform brief practice equally in both conditions. Record order and mode. Do not count setup or practice as gameplay time unless the approved metric explicitly includes it.
3. Start timer at first prompt visible and interaction ready; end at results screen after five questions. Record completion status, questions completed, correct first attempts, wrong attempts, unintended activations, tracking interruptions, navigation attempts, duration and a 1–5 ease rating after each condition. Count interrupted/failed attempts consistently; report failures and reasons. Use a fixed pre-agreed timeout (proposed 300 seconds) and an approved analysis rule rather than inventing completion times.
4. Repeat second condition after brief reset. Log exact tested commit, hardware and order. No participant records in Git; only anonymized aggregates and code.
5. Conduct separate expert heuristic reviews using Nielsen's 10 heuristics; rate each issue 0–4, record evidence, screen, rationale, fix and owner. Distinguish expert evaluation from participant results.

## Analysis

Primary outcome: participant-level session completion time (seconds). For a two-condition within-subject design, repeated-measures ANOVA uses paired observations; F equals paired t squared for two levels. Report means, SD, sample counts, F, degrees of freedom, p, effect size and uncertainty. Evaluate missingness/failed trials, inspect paired differences and outliers; a small sample limits inference. Report completion rate and failures separately; don't silently drop unsuccessful sessions. Do not treat 100 question attempts as 100 independent users. For ordinal ease rating and count measures use descriptive summaries and appropriately justified paired analysis; do not blindly ANOVA everything. If more conditions are approved, adapt the model and assumptions before analysis. No p-values until genuine measurements exist.

## Deliverables

- Approved protocol, participant instructions and blank collection template.
- Ten participants' real paired sessions, consent kept separately, raw files locally protected.
- Reproducible analysis notebook/script; result tables, plots, limitations.
- Heuristic review with prioritized fixes.
- Anonymized aggregate results for individual IEEE papers; team authors must accurately describe their contribution and shared dataset.

`session_measurements_blank.csv` is deliberately header-only, not collected data. Do not fill in guessed values. A row = one session/condition; 20 planned rows for 10 people. Record failures honestly, including incomplete sessions. Final protocol may revise columns.
