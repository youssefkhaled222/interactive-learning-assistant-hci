// Phase IV proposal v1: consume broker guidance, never infer emotion or answers.
export const ADAPTATION_SNAPSHOT_TTL_MS = 1500;
const NEUTRAL = Object.freeze({ hint: false, next: false });

export function adaptationForScreen(snapshot, context, now) {
  if (context?.enabled !== true || context.connected !== true || context.socketError ||
      !Number.isFinite(now) || !Number.isFinite(snapshot?.receivedAt) ||
      now < snapshot.receivedAt || now - snapshot.receivedAt >= ADAPTATION_SNAPSHOT_TTL_MS) return NEUTRAL;
  const state = snapshot.state;
  if (!state || state.demo_mode === true || state.event_source === 'simulator') return NEUTRAL;
  const adaptation = state.phase4?.adaptation;
  if (!adaptation || typeof adaptation !== 'object' || Array.isArray(adaptation)) return NEUTRAL;
  // Broker owns sensor confidence, freshness, mode gating, and reason semantics.
  // UI only consumes explicit boolean flags. It never displays raw expression labels.
  const hint = context.screen === 'game' && adaptation.hint_emphasis === true &&
    state.completed !== true && state.awaiting_next !== true && state.input_blocked !== true &&
    typeof state.question?.prompt === 'string' && state.question.prompt.trim().length > 0;
  const next = context.screen === 'feedback' && adaptation.next_emphasis === true &&
    context.pending !== true && context.feedbackType === 'correct' &&
    (state.awaiting_next === true || state.completed === true);
  return { hint, next };
}
