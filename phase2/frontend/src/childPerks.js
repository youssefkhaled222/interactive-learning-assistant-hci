/**
 * Ten distinct, kid-friendly explorer perks randomly assigned per learner.
 * Purely cosmetic/encouragement UI layer: never alters backend game rules,
 * scoring, detection validation, or content packs.
 */

export const PERKS_STORAGE_KEY = 'little-explorers.child-perks.v1';

export const CHILD_PERKS = Object.freeze([
  Object.freeze({
    id: 'starlight_explorer',
    code: 'starlight',
    title: 'Starlight Explorer',
    badge: '🌟 Starlight',
    icon: '🌟',
    companionName: 'Lumi the Star',
    companionIcon: '🌟',
    description: 'Golden starlight frame and glowing star sparkles on your progress.',
    cheer: 'Shine bright like a star!',
    trailIcon: '✨',
    effectKind: 'shimmer_gold',
  }),
  Object.freeze({
    id: 'rocket_ranger',
    code: 'rocket',
    title: 'Rocket Ranger',
    badge: '🚀 Rocket',
    icon: '🚀',
    companionName: 'Astro Pup',
    companionIcon: '🐶',
    description: 'Space-dash progress rocket that zooms forward with each question.',
    cheer: '3, 2, 1 — blast off to find it!',
    trailIcon: '🚀',
    effectKind: 'progress_rocket',
  }),
  Object.freeze({
    id: 'rainbow_finder',
    code: 'rainbow',
    title: 'Rainbow Finder',
    badge: '🌈 Rainbow',
    icon: '🌈',
    companionName: 'Sunny Bird',
    companionIcon: '🦜',
    description: 'Colorful rainbow ribbon highlight across your adventure cards.',
    cheer: 'Follow the rainbow colors!',
    trailIcon: '🌈',
    effectKind: 'rainbow_ribbon',
  }),
  Object.freeze({
    id: 'ocean_diver',
    code: 'ocean',
    title: 'Ocean Explorer',
    badge: '🐬 Ocean',
    icon: '🐬',
    companionName: 'Pip the Dolphin',
    companionIcon: '🐬',
    description: 'Cool ocean wave card glow and splashy bubble milestone markers.',
    cheer: 'Make a splash, explorer!',
    trailIcon: '🫧',
    effectKind: 'ocean_waves',
  }),
  Object.freeze({
    id: 'safari_scout',
    code: 'safari',
    title: 'Safari Scout',
    badge: '🦁 Safari',
    icon: '🦁',
    companionName: 'Leo the Cub',
    companionIcon: '🦁',
    description: 'Adventure paw-print milestone trail and scout compass badge.',
    cheer: 'Track the clues like a scout!',
    trailIcon: '🐾',
    effectKind: 'paw_trail',
  }),
  Object.freeze({
    id: 'magic_wizard',
    code: 'magic',
    title: 'Magic Apprentice',
    badge: '🪄 Magic',
    icon: '🪄',
    companionName: 'Sparky Owl',
    companionIcon: '🦉',
    description: 'Gentle enchanted aura around your buddy and magic wand sparkles.',
    cheer: 'A little magic helps you spot it!',
    trailIcon: '🪄',
    effectKind: 'magic_aura',
  }),
  Object.freeze({
    id: 'garden_bloom',
    code: 'garden',
    title: 'Garden Buddy',
    badge: '🦋 Garden',
    icon: '🦋',
    companionName: 'Flutter Butterfly',
    companionIcon: '🦋',
    description: 'Blossoming flower accents and butterfly garden milestones.',
    cheer: 'Every answer helps the garden bloom!',
    trailIcon: '🌸',
    effectKind: 'garden_bloom',
  }),
  Object.freeze({
    id: 'dino_detective',
    code: 'dino',
    title: 'Dino Detective',
    badge: '🦕 Dino',
    icon: '🦕',
    companionName: 'Rexy Dino',
    companionIcon: '🦕',
    description: 'Detective magnifying badge and dino-step tracker.',
    cheer: 'Put on your detective hat!',
    trailIcon: '🔍',
    effectKind: 'dino_steps',
  }),
  Object.freeze({
    id: 'melody_star',
    code: 'melody',
    title: 'Melody Maker',
    badge: '🎵 Melody',
    icon: '🎵',
    companionName: 'Bongo Cat',
    companionIcon: '🐱',
    description: 'Cheerful musical note trail and optional gentle chime on wins.',
    cheer: 'Play a happy tune with every find!',
    trailIcon: '🎵',
    effectKind: 'melody_chime',
  }),
  Object.freeze({
    id: 'super_hero',
    code: 'hero',
    title: 'Super Helper',
    badge: '🛡️ Hero',
    icon: '🛡️',
    companionName: 'Captain Bear',
    companionIcon: '🐻',
    description: 'Hero shield emblem and live first-try streak counter.',
    cheer: 'You have super focus powers!',
    trailIcon: '⚡',
    effectKind: 'hero_streak',
  }),
]);

const PERK_BY_ID = new Map(CHILD_PERKS.map(p => [p.id, p]));

function defaultRandom() {
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    const buf = new Uint32Array(1);
    globalThis.crypto.getRandomValues(buf);
    return buf[0] / 0x100000000;
  }
  return Math.random();
}

export function getPerkById(id) {
  return PERK_BY_ID.get(id) || null;
}

export function pickRandomPerk(excludeIds = [], rng = defaultRandom) {
  const excluded = new Set(excludeIds);
  const pool = CHILD_PERKS.filter(p => !excluded.has(p.id));
  const candidates = pool.length > 0 ? pool : CHILD_PERKS;
  const r = Number(rng());
  const clamped = Number.isFinite(r) ? Math.min(0.999999, Math.max(0, r)) : 0;
  const idx = Math.floor(clamped * candidates.length);
  return candidates[idx];
}

export function readPerkAssignments(storage) {
  try {
    const local = storage === undefined ? globalThis.localStorage : storage;
    const raw = JSON.parse(local?.getItem(PERKS_STORAGE_KEY) ?? '{}');
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
    const clean = {};
    for (const [uid, perkId] of Object.entries(raw)) {
      if (typeof uid === 'string' && uid.trim() && PERK_BY_ID.has(perkId)) {
        clean[uid.trim()] = perkId;
      }
    }
    return clean;
  } catch {
    return {};
  }
}

export function savePerkAssignments(map, storage) {
  try {
    const local = storage === undefined ? globalThis.localStorage : storage;
    if (!local) return false;
    local.setItem(PERKS_STORAGE_KEY, JSON.stringify(map));
    return true;
  } catch {
    return false;
  }
}

/**
 * Return the child's persisted perk if enrolled and seen before,
 * or randomly assign one (preferring unused perks among the 10) and save it.
 */
export function getOrAssignPerkForChild(userId, options = {}) {
  const { storage, rng = defaultRandom } = options;
  const cleaned = typeof userId === 'string' ? userId.trim() : '';
  if (!cleaned || cleaned.toLowerCase() === 'guest') {
    return { perk: pickRandomPerk([], rng), assigned: false };
  }
  const map = readPerkAssignments(storage);
  if (map[cleaned] && PERK_BY_ID.has(map[cleaned])) {
    return { perk: PERK_BY_ID.get(map[cleaned]), assigned: false };
  }
  const usedIds = Object.values(map);
  const chosen = pickRandomPerk(usedIds, rng);
  map[cleaned] = chosen.id;
  savePerkAssignments(map, storage);
  return { perk: chosen, assigned: true };
}

/** Play a soft optional Web Audio chime for the Melody Maker perk when triggered by user session. */
export function playGentlePerkChime() {
  try {
    const AudioCtx = globalThis.AudioContext || globalThis.webkitAudioContext;
    if (!AudioCtx) return false;
    const ctx = new AudioCtx();
    const notes = [523.25, 659.25, 783.99];
    const now = ctx.currentTime;
    notes.forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + i * 0.09);
      gain.gain.setValueAtTime(0.001, now + i * 0.09);
      gain.gain.exponentialRampToValueAtTime(0.07, now + i * 0.09 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.09 + 0.24);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + i * 0.09);
      osc.stop(now + i * 0.09 + 0.26);
    });
    return true;
  } catch {
    return false;
  }
}
