import React from 'react';
import './childPerks.css';

export default function ChildPerkBanner({
  perk,
  questionDone = 0,
  total = 5,
  firstTryCorrect = 0,
  compact = false,
  soundMuted = false,
  onToggleSound,
}) {
  if (!perk) return null;

  const trailCount = Math.max(0, Math.min(total || 5, questionDone));

  return (
    <aside
      className={`child-perk-banner perk-${perk.code} ${compact ? 'is-compact' : ''}`}
      aria-label={`Explorer perk: ${perk.title}`}
    >
      <div className="child-perk-left">
        <span className="child-perk-companion" aria-hidden="true">
          {perk.companionIcon}
        </span>
        <div className="child-perk-copy">
          <strong>
            {perk.title} · Buddy: {perk.companionName}
          </strong>
          <small>{perk.cheer}</small>
        </div>
      </div>

      <div className="child-perk-right">
        <span className="child-perk-pill">{perk.badge}</span>

        {perk.effectKind === 'hero_streak' && (
          <span className="child-perk-pill">
            ⚡ First-try streak: {firstTryCorrect}
          </span>
        )}

        {perk.effectKind === 'melody_chime' && typeof onToggleSound === 'function' && (
          <button
            type="button"
            className="child-perk-sound-btn"
            onClick={onToggleSound}
            aria-pressed={!soundMuted}
          >
            {soundMuted ? '🔇 Chime Off' : '🔊 Chime On'}
          </button>
        )}

        <span className="child-perk-trail" aria-label={`Progress trail ${trailCount} of ${total || 5}`}>
          {Array.from({ length: Math.max(1, total || 5) }, (_, idx) => (
            <span key={idx} style={{ opacity: idx < trailCount ? 1 : 0.25 }}>
              {perk.trailIcon}
            </span>
          ))}
        </span>
      </div>
    </aside>
  );
}
