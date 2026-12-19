// Appearance only. Never pass these preferences into game commands or identity.
export const STORAGE_KEY = 'little-explorers.appearance.v1';
export const AVATARS = Object.freeze(['skip', 'boy', 'girl']);
export const THEMES = Object.freeze(['sky', 'bloom', 'neutral']);
export const DEFAULT_PREFERENCES = Object.freeze({ avatar: 'skip', theme: 'sky' });

export function normalizePreferences(value) {
  return {
    avatar: AVATARS.includes(value?.avatar) ? value.avatar : DEFAULT_PREFERENCES.avatar,
    theme: THEMES.includes(value?.theme) ? value.theme : DEFAULT_PREFERENCES.theme
  };
}

export function readPreferences(storage) {
  try {
    const local = storage === undefined ? globalThis.localStorage : storage;
    return normalizePreferences(JSON.parse(local?.getItem(STORAGE_KEY) ?? 'null'));
  } catch {
    return { ...DEFAULT_PREFERENCES };
  }
}

export function savePreferences(value, storage) {
  try {
    const local = storage === undefined ? globalThis.localStorage : storage;
    if (!local) return false;
    local.setItem(STORAGE_KEY, JSON.stringify(normalizePreferences(value)));
    return true;
  } catch {
    // Private browsing, a blocked storage policy or full storage must not block play.
    return false;
  }
}
