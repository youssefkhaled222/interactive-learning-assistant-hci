const VALID_CUES = new Set(['smile', 'sad', 'cry', 'frown', 'surprised', 'neutral', 'unknown']);

/**
 * Summarize Phase IV face-identification, returning-learner status,
 * uncertain surface expression cues, and adaptive guidance state for display.
 * Pure read-only view helper; never mutates state or fabricates detections.
 */
export function summarizeFaceStatus(backend, options = {}) {
  const {
    connected = false,
    adaptiveEnabled = false,
    guidance = null,
    faceCheckStarted = true,
    faceService = null,
  } = options;

  if (!connected || !backend || typeof backend !== 'object') {
    return {
      visitKind: 'offline',
      visitBadge: 'Offline',
      visitLabel: 'Waiting for backend connection',
      profileText: 'Waiting…',
      sourceText: 'Offline',
      cueText: 'unknown',
      adaptationText: adaptiveEnabled ? 'Guidance On (offline)' : 'Guidance Off',
      backendStatus: '',
      demoMode: false,
    };
  }

  const backendRecognizedFace = (
    backend.phase4?.identity_source === 'face'
    && typeof backend.user_id === 'string'
    && backend.user_id.trim()
    && backend.user_id.trim() !== 'guest'
  );
  const liveFaceActive = faceService?.online
    ? (typeof faceService.active_user_id === 'string' && faceService.active_user_id.trim() ? faceService.active_user_id.trim() : null)
    : undefined;
  const recognizedBeforeStart = backendRecognizedFace && liveFaceActive !== null;

  if (!faceCheckStarted && !recognizedBeforeStart) {
    const exprPre = backend.phase4?.expression && typeof backend.phase4.expression === 'object'
      ? backend.phase4.expression
      : {};
    const preCue = VALID_CUES.has(exprPre.cue) ? exprPre.cue : 'unknown';
    const preScore = exprPre.score;
    const preHasScore = preCue !== 'unknown' && typeof preScore === 'number' && Number.isFinite(preScore) && preScore >= 0 && preScore <= 1;
    const seesUnrecognized = Boolean(faceService?.online && (faceService.unrecognized_face_visible || (faceService.face_visible && !faceService.active_user_id)));
    return {
      visitKind: seesUnrecognized ? 'unrecognized_face' : 'waiting_start',
      visitBadge: seesUnrecognized ? 'Unrecognized' : 'Not Recognized Yet',
      visitLabel: seesUnrecognized
        ? 'Unrecognized face — press Start Learning to check & register'
        : 'No face recognized yet — press Start Learning to check your face',
      profileText: 'Not checked yet · Guest',
      sourceText: seesUnrecognized ? 'MediaPipe -> Unrecognized' : 'Waiting for Start Learning',
      cueText: preHasScore ? `${preCue} (${preScore.toFixed(2)})` : preCue,
      adaptationText: adaptiveEnabled ? 'Guidance On — waiting for Start Learning' : 'Guidance Off',
      backendStatus: '',
      demoMode: false,
    };
  }

  const userId = typeof backend.user_id === 'string' && backend.user_id.trim()
    ? backend.user_id.trim()
    : 'guest';
  const packTitle = typeof backend.pack_title === 'string' && backend.pack_title.trim()
    ? backend.pack_title.trim()
    : 'Guest';
  const backendStatus = typeof backend.status === 'string' ? backend.status.trim() : '';
  const statusLower = backendStatus.toLowerCase();

  const phase4 = backend.phase4 && typeof backend.phase4 === 'object' ? backend.phase4 : {};
  const rawSource = typeof phase4.identity_source === 'string' ? phase4.identity_source : 'guest';
  const identitySource = rawSource === 'face' || rawSource === 'ble' ? rawSource : 'guest';
  const demoMode = backend.demo_mode === true || backend.event_source === 'simulator';

  let visitKind = 'guest';
  let visitBadge = 'New / Guest';
  let visitLabel = 'Guest mode — not enrolled yet';
  let sourceText = 'Guest';

  if (identitySource === 'face' && userId !== 'guest') {
    visitKind = 'returning_face';
    visitBadge = 'Returning learner';
    visitLabel = `Enrolled face recognized (${userId}) — visited before`;
    sourceText = 'Face ID';
  } else if (identitySource === 'ble' && userId !== 'guest') {
    visitKind = 'ble';
    visitBadge = 'BLE profile';
    visitLabel = `Enrolled BLE device (${userId})`;
    sourceText = 'BLE';
  } else if (statusLower.includes('unknown face') || statusLower.includes('face not identified')) {
    visitKind = 'unrecognized_face';
    visitBadge = 'New / Guest';
    visitLabel = 'Unrecognized face — not enrolled yet (Guest mode)';
    sourceText = 'Face camera -> Guest';
  }

  const expr = phase4.expression && typeof phase4.expression === 'object' ? phase4.expression : {};
  const cue = VALID_CUES.has(expr.cue) ? expr.cue : 'unknown';
  const score = expr.score;
  const hasScore = cue !== 'unknown' && typeof score === 'number' && Number.isFinite(score) && score >= 0 && score <= 1;
  const cueText = hasScore ? `${cue} (${score.toFixed(2)})` : cue;

  const adaptation = phase4.adaptation && typeof phase4.adaptation === 'object' ? phase4.adaptation : {};
  let adaptationText = 'Guidance Off (turn on above to adapt UI)';
  if (adaptiveEnabled) {
    if (demoMode) {
      adaptationText = 'Guidance paused (simulated event)';
    } else if (guidance?.hint) {
      adaptationText = 'Active: Hint emphasis highlighted';
    } else if (guidance?.next) {
      adaptationText = 'Active: Next button emphasis highlighted';
    } else if (adaptation.hint_emphasis === true) {
      adaptationText = 'Cue ready: Hint emphasis during question';
    } else if (adaptation.next_emphasis === true) {
      adaptationText = 'Cue ready: Next emphasis after correct answer';
    } else {
      adaptationText = 'Guidance On — normal layout';
    }
  }

  return {
    visitKind,
    visitBadge,
    visitLabel,
    profileText: `${userId} · ${packTitle}`,
    sourceText,
    cueText,
    adaptationText,
    backendStatus,
    demoMode,
  };
}

/**
 * Build screen-level Face Recognition Check details shown when pressing Start Learning.
 * Pure view helper; does not grant access or infer unverified identity.
 */
export function faceCheckDetails(backend, options = {}) {
  const { faceService = null } = options;
  const summary = summarizeFaceStatus(backend, { ...options, faceCheckStarted: true });

  if (summary.visitKind === 'offline' && !faceService?.online) {
    return {
      ...summary,
      icon: '⏳',
      title: 'Waiting for Face Recognition Service',
      subtitle: 'Connect the backend and face monitor, or continue to modes as Guest.',
      recognized: false,
    };
  }

  const liveFaceId = faceService?.online && typeof faceService.active_user_id === 'string' && faceService.active_user_id.trim()
    ? faceService.active_user_id.trim()
    : null;
  const liveSaysNoMatch = faceService?.online === true && liveFaceId === null;

  if (!liveSaysNoMatch && (summary.visitKind === 'returning_face' || liveFaceId)) {
    const profileLabel = liveFaceId && summary.visitKind !== 'returning_face'
      ? `${liveFaceId} · Beginner pack`
      : summary.profileText;
    return {
      ...summary,
      visitKind: 'returning_face',
      visitBadge: 'Returning learner',
      profileText: profileLabel,
      sourceText: 'Face ID',
      icon: '✅',
      title: 'Face Recognized!',
      subtitle: `Welcome back (${profileLabel}). This learner has entered before.`,
      recognized: true,
    };
  }

  if (summary.visitKind === 'ble' && !faceService?.online) {
    return {
      ...summary,
      icon: '🔵',
      title: 'BLE Learner Profile Active',
      subtitle: `Enrolled device recognized (${summary.profileText}).`,
      recognized: true,
    };
  }

  if (faceService?.online) {
    if (!faceService.face_visible) {
      return {
        ...summary,
        visitKind: 'unrecognized_face',
        visitBadge: 'No Face Visible',
        profileText: 'guest · Guest',
        sourceText: 'Face camera',
        icon: '📷',
        title: 'No Face Detected Yet',
        subtitle: 'Look at the face camera — no face is visible or recognized yet.',
        recognized: false,
      };
    }
    if (!faceService.ready_to_enroll) {
      const count = faceService.sample_count ?? 0;
      const needed = faceService.required_samples ?? 5;
      return {
        ...summary,
        visitKind: 'unrecognized_face',
        visitBadge: 'Checking Face',
        profileText: 'guest · Guest',
        sourceText: 'Face camera',
        icon: '🔎',
        title: 'Scanning Face…',
        subtitle: `Checking if this face entered before (${count}/${needed} samples). Hold still a moment.`,
        recognized: false,
      };
    }
    return {
      ...summary,
      visitKind: 'unrecognized_face',
      visitBadge: 'New / Guest',
      profileText: 'guest · Guest',
      sourceText: 'Face camera -> New',
      icon: '👤',
      title: 'Face Not Recognized Yet',
      subtitle: 'New visitor detected! Enter & save your face so you are recognized next time, or continue as Guest.',
      recognized: false,
    };
  }

  return {
    ...summary,
    icon: '👤',
    title: 'Face Not Recognized Yet',
    subtitle: 'New visitor or no enrolled face in view — continuing in Guest mode.',
    recognized: false,
  };
}
