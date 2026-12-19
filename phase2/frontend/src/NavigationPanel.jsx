import React from 'react';
import { navigationHint } from './navigation.js';
import './navigation.css';
export default function NavigationPanel({enabled, onToggle, connected, available, screen, lastAction}) {
  return <section className="navigation-panel" aria-label="Touchless navigation setup">
    <div className="navigation-heading">
      <div><strong>Touchless menu controls</strong><span>{!connected ? 'Backend offline' : available ? 'Navigation channel available' : 'Waiting for Phase IV sensor integration'}</span></div>
      <button type="button" aria-pressed={enabled} onClick={onToggle} className="navigation-toggle">
        {enabled ? 'Enabled — turn off' : 'Enable controls'}
      </button>
    </div>
    {enabled && <><p>{navigationHint(screen)}</p><p className="navigation-note">Use the supported sensor commands. Mouse controls remain available. This does not change object selection.</p></>}
    <p className="navigation-note" role="status">{enabled && lastAction ? `Last menu intent: ${lastAction}` : ''}</p>
  </section>;
}
