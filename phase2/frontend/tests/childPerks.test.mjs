import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHILD_PERKS,
  getOrAssignPerkForChild,
  pickRandomPerk,
  readPerkAssignments,
} from '../src/childPerks.js';

function memoryStorage() {
  const map = new Map();
  return {
    getItem(k) { return map.has(k) ? map.get(k) : null; },
    setItem(k, v) { map.set(k, String(v)); },
  };
}

test('exactly 10 distinct explorer perks exist', () => {
  assert.equal(CHILD_PERKS.length, 10);
  assert.equal(new Set(CHILD_PERKS.map(p => p.id)).size, 10);
  assert.equal(new Set(CHILD_PERKS.map(p => p.code)).size, 10);
  assert.equal(new Set(CHILD_PERKS.map(p => p.title)).size, 10);
  assert.equal(new Set(CHILD_PERKS.map(p => p.companionName)).size, 10);
  assert.equal(new Set(CHILD_PERKS.map(p => p.effectKind)).size, 10);
});

test('10 different enrolled children get 10 different random perks and keep them on return', () => {
  const storage = memoryStorage();
  const assigned = [];
  for (let i = 1; i <= 10; i += 1) {
    const uid = `learner_${String(i).padStart(2, '0')}`;
    const res = getOrAssignPerkForChild(uid, { storage });
    assert.equal(res.assigned, true);
    assigned.push(res.perk.id);
  }
  assert.equal(new Set(assigned).size, 10);

  // Returning visit restores the exact same perk for that child.
  for (let i = 1; i <= 10; i += 1) {
    const uid = `learner_${String(i).padStart(2, '0')}`;
    const res = getOrAssignPerkForChild(uid, { storage });
    assert.equal(res.assigned, false);
    assert.equal(res.perk.id, assigned[i - 1]);
  }
});

test('guest gets a random perk without polluting enrolled storage', () => {
  const storage = memoryStorage();
  const a = getOrAssignPerkForChild('guest', { storage, rng: () => 0.0 });
  const b = getOrAssignPerkForChild('guest', { storage, rng: () => 0.99 });
  assert.equal(a.assigned, false);
  assert.equal(b.assigned, false);
  assert.notEqual(a.perk.id, b.perk.id);
  assert.deepEqual(readPerkAssignments(storage), {});
  assert.ok(CHILD_PERKS.some(p => p.id === pickRandomPerk([], () => 0.5).id));
});
