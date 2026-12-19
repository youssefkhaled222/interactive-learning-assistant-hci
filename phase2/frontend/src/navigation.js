// Phase IV proposal v1 consumer. The broker, not the browser, validates hardware.
export const NAV_TTL_MS = 1000;
const ACTIONS = new Set(['confirm','back','pause','next','choice_a','choice_b','skip']);
const SOURCES = new Set(['mediapipe-hand','mediapipe-gaze']);
export function freshIntent(event, now = Date.now()) {
  return Number.isSafeInteger(event?.id) && event.id > 0 &&
    ACTIONS.has(event.action) && SOURCES.has(event.source) &&
    Number.isSafeInteger(event.issued_at_ms) && event.issued_at_ms > 0 &&
    Number.isFinite(now) && now >= event.issued_at_ms && now - event.issued_at_ms < NAV_TTL_MS;
}
// Called for every state packet, not on screen changes. Initial snapshot is
// never an action; remember monotonic IDs even for expired/unsupported packets.
export function createNavigationGate() {
  let initial = true, highId = 0, lastIssued = 0, lastIssuedId = 0;
  return {
    beginConnection() { initial = true; highId = 0; },
    receive(state, now = Date.now()) {
      const event = state?.phase4?.navigation_event;
      const first = initial;
      initial = false;
      if (!Number.isSafeInteger(event?.id) || event.id <= highId) return null;
      highId = event.id;
      if (!freshIntent(event, now)) return null;
      // Retain the last valid time/ID across reconnects, even if the initial
      // snapshot has no intent. Server restart with newer timestamp is allowed.
      if (event.issued_at_ms < lastIssued ||
          (event.issued_at_ms === lastIssued && event.id <= lastIssuedId)) return null;
      lastIssued = event.issued_at_ms; lastIssuedId = event.id;
      if (first || state.demo_mode === true || state.event_source === 'simulator') return null;
      return { id:event.id, action:event.action, source:event.source, issued_at_ms:event.issued_at_ms };
    }
  };
}
// Pure screen policy. Returns only a known UI action; never game.select.
export function navigationRoute(event, context, now = Date.now()) {
  if (!freshIntent(event, now) || !context?.enabled || !context.connected ||
      !context.backend || context.socketError || context.demo) return null;
  const {screen, backend, feedbackType, pending, mode} = context;
  const a = event.action;
  const onboarding = ['welcome','mode'].includes(screen);
  const expected = onboarding || screen === 'hand' || backend.mode === 'gesture'
    ? 'mediapipe-hand' : backend.mode === 'gaze' ? 'mediapipe-gaze' : null;
  if (event.source !== expected || (event.source === 'mediapipe-gaze' &&
      backend.gaze_selection?.calibrated !== true)) return null;
  if (!onboarding && ['hand','eye'].includes(mode) &&
      backend.mode !== (mode === 'hand' ? 'gesture' : 'gaze')) return null;
  const advance = a === 'confirm' || a === 'next';
  switch (screen) {
    case 'welcome':
      if (advance) return 'start';
      return {choice_a:'cycle-avatar', choice_b:'cycle-theme', skip:'skip-avatar'}[a] || null;
    case 'mode':
      return {choice_a:'choose-hand',choice_b:'choose-eye',back:'home'}[a] || null;
    case 'hand':
      if (backend.mode !== 'gesture') return null;
      return advance ? 'setup' : a === 'back' ? 'mode' : null;
    case 'eye': return null; // adult-assisted calibration must not be bypassed
    case 'camera':
      return advance ? 'open-game' : a === 'back' ? 'tutorial' : null;
    case 'feedback':
      if (!advance || pending) return null;
      if (feedbackType === 'correct' && (backend.completed || backend.awaiting_next)) return 'feedback-next';
      if (feedbackType === 'incorrect' && !backend.completed && !backend.awaiting_next) return 'feedback-next';
      return null;
    case 'results':
      if (!backend.completed) return null;
      return advance ? 'restart' : a === 'back' ? 'home' : null;
    default: return null; // gameplay selections remain exclusively backend-owned
  }
}
export function navigationHint(screen) {
  return ({welcome:'Confirm: start · Choice A: change character · Choice B: change color · Skip: no character',
    mode:'Choice A: hand · Choice B: eyes · Back: home',
    hand:'Confirm: continue · Back: modes', eye:'Ask a grown-up to finish eye calibration.',
    camera:'Confirm: open game · Back: tutorial', game:'Point and pinch or use calibrated gaze to find an object. Navigation does not select answers.',
    feedback:'Confirm or Next: continue', results:'Confirm: play again · Back: home'})[screen] || '';
}
