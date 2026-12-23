import React, { useEffect, useState } from 'react';
import { faceCheckDetails } from './faceStatus.js';
import { FACE_API, getFaceStatus, sendFaceCommand } from './faceClient.js';

export default function FaceCheckScreen({
  backend,
  connected,
  adaptiveEnabled,
  guidance,
  activePerk,
  onLearnerEnrolled,
  onContinue,
  onBack,
}) {
  const [faceService, setFaceService] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [consentChecked, setConsentChecked] = useState(true);
  const [previewTick, setPreviewTick] = useState(0);
  const [previewLoaded, setPreviewLoaded] = useState(false);

  useEffect(() => {
    let active = true;
    // Trigger a fresh MediaPipe face check whenever Start Learning opens this screen.
    sendFaceCommand('/recheck', {})
      .then((res) => {
        if (active) setFaceService({ online: true, ...res });
      })
      .catch(() => {
        if (active) setFaceService({ online: false });
      });

    const poll = async () => {
      try {
        const res = await getFaceStatus();
        if (active) {
          setFaceService({ online: true, ...res });
          setPreviewTick((t) => t + 1);
        }
      } catch {
        if (active) setFaceService({ online: false });
      }
    };
    const timer = setInterval(poll, 300);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const details = faceCheckDetails(backend, {
    connected,
    adaptiveEnabled,
    guidance,
    faceService,
  });

  const canEnrollNewFace = Boolean(
    !details.recognized && faceService?.online && faceService?.ready_to_enroll
  );

  async function handleEnrollAndContinue() {
    if (busy || !consentChecked) return;
    setBusy(true);
    setError('');
    try {
      const res = await sendFaceCommand('/enroll', {
        consented: true,
        level: 'beginner',
      });
      setFaceService({ online: true, ...res });
      const enrolledId = res.profile?.user_id || res.active_user_id || null;
      if (typeof onLearnerEnrolled === 'function' && enrolledId) {
        onLearnerEnrolled(enrolledId);
      }
      onContinue(enrolledId);
    } catch (err) {
      setError(err.message || 'Could not enroll face right now.');
    } finally {
      setBusy(false);
    }
  }

  async function handleForgetAndGuest() {
    const uid = faceService?.active_user_id || backend?.user_id;
    if (faceService?.online && uid && uid !== 'guest') {
      try {
        await sendFaceCommand('/delete', { user_id: uid });
      } catch {
        // Proceed as guest even if delete fails.
      }
    }
    onContinue(null);
  }

  return (
    <section className="standard-panel" aria-label="Face recognition check">
      <div className="section-heading">
        <span className="eyebrow">Step 1 · MediaPipe Face Recognition</span>
        <h1>Face Recognition Check</h1>
        <p>
          Uses MediaPipe Face Landmarker to recognize returning learners and register new visitors after Start Learning.
        </p>
      </div>

      <div className={`face-check-card is-${details.visitKind}`}>
        {faceService?.online && (
          <div className="face-preview-wrap">
            <img
              className="face-preview-img"
              src={`${FACE_API}/preview.jpg?t=${previewTick}`}
              alt="Live MediaPipe face camera preview"
              style={{ display: previewLoaded ? 'block' : 'none' }}
              onLoad={() => setPreviewLoaded(true)}
            />
          </div>
        )}
        <span className="face-check-icon" aria-hidden="true">{details.icon}</span>
        <h2>{details.title}</h2>
        <p className="face-check-subtitle">{details.subtitle}</p>
        <div className="face-check-meta">
          <span><b>Profile:</b> {details.profileText}</span>
          <span><b>Source:</b> {details.sourceText}</span>
          <span><b>Surface cue:</b> {details.cueText}</span>
        </div>

        {activePerk && (
          <div className="child-perk-card-badge">
            <span>{activePerk.companionIcon}</span>
            <span>Your Explorer Perk: {activePerk.title} ({activePerk.badge})</span>
          </div>
        )}
      </div>

      {!details.recognized && (
        <div className="face-enroll-box">
          <label className="face-consent-row">
            <input
              type="checkbox"
              checked={consentChecked}
              onChange={(e) => setConsentChecked(e.target.checked)}
            />
            <span>
              Remember this face locally via MediaPipe (landmark geometry only, no photos saved) so it says
              <strong> Face Recognized</strong> on future visits.
            </span>
          </label>
        </div>
      )}

      {!faceService?.online && (
        <p className="hint-note">
          MediaPipe face service is offline. Start it from <code>phase2/</code> with <code>.\run face-gaze</code> (or <code>.\run face</code>).
        </p>
      )}

      {error && <p className="warning-note" role="alert">{error}</p>}

      <div className="button-row centered">
        <button className="text-btn" onClick={onBack} disabled={busy}>
          ← Back
        </button>

        {canEnrollNewFace ? (
          <>
            <button
              className="secondary-btn"
              onClick={() => onContinue(null)}
              disabled={busy}
            >
              Continue as Guest
            </button>
            <button
              className="primary-btn"
              onClick={handleEnrollAndContinue}
              disabled={busy || !consentChecked}
            >
              {busy ? 'Saving Face…' : 'Enter & Save My Face →'}
            </button>
          </>
        ) : (
          <>
            {details.recognized && (
              <button
                className="secondary-btn"
                onClick={handleForgetAndGuest}
                disabled={busy}
              >
                Continue as Guest
              </button>
            )}
            <button
              className="primary-btn"
              onClick={() => onContinue(faceService?.active_user_id || null)}
              disabled={busy}
            >
              Continue to Modes →
            </button>
          </>
        )}
      </div>
    </section>
  );
}
