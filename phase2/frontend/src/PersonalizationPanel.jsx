import React from 'react';
import { normalizePreferences } from './personalization.js';

const avatarOptions = [
  { value: 'boy', label: 'Boy', art: '👦' },
  { value: 'girl', label: 'Girl', art: '👧' },
  { value: 'skip', label: 'Skip', art: '🧭' }
];
const themeOptions = [
  { value: 'sky', label: 'Sky', accessibleLabel: 'Sky (light blue)' },
  { value: 'bloom', label: 'Bloom', accessibleLabel: 'Bloom (pink)' },
  { value: 'neutral', label: 'Neutral', accessibleLabel: 'Neutral (soft green)' }
];

export function AvatarArt({ avatar, fallback = '🧒' }) {
  return avatarOptions.find(option => option.value === avatar && avatar !== 'skip')?.art ?? fallback;
}

export default function PersonalizationPanel({ preferences, onChange, onReset }) {
  const current = normalizePreferences(preferences);
  const choose = (key, value) => onChange(normalizePreferences({ ...current, [key]: value }));
  return (
    <section className="appearance-panel" aria-label="Personalize your adventure">
      <div className="appearance-heading">
        <h2>Make it yours!</h2>
        <span>Optional</span>
      </div>
      <fieldset>
        <legend>Choose a character</legend>
        <div className="appearance-options">
          {avatarOptions.map(option => (
            <button type="button" key={option.value} className="appearance-option"
              aria-pressed={current.avatar === option.value}
              onClick={() => choose('avatar', option.value)}>
              <span className="appearance-art" aria-hidden="true">{option.art}</span>
              <span>{option.label}</span>
            </button>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Choose a color</legend>
        <div className="appearance-options">
          {themeOptions.map(option => (
            <button type="button" key={option.value} className="appearance-option"
              aria-label={option.accessibleLabel} aria-pressed={current.theme === option.value}
              onClick={() => choose('theme', option.value)}>
              <span className={`appearance-swatch swatch-${option.value}`} aria-hidden="true" />
              <span>{option.label}</span>
            </button>
          ))}
        </div>
      </fieldset>
      <div className="appearance-foot">
        <small>Any character, any color. You can play without choosing.</small>
        <button type="button" className="appearance-reset" onClick={onReset}>Reset look</button>
      </div>
    </section>
  );
}
