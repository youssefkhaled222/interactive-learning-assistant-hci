import React, { useEffect, useRef, useState } from 'react';
import ARObjectOverlay from './ARObjectOverlay.jsx';
import './arOverlay.css';
import { previewReady, snapshotSequence } from './cameraPreviewState.js';

const PREVIEW_URL = 'http://127.0.0.1:8767';

/** Real MJPEG frames from the local YOLO process; no synthetic selections. */
export default function CameraPreview({ compact = false, showAR = false, arSnapshot = null }) {
  const [available, setAvailable] = useState(false);
  const [failed, setFailed] = useState(false);
  const [sequence, setSequence] = useState(0); // HCI_SNAPSHOT_RECOVERY_V3
  const currentSequence = useRef(0);
  const imageRef = useRef(null);
  const stageRef = useRef(null);
  const [loadedAt, setLoadedAt] = useState(null);
  const [arEnabled, setArEnabled] = useState(true);

  useEffect(() => {
    let mounted = true;
    let pending = null;
    const check = async () => {
      if (pending) return;
      const controller = new AbortController();
      pending = controller;
      const timeout = setTimeout(() => controller.abort(), 1200);
      try {
        const response = await fetch(`${PREVIEW_URL}/health`, { cache: 'no-store', signal: controller.signal });
        if (!response.ok) throw new Error(`Preview HTTP ${response.status}`);
        const data = await response.json();
        if (mounted) {
          const next = snapshotSequence(data);
          const ready = previewReady(data) && next > 0;
          setAvailable(ready);
          if (ready && next !== currentSequence.current) {
            currentSequence.current = next;
            setSequence(next);
            setFailed(false); // Retry automatically once a new genuine JPEG exists.
          } else if (!ready) {
            currentSequence.current = 0;
            setSequence(0);
            setFailed(false);
          }
        }
      } catch {
        if (mounted) {
          setAvailable(false);
          currentSequence.current = 0;
          setSequence(0);
          setFailed(false);
        }
      } finally {
        clearTimeout(timeout);
        pending = null;
      }
    };
    check();
    const interval = setInterval(check, 400);
    return () => { mounted = false; clearInterval(interval); pending?.abort(); };
  }, []);

  const live = available && !failed;
  useEffect(() => { if (!live) setLoadedAt(null); }, [live]);
  return (
    <section className={`local-camera-preview ${compact ? 'compact' : ''}`} aria-label="Local object camera preview">
      {live && (
        <div className="ar-camera-stage" ref={stageRef}>
        <img
          ref={imageRef}
          src={`${PREVIEW_URL}/snapshot?frame=${sequence}`}
          alt="Live camera with labeled YOLO object detection boxes"
          referrerPolicy="strict-origin-when-cross-origin"
          onLoad={() => setLoadedAt(performance.now())}
          onError={() => { setLoadedAt(null); setFailed(true); }}
        />
        {showAR && arEnabled && <ARObjectOverlay imageRef={imageRef} stageRef={stageRef}
          snapshot={arSnapshot} loadedAt={loadedAt} />}
        </div>
      )}
      {!live && (
        <div className="preview-fallback" role="status">
          <span aria-hidden="true">📷</span>
          <strong>Live camera preview not available</strong>
          <small>Start the local YOLO detector with --stream --publish. No video is sent through WebSocket.</small>
          {available && failed && (
            <button type="button" className="secondary-btn" onClick={() => setFailed(false)}>
              Retry preview
            </button>
          )}
        </div>
      )}
      {showAR && <button type="button" className="ar-toggle" aria-pressed={arEnabled}
        onClick={() => setArEnabled(value => !value)}>3D explorer gems: {arEnabled ? 'On' : 'Off'}</button>}
      <p className="preview-caption">
        {live ? 'Live local YOLO object camera · detection only' : 'Camera preview offline · game data can still connect'}
      </p>
    </section>
  );
}
