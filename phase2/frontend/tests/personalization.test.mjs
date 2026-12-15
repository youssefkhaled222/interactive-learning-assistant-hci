import test from 'node:test';
import assert from 'node:assert/strict';
import { AVATARS, THEMES, DEFAULT_PREFERENCES, STORAGE_KEY, normalizePreferences, readPreferences, savePreferences } from '../src/personalization.js';
import { feedbackChange, feedbackNextAction, earnedStars } from '../src/gameUiState.js';

function memoryStorage(initial) {
  const map = new Map(initial === undefined ? [] : [[STORAGE_KEY, initial]]);
  return { getItem: key => map.get(key) ?? null, setItem: (key, value) => map.set(key, value) };
}

test('all nine independent avatar/theme combinations are valid', () => {
  for (const avatar of AVATARS) for (const theme of THEMES) {
    assert.deepEqual(normalizePreferences({ avatar, theme }), { avatar, theme });
  }
});
test('missing, malformed or unsupported values default independently', () => {
  for (const input of [undefined, null, [], 42, 'bloom', {}]) assert.deepEqual(normalizePreferences(input), DEFAULT_PREFERENCES);
  assert.deepEqual(normalizePreferences({ avatar: 'unknown', theme: 'bloom' }), { avatar: 'skip', theme: 'bloom' });
  assert.deepEqual(normalizePreferences({ avatar: 'girl', theme: 'purple' }), { avatar: 'girl', theme: 'sky' });
});
test('only appearance keys persist; identity and score are discarded', () => {
  const storage = memoryStorage();
  assert.equal(savePreferences({ avatar: 'boy', theme: 'bloom', user_id: 'learner_01', score: 5 }, storage), true);
  assert.deepEqual(JSON.parse(storage.getItem(STORAGE_KEY)), { avatar: 'boy', theme: 'bloom' });
});
test('saved values survive a new read and skipping avatar preserves theme', () => {
  const storage = memoryStorage();
  savePreferences({ avatar: 'girl', theme: 'sky' }, storage);
  assert.deepEqual(readPreferences(storage), { avatar: 'girl', theme: 'sky' });
  savePreferences({ ...readPreferences(storage), avatar: 'skip' }, storage);
  assert.deepEqual(readPreferences(storage), { avatar: 'skip', theme: 'sky' });
});
test('missing or invalid JSON cannot prevent startup', () => {
  for (const raw of [undefined, 'broken', 'null', '7', '{}']) assert.deepEqual(readPreferences(memoryStorage(raw)), DEFAULT_PREFERENCES);
});
test('blocked or unavailable storage does not throw', () => {
  const denied = { getItem() { throw Error('denied'); }, setItem() { throw Error('denied'); } };
  assert.deepEqual(readPreferences(denied), DEFAULT_PREFERENCES);
  assert.equal(savePreferences(DEFAULT_PREFERENCES, denied), false);
  assert.deepEqual(readPreferences(null), DEFAULT_PREFERENCES);
  assert.equal(savePreferences(DEFAULT_PREFERENCES, null), false);
});
test('reset restores skip/sky and persists the default', () => {
  const storage = memoryStorage();
  savePreferences({ avatar: 'boy', theme: 'neutral' }, storage);
  savePreferences(DEFAULT_PREFERENCES, storage);
  assert.deepEqual(readPreferences(storage), DEFAULT_PREFERENCES);
});
test('appearance changes do not modify authoritative game data or helpers', () => {
  const previous = Object.freeze({ user_id: 'guest', level: 'guest', questions_completed: 0, wrong_attempts: 0 });
  const current = Object.freeze({ ...previous, questions_completed: 1, awaiting_next: true });
  const storage = memoryStorage();
  savePreferences({ avatar: 'girl', theme: 'bloom' }, storage);
  assert.equal(feedbackChange(previous, current), 'correct');
  assert.equal(feedbackNextAction(current, 'correct'), 'game.next');
  assert.deepEqual(earnedStars(current.questions_completed, 5), [true, false, false, false, false]);
  assert.equal(current.user_id, 'guest');
});
