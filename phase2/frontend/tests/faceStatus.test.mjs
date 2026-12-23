import test from 'node:test';
import assert from 'node:assert/strict';
import { summarizeFaceStatus, faceCheckDetails } from '../src/faceStatus.js';

test('offline or missing backend reports waiting state safely', () => {
  const res = summarizeFaceStatus(null, { connected: false, adaptiveEnabled: false });
  assert.equal(res.visitKind, 'offline');
  assert.equal(res.visitBadge, 'Offline');
  assert.equal(res.cueText, 'unknown');
});

test('returning enrolled face user shows returning learner badge and surface cue', () => {
  const backend = {
    user_id: 'learner_01',
    pack_title: 'Beginner',
    status: 'Enrolled face profile loaded: Beginner',
    phase4: {
      identity_source: 'face',
      expression: { cue: 'frown', score: 0.78 },
      adaptation: { hint_emphasis: true, next_emphasis: false },
    },
  };
  const res = summarizeFaceStatus(backend, {
    connected: true,
    adaptiveEnabled: true,
    guidance: { hint: true, next: false },
  });
  assert.equal(res.visitKind, 'returning_face');
  assert.equal(res.visitBadge, 'Returning learner');
  assert.match(res.visitLabel, /learner_01/);
  assert.match(res.visitLabel, /visited before/);
  assert.equal(res.profileText, 'learner_01 · Beginner');
  assert.equal(res.sourceText, 'Face ID');
  assert.equal(res.cueText, 'frown (0.78)');
  assert.equal(res.adaptationText, 'Active: Hint emphasis highlighted');
});

test('unknown face maps to unrecognized guest mode without claiming prior enrollment', () => {
  const backend = {
    user_id: 'guest',
    pack_title: 'Guest',
    status: 'Unknown face: guest content loaded',
    phase4: {
      identity_source: 'guest',
      expression: { cue: 'unknown', score: null },
      adaptation: { hint_emphasis: false, next_emphasis: false },
    },
  };
  const res = summarizeFaceStatus(backend, { connected: true, adaptiveEnabled: true });
  assert.equal(res.visitKind, 'unrecognized_face');
  assert.equal(res.visitBadge, 'New / Guest');
  assert.match(res.visitLabel, /Unrecognized face/);
  assert.equal(res.cueText, 'unknown');
  assert.equal(res.adaptationText, 'Guidance On — normal layout');
});

test('sad, cry, and surprised cues display safely while unknown/invalid cues fail closed', () => {
  for (const cue of ['sad', 'cry', 'surprised']) {
    const res = summarizeFaceStatus({
      user_id: 'learner_01',
      pack_title: 'Beginner',
      phase4: { identity_source: 'face', expression: { cue, score: 0.64 } },
    }, { connected: true, adaptiveEnabled: false });
    assert.equal(res.cueText, `${cue} (0.64)`);
  }
  const invalid = summarizeFaceStatus({
    user_id: 'guest',
    pack_title: 'Guest',
    phase4: { identity_source: 'guest', expression: { cue: 'angry', score: 1.5 } },
  }, { connected: true, adaptiveEnabled: false });
  assert.equal(invalid.cueText, 'unknown');
});

test('invalid expression cues or out-of-range scores fail closed to unknown', () => {
  const backend = {
    user_id: 'guest',
    pack_title: 'Guest',
    phase4: {
      identity_source: 'guest',
      expression: { cue: 'angry', score: 1.5 },
    },
  };
  const res = summarizeFaceStatus(backend, { connected: true, adaptiveEnabled: false });
  assert.equal(res.cueText, 'unknown');
  assert.match(res.adaptationText, /Guidance Off/);
});

test('simulator mode is clearly flagged and pauses live adaptation text', () => {
  const backend = {
    user_id: 'learner_01',
    pack_title: 'Beginner',
    demo_mode: true,
    phase4: {
      identity_source: 'face',
      expression: { cue: 'smile', score: 0.9 },
      adaptation: { hint_emphasis: false, next_emphasis: true },
    },
  };
  const res = summarizeFaceStatus(backend, { connected: true, adaptiveEnabled: true });
  assert.equal(res.demoMode, true);
  assert.equal(res.adaptationText, 'Guidance paused (simulated event)');
});

test('faceCheckDetails shows Face Recognized for returning enrolled learner', () => {
  const backend = {
    user_id: 'learner_01',
    pack_title: 'Beginner pack',
    status: 'Enrolled face profile loaded: Beginner pack',
    phase4: {
      identity_source: 'face',
      expression: { cue: 'smile', score: 0.88 },
      adaptation: { hint_emphasis: false, next_emphasis: false },
    },
  };
  const res = faceCheckDetails(backend, { connected: true, adaptiveEnabled: true });
  assert.equal(res.recognized, true);
  assert.equal(res.title, 'Face Recognized!');
  assert.match(res.subtitle, /entered before/);
  assert.equal(res.cueText, 'smile (0.88)');
});

test('faceCheckDetails shows unrecognized guest message for unknown face', () => {
  const backend = {
    user_id: 'guest',
    pack_title: 'Guest',
    status: 'Unknown face: guest content loaded',
    phase4: {
      identity_source: 'guest',
      expression: { cue: 'neutral', score: 0.91 },
    },
  };
  const res = faceCheckDetails(backend, { connected: true, adaptiveEnabled: false });
  assert.equal(res.recognized, false);
  assert.equal(res.title, 'Face Not Recognized Yet');
  assert.match(res.subtitle, /Guest mode/);
});

test('summarizeFaceStatus shows Not Recognized Yet for guest before Start Learning, and recognizes returning enrolled face', () => {
  const guestBackend = {
    user_id: 'guest',
    pack_title: 'Guest',
    phase4: {
      identity_source: 'guest',
      expression: { cue: 'neutral', score: 0.72 },
      adaptation: { hint_emphasis: false, next_emphasis: false },
    },
  };
  const guestRes = summarizeFaceStatus(guestBackend, {
    connected: true,
    adaptiveEnabled: true,
    faceCheckStarted: false,
  });
  assert.equal(guestRes.visitKind, 'waiting_start');
  assert.equal(guestRes.visitBadge, 'Not Recognized Yet');
  assert.match(guestRes.visitLabel, /press Start Learning/i);
  assert.equal(guestRes.cueText, 'neutral (0.72)');

  const returningBackend = {
    user_id: 'learner_01',
    pack_title: 'Beginner pack',
    status: 'Enrolled face profile loaded: Beginner pack',
    phase4: {
      identity_source: 'face',
      expression: { cue: 'smile', score: 0.85 },
      adaptation: { hint_emphasis: false, next_emphasis: false },
    },
  };
  const retRes = summarizeFaceStatus(returningBackend, {
    connected: true,
    adaptiveEnabled: true,
    faceCheckStarted: false,
  });
  assert.equal(retRes.visitKind, 'returning_face');
  assert.equal(retRes.visitBadge, 'Returning learner');

  const unrecLive = summarizeFaceStatus(guestBackend, {
    connected: true,
    adaptiveEnabled: false,
    faceCheckStarted: false,
    faceService: { online: true, face_visible: true, unrecognized_face_visible: true, active_user_id: null },
  });
  assert.equal(unrecLive.visitKind, 'unrecognized_face');
  assert.equal(unrecLive.visitBadge, 'Unrecognized');
  assert.match(unrecLive.visitLabel, /Start Learning/);
});

test('faceCheckDetails handles live face service new vs recognized learner', () => {
  const backendGuest = {
    user_id: 'guest',
    pack_title: 'Guest',
    phase4: { identity_source: 'guest', expression: { cue: 'neutral', score: 0.7 } },
  };
  const newRes = faceCheckDetails(backendGuest, {
    connected: true,
    faceService: { online: true, face_visible: true, sample_count: 5, required_samples: 5, ready_to_enroll: true, active_user_id: null },
  });
  assert.equal(newRes.recognized, false);
  assert.equal(newRes.title, 'Face Not Recognized Yet');

  const recRes = faceCheckDetails(backendGuest, {
    connected: true,
    faceService: { online: true, face_visible: true, sample_count: 5, required_samples: 5, ready_to_enroll: true, active_user_id: 'learner_03' },
  });
  assert.equal(recRes.recognized, true);
  assert.equal(recRes.title, 'Face Recognized!');
  assert.match(recRes.profileText, /learner_03/);
});
