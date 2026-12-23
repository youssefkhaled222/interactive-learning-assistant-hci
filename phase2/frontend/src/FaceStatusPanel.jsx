import React, { useEffect, useState } from 'react';
import { summarizeFaceStatus } from './faceStatus.js';
import { FACE_API, getFaceStatus } from './faceClient.js';
import './faceStatus.css';

export default function FaceStatusPanel({
  backend,
  connected,
  adaptiveEnabled,
  guidance,
  faceCheckStarted = false,
  activePerk = null,
  showLivePreview = false,
  faceService: externalFaceService = null,
}) {
  const [polledFaceService, setPolledFaceService] = useState(null);
  const [previewTick, setPreviewTick] = useState(0);
  const [previewLoaded, setPreviewLoaded] = useState(false);

  useEffect(() => {
    if (!showLivePreview || externalFaceService) return;
    let active = true;
    const poll = async () => {
      try {
        const res = await getFaceStatus();
        if (active) {
          setPolledFaceService({ online: true, ...res });
          setPreviewTick((t) => t + 1);
        }
      } catch {
        if (active) setPolledFaceService({ online: false });
      }
    };
    poll();
    const timer = setInterval(poll, 400);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [showLivePreview, externalFaceService]);

  const faceService = externalFaceService || polledFaceService;
  const faceOnline = Boolean(faceService?.online);

  const info = summarizeFaceStatus(backend, {
    connected,
    adaptiveEnabled,
    guidance,
    faceCheckStarted,
    faceService,
  });

  return (
    <section
      className={`face-status-panel is-${info.visitKind}`}
      aria-label="Learner recognition and expression status"
      role="status"
    >
      <div className="face-status-row">
        <div className="face-status-body">
          <div className="face-status-main">
            <span className={`face-visit-badge is-${info.visitKind}`}>{info.visitBadge}</span>
            <strong>{info.visitLabel}</strong>
            {(faceCheckStarted || info.visitKind === 'returning_face') && activePerk && (
              <span className="face-perk-pill">{activePerk.badge}</span>
            )}
            {info.demoMode && <span className="face-demo-pill">Simulated</span>}
          </div>

          <div className="face-status-grid">
            <span><b>Profile:</b> {info.profileText}</span>
            <span><b>Identity source:</b> {info.sourceText}</span>
            <span><b>Surface cue:</b> {info.cueText}</span>
            <span><b>UI adaptation:</b> {info.adaptationText}</span>
          </div>

          {info.backendStatus && (
            <p className="face-status-note">
              <b>Backend:</b> {info.backendStatus}
            </p>
          )}
        </div>

        {showLivePreview && faceOnline && (
          <div className="face-mini-preview">
            <img
              src={`${FACE_API}/preview.jpg?t=${externalFaceService ? `${faceService.face_visible}-${faceService.active_user_id}-${Date.now() >> 8}` : previewTick}`}
              alt="Live MediaPipe face preview"
              style={{ display: previewLoaded ? 'block' : 'none' }}
              onLoad={() => setPreviewLoaded(true)}
            />
          </div>
        )}
      </div>

      {showLivePreview && !faceOnline && (
        <p className="face-status-note">
          <b>MediaPipe camera:</b> Offline — run <code>.\run face-gaze</code> inside <code>phase2/</code> to see your face live.
        </p>
      )}
    </section>
  );
}
