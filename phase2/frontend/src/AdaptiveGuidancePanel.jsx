import React from 'react';
import './adaptation.css';

export default function AdaptiveGuidancePanel({ enabled, onToggle }) {
  return <section className="adaptive-setup" aria-label="Adaptive guidance setup">
    <div><strong>Adaptive guidance</strong><p>Optional visual help. A grown-up can turn this on or off.</p></div>
    <button type="button" className="adaptive-toggle" aria-pressed={enabled} onClick={onToggle}>
      {enabled ? 'Guidance: On' : 'Guidance: Off'}
    </button>
  </section>;
}
