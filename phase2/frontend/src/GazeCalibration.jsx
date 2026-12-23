import React, { useEffect, useRef, useState } from 'react';
import { GAZE_API, getGazeHealth, sendGaze, TARGETS } from './gazeClient.js';
import { FACE_API } from './faceClient.js';

/** A parent/teacher clicks Capture; only actual detected iris features are saved. */
export default function GazeCalibration({ onContinue, onBack }) {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [online, setOnline] = useState(false);
  const [previewTick, setPreviewTick] = useState(0);
  const [previewOk, setPreviewOk] = useState(false);
  const [previewBase, setPreviewBase] = useState(GAZE_API);
  const box = useRef(null);

  useEffect(() => {
    let active = true;
    const poll = async () => {
      try {
        const next = await getGazeHealth();
        if (active) {
          setHealth(next);
          setOnline(true);
        }
      } catch {
        if (active) {
          setHealth(null);
          setOnline(false);
          setPreviewOk(false);
        }
      }
    };
    poll();
    const healthTimer = setInterval(poll, 220);
    const previewTimer = setInterval(() => {
      if (active) setPreviewTick((t) => t + 1);
    }, 150);
    return () => {
      active = false;
      clearInterval(healthTimer);
      clearInterval(previewTimer);
    };
  }, []);

  const index = health?.calibration_count ?? 0;
  const point = TARGETS[index] || null;
  const ready = Boolean(online && health?.face_visible);
  const cameraLabel = Number.isInteger(health?.camera_index) ? `Camera ${health.camera_index}` : 'Camera 1';

  // Map normalized viewport gaze point into board-local percentage for live feedback.
  const activeGaze = health?.calibrated
    ? health?.predicted_screen_point
    : health?.preview_screen_point;
  let gazeDotStyle = null;
  let isFinalGaze = Boolean(health?.calibrated && health?.predicted_screen_point);
  if (activeGaze && box.current) {
    const rect = box.current.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      const gx = (activeGaze[0] * window.innerWidth - rect.left) / rect.width;
      const gy = (activeGaze[1] * window.innerHeight - rect.top) / rect.height;
      if (Number.isFinite(gx) && Number.isFinite(gy)) {
        const cx = Math.max(0, Math.min(1, gx));
        const cy = Math.max(0, Math.min(1, gy));
        gazeDotStyle = { left: `${cx * 100}%`, top: `${cy * 100}%` };
      }
    }
  }

  async function capture() {
    if (!point || !ready || !box.current || busy) return;
    const rect = box.current.getBoundingClientRect();
    const width = window.innerWidth;
    const height = window.innerHeight;
    setBusy(true);
    setError('');
    try {
      const result = await sendGaze('/capture', {
        index,
        x: (rect.left + point[0] * rect.width) / width,
        y: (rect.top + point[1] * rect.height) / height,
        width, height
      });
      setHealth(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    setBusy(true);
    try {
      setHealth(await sendGaze('/reset'));
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="standard-panel gaze-calibration-panel">
      <div className="section-heading">
        <span className="eyebrow">Real webcam eye tracking</span>
        <h1>Look at each glowing dot</h1>
        <p>Keep your head still and watch your live iris tracking on {cameraLabel}. Look at each dot for one second, then ask an adult to press Capture (9 points).</p>
      </div>

      <div className="gaze-calibration-layout">
        <div className="gaze-calibration-board" ref={box}>
          {point && <span className="gaze-calibration-target"
                          style={{ left: `${point[0]*100}%`, top: `${point[1]*100}%` }}
                          aria-label={`Look here: target ${index+1}`} />}
          {gazeDotStyle && (
            <span
              className={`gaze-board-dot ${isFinalGaze ? 'is-final' : 'is-preview'}`}
              style={gazeDotStyle}
              aria-label={isFinalGaze ? 'Calibrated live gaze point' : 'Preview live gaze point'}
            />
          )}
          {health?.calibrated && <div className="gaze-calibration-done">✅ Calibration passed</div>}
        </div>

        <aside className="gaze-camera-card" aria-label="Live face and gaze camera preview">
          <div className="gaze-camera-header">
            <strong>{cameraLabel} · Live Gaze</strong>
            <span className={`gaze-camera-pill ${ready ? 'is-live' : online ? 'is-wait' : 'is-off'}`}>
              {!online ? 'Offline' : ready ? 'Eyes detected' : 'No face'}
            </span>
          </div>
          <div className="gaze-camera-frame">
            {online ? (
              <img
                src={`${previewBase}/preview.jpg?t=${previewTick}`}
                alt={`Live ${cameraLabel} MediaPipe face and iris tracking preview`}
                style={{ display: previewOk ? 'block' : 'none' }}
                onLoad={() => setPreviewOk(true)}
                onError={() => {
                  setPreviewOk(false);
                  setPreviewBase((cur) => (cur === GAZE_API ? FACE_API : GAZE_API));
                }}
              />
            ) : null}
            {(!online || !previewOk) && (
              <div className="gaze-camera-empty">
                <span>📷</span>
                <p>{online ? 'Waiting for live camera frame…' : `${cameraLabel} offline — run .\\run face-gaze`}</p>
              </div>
            )}
          </div>
          <p className="gaze-camera-tip">
            {health?.calibrated
              ? '✅ Live gaze dot active! Test looking around the box, then continue.'
              : health?.preview_ready
                ? '🟡 Preview gaze dot active (4+/9). Finish 9/9 for final calibration.'
                : 'Cyan rings track both irises. Capture 4+ points to see the live gaze dot move.'}
          </p>
        </aside>
      </div>

      <p className="gaze-small-status" role="status">
        Face camera ({cameraLabel}): <strong>{!online ? 'Offline' : health.face_visible ? 'Eyes detected' : 'Face not visible'}</strong>
        {' · '}Targets: <strong>{index} / 9</strong>
        {online && !health.calibrated && Number.isInteger(health.sample_count) && (
          <>
            {' · '}Samples: <strong>{health.sample_count}/{health.min_samples ?? 4}</strong>
            {' · '}
            <strong>
              {health.fixation_ready
                ? (health.seed_iris_distinct === false ? 'Move eyes to the dot' : 'Ready to capture')
                : 'Hold gaze steady'}
            </strong>
          </>
        )}
        {health?.calibration_quality && ` · Error: ${health.calibration_quality.held_out}`}
      </p>
      {!online && <p className="warning-note">Start the Gaze launcher and make sure a SECOND player-facing webcam is connected. The object camera is already used by YOLO.</p>}
      {error && <p className="warning-note" role="alert">{error}</p>}
      {health?.calibrated ? (
        <p className="hint-note">Calibration is accepted. Keep the same browser size and seating position. Look at the object in the large camera preview for 1.5 seconds to select it.</p>
      ) : (
        <p className="hint-note">{point ? `Target ${index+1}/9: focus on the dot; adult presses Capture after one second.` : 'Reset calibration to retry.'}</p>
      )}
      <div className="button-row centered">
        <button className="secondary-btn" onClick={onBack}>Back</button>
        <button className="secondary-btn" onClick={reset} disabled={!online || busy}>Reset calibration</button>
        {!health?.calibrated ? (
          <button className="primary-btn" disabled={!ready || busy || !point} onClick={capture}>
            {busy ? 'Capturing…' : `Capture point ${index+1} →`}
          </button>
        ) : (
          <button className="primary-btn" onClick={onContinue}>Continue to objects →</button>
        )}
      </div>
    </section>
  );
}
