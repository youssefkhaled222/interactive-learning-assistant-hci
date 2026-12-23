
import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import './personalization.css';
import PersonalizationPanel, { AvatarArt } from './PersonalizationPanel.jsx';
import NavigationPanel from './NavigationPanel.jsx';
import AdaptiveGuidancePanel from './AdaptiveGuidancePanel.jsx';
import FaceStatusPanel from './FaceStatusPanel.jsx';
import FaceCheckScreen from './FaceCheckScreen.jsx';
import ChildPerkBanner from './ChildPerkBanner.jsx';
import { getFaceStatus, sendFaceCommand } from './faceClient.js';
import { getOrAssignPerkForChild, pickRandomPerk, playGentlePerkChime } from './childPerks.js';
import TeacherDashboard from './TeacherDashboard.jsx';
import { adaptationForScreen, ADAPTATION_SNAPSHOT_TTL_MS } from './adaptation.js';
import { createNavigationGate, navigationRoute } from './navigation.js';
import { readPreferences, savePreferences, DEFAULT_PREFERENCES, AVATARS, THEMES } from './personalization.js';
import CameraPreview from './CameraPreview.jsx';
import GazeCalibration from './GazeCalibration.jsx'; // HCI_GAZE_V6
import GazeGamePreview from './GazeGamePreview.jsx';
import { feedbackChange, feedbackNextAction, visibleDetections, earnedStars, nextScreenAfterSetup } from './gameUiState.js';

const icons = {
  apple: '🍎',
  book: '📘',
  cup: '🥤'
};

const screenNames = {
  welcome: 'Welcome',
  facecheck: 'Face Recognition',
  teacher: 'Teacher content',
  mode: 'Choose a Mode',
  hand: 'Hand Gesture Tutorial',
  eye: 'Eye Tracking Calibration',
  camera: 'Camera & Object Setup',
  game: 'Find the Object',
  feedback: 'Feedback',
  results: 'Session Results'
};

// --------------------------------------------------
// WebSocket Connection
// --------------------------------------------------

function useGameSocket() {
  const [state, setState] = useState(null);
  const [arSnapshot, setArSnapshot] = useState(null);
  const [navigationEvent, setNavigationEvent] = useState(null);
  const [connected, setConnected] = useState(false);
  const [socket, setSocket] = useState(null);
  const [socketError, setSocketError] = useState('');

  useEffect(() => {
    let ws;
    let active = true;
    let retry;
    const navigationGate = createNavigationGate();

    const connect = () => {
      navigationGate.beginConnection();
      ws = new WebSocket('ws://127.0.0.1:8766');

      ws.onopen = () => {
        if (active) {
          setConnected(true);
          setSocket(ws);
          setSocketError('');
        }
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);

          if (data.type === 'state' && active) {
            setState(data.payload);
            const intent = navigationGate.receive(data.payload);
            if (intent) setNavigationEvent(intent);
            setArSnapshot({ state: data.payload, receivedAt: performance.now() });
            setSocketError('');
          } else if (data.type === 'error' && active) {
            setSocketError(data.message || 'Backend rejected the command.');
          }
        } catch (error) {
          console.error('WebSocket message error:', error);
        }
      };

      ws.onclose = () => {
        if (active) {
          setConnected(false);
          setArSnapshot(null);
          setNavigationEvent(null);
          setSocket(null);
          retry = setTimeout(connect, 1500);
        }
      };

      ws.onerror = () => {
        if (active) {
          setSocketError('Unable to connect to backend.');
          ws.close();
        }
      };
    };

    connect();

    return () => {
      active = false;
      clearTimeout(retry);
      ws?.close();
    };
  }, []);

  const sendCommand = (action, payload = {}) => {
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      setSocketError('Backend is not connected');
      return false;
    }

    socket.send(JSON.stringify({
      type: 'command',
      action,
      payload
    }));

    return true;
  };

  return {
    state,
    arSnapshot,
    navigationEvent,
    connected,
    sendCommand,
    socketError
  };
}

// --------------------------------------------------
// Main Application
// --------------------------------------------------

function App() {
  const {
    state: backend,
    arSnapshot,
    navigationEvent,
    connected,
    sendCommand,
    socketError
  } = useGameSocket();

  const [screen, setScreen] = useState('welcome');
  const [preferences, setPreferences] = useState(() => readPreferences());

  useEffect(() => {
    savePreferences(preferences);
  }, [preferences]);
  const [mode, setMode] = useState('gesture');
  const [localSelection, setLocalSelection] = useState('');
  const [feedbackType, setFeedbackType] = useState('');
  const [navigationEnabled, setNavigationEnabled] = useState(false);
  const [adaptiveEnabled, setAdaptiveEnabled] = useState(false);
  const [expiredSnapshot, setExpiredSnapshot] = useState(null);
  const [faceCheckStarted, setFaceCheckStarted] = useState(false);
  const [activePerk, setActivePerk] = useState(null);
  const [perkSoundMuted, setPerkSoundMuted] = useState(false);
  const [faceServiceState, setFaceServiceState] = useState(null);
  const [personSwitchNotice, setPersonSwitchNotice] = useState('');
  const switchingPersonRef = useRef(false);

  useEffect(() => {
    if (!adaptiveEnabled || !connected || !arSnapshot) return;
    const remaining = ADAPTATION_SNAPSHOT_TTL_MS - (performance.now() - arSnapshot.receivedAt);
    const timeout = setTimeout(() => setExpiredSnapshot(arSnapshot), Math.max(0, remaining));
    return () => clearTimeout(timeout);
  }, [adaptiveEnabled, connected, arSnapshot]);
  const [lastNavigation, setLastNavigation] = useState('');
  const handledNavigation = useRef(null);

  const previous = useRef(null);
  const nextPending = useRef(false);

  useEffect(() => {
    // Never strand the Next Object button after a rejected command or disconnect.
    if (!connected || socketError) nextPending.current = false;
  }, [connected, socketError]);

  useEffect(() => {
    const uid = backend?.phase4?.identity_source === 'face'
      && typeof backend?.user_id === 'string'
      && backend.user_id.trim()
      && backend.user_id !== 'guest'
      ? backend.user_id.trim()
      : null;
    if (uid) {
      setActivePerk(getOrAssignPerkForChild(uid).perk);
    } else if (faceCheckStarted) {
      setActivePerk(prev => prev || pickRandomPerk());
    } else {
      setActivePerk(null);
    }
  }, [faceCheckStarted, backend?.user_id, backend?.phase4?.identity_source]);

  // Monitor MediaPipe face service on Welcome (live preview + reco/unreco) and
  // inside active screens (return to Home for fresh recognition if another person appears).
  useEffect(() => {
    if (screen === 'teacher' || screen === 'facecheck') return;
    let active = true;
    const isActiveFlow = screen !== 'welcome';
    const poll = async () => {
      try {
        const res = await getFaceStatus();
        if (!active) return;
        setFaceServiceState({ online: true, ...res });
        if (isActiveFlow && res.session_locked && res.person_changed && !switchingPersonRef.current) {
          switchingPersonRef.current = true;
          try {
            await sendFaceCommand('/recheck', { clear_samples: true });
          } catch {
            // Proceed returning home even if recheck failed.
          }
          if (connected) {
            sendCommand('game.restart', {});
          }
          setScreen('welcome');
          setFaceCheckStarted(false);
          setActivePerk(null);
          setLocalSelection('');
          setFeedbackType('');
          nextPending.current = false;
          setPersonSwitchNotice('Different face detected — returned to Home so the new person can be recognized.');
          switchingPersonRef.current = false;
        }
      } catch {
        if (active) setFaceServiceState({ online: false });
      }
    };
    poll();
    const timer = setInterval(poll, 400);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [screen, connected]);

  // ------------------------------------------------
  // Monitor validated backend state; never infer success from a local click.
  // ------------------------------------------------

  useEffect(() => {
    if (!backend) return;
    const old = previous.current;
    previous.current = backend;
    // A different learner/device can reset the session while results are open.
    // Do not display a finished trophy screen for a newly loaded profile.
    if (old && screen === 'results' && old.completed && !backend.completed) {
      setFeedbackType('');
      setScreen('welcome');
      return;
    }
    if (!old || screen !== 'game') return;

    const feedback = feedbackChange(old, backend);
    if (feedback) {
      setFeedbackType(feedback);
      setLocalSelection('');
      setScreen('feedback');
      if (feedback === 'correct' && activePerk?.effectKind === 'melody_chime' && !perkSoundMuted) {
        playGentlePerkChime();
      }
      return;
    }
    // Recover from reconnecting directly to an already completed session.
    if (backend.completed && !old.completed) {
      setScreen('results');
    }
  }, [backend]);

  // ------------------------------------------------
  // Backend Data
  // ------------------------------------------------

  const question = backend?.question || null;
  const choices = question?.choices || [];

  const total = backend?.total_questions || 0;

  const questionNo = backend?.completed
    ? total
    : Math.min(
        (backend?.question_index || 0) + 1,
        total
      );

  const engineMode =
    backend?.mode || (mode === 'eye' ? 'gaze' : 'gesture');

  const isDemo =
    backend?.demo_mode === true ||
    backend?.event_source === 'simulator';

  const status =
    backend?.status || 'Waiting for backend state';

  const detections = visibleDetections(backend);
  const notices = Array.isArray(backend?.notices) ? backend.notices : [];
  const questionDone = backend?.questions_completed ?? backend?.question_index ?? 0;
  const stars = earnedStars(questionDone, total);
  const guidance = adaptationForScreen(expiredSnapshot === arSnapshot ? null : arSnapshot, {
    enabled: adaptiveEnabled, connected, socketError, screen, feedbackType, pending: nextPending.current
  }, performance.now());

  // ------------------------------------------------
  // Navigation Functions
  // ------------------------------------------------

  function chooseMode(next, requireSent = false) {
    const sent = sendCommand('mode.selected', {
      mode: next === 'hand' ? 'gesture' : 'gaze'
    });

    if (requireSent && !sent) return false;
    setMode(next);
    setScreen(next === 'hand' ? 'hand' : 'eye');
    return true;
  }

  function restart() {
    const sent = sendCommand('game.restart', {});

    if (!sent) return false;

    previous.current = null; // a new session is not a new selection
    setLocalSelection('');
    setFeedbackType('');
    setScreen('game');
    return true;
  }

  function continueAfterFeedback() {
    const next = feedbackNextAction(backend, feedbackType);
    if (next === 'results') {
      setFeedbackType('');
      setScreen('results');
      return;
    }
    if (next === 'game.next') {
      if (!connected || nextPending.current) return;
      nextPending.current = true;
      if (!sendCommand('game.next', {})) {
        nextPending.current = false;
        return;
      }
      // Do not move ahead until the server confirms a changed question.
      return;
    }
    setFeedbackType('');
    setScreen('game');
  }

  useEffect(() => {
    if (!nextPending.current || !backend) return;
    if (!backend.awaiting_next || backend.completed) {
      nextPending.current = false;
      setFeedbackType('');
      setScreen(backend.completed ? 'results' : 'game');
    }
  }, [backend]);

  function mousePreview(choice) {
    // Local UI preview only.
    // Browser selection is not sent to the backend.
    setLocalSelection(choice);
  }

  function beginStartLearning() {
    setPersonSwitchNotice('');
    setFaceCheckStarted(true);
    setActivePerk(pickRandomPerk());
    setScreen(backend?.completed ? 'results' : 'facecheck');
  }

  function enterModesFromFaceCheck(checkedUid = null) {
    const uid = checkedUid
      || (backend?.phase4?.identity_source === 'face' ? backend?.user_id : null);
    sendFaceCommand('/session-lock', { user_id: uid || null }).catch(() => {});
    setScreen('mode');
  }

  function home() {
    sendFaceCommand('/session-unlock', {}).catch(() => {});
    setScreen('welcome');
    setFaceCheckStarted(false);
    setActivePerk(null);
    setLocalSelection('');
    setFeedbackType('');
    nextPending.current = false;
  }

  // Navigation is intentionally opt-in and consumes one fresh broker intent.
  // Never replay a pending event after toggling, changing screen or reconnecting.
  useEffect(() => {
    if (!connected) setLastNavigation('');
  }, [connected]);

  useEffect(() => {
    if (!navigationEvent || handledNavigation.current === navigationEvent) return;
    handledNavigation.current = navigationEvent;
    const route = navigationRoute(navigationEvent, {
      enabled: navigationEnabled, connected, backend, socketError, demo: isDemo,
      screen, mode, feedbackType, pending: nextPending.current
    });
    if (!route) return;
    switch (route) {
      case 'start': beginStartLearning(); break;
      case 'cycle-avatar': setPreferences(p => ({...p, avatar: AVATARS[(AVATARS.indexOf(p.avatar)+1)%AVATARS.length]})); break;
      case 'cycle-theme': setPreferences(p => ({...p, theme: THEMES[(THEMES.indexOf(p.theme)+1)%THEMES.length]})); break;
      case 'skip-avatar': setPreferences(p => ({...p, avatar:'skip'})); break;
      case 'choose-hand': if (!chooseMode('hand', true)) return; break;
      case 'choose-eye': if (!chooseMode('eye', true)) return; break;
      case 'home': home(); break;
      case 'mode': setScreen('mode'); break;
      case 'setup': setScreen('camera'); break;
      case 'tutorial': setScreen(mode === 'hand' ? 'hand' : 'eye'); break;
      case 'open-game': setLocalSelection(''); setScreen(nextScreenAfterSetup(backend)); break;
      case 'feedback-next': continueAfterFeedback(); break;
      case 'restart': if (!restart()) return; break;
      default: return;
    }
    setLastNavigation(route.replaceAll('-', ' '));
  }, [navigationEvent]);

  // ------------------------------------------------
  // UI
  // ------------------------------------------------

  return (
    <div className="explorer-theme" data-explorer-theme={preferences.theme}>
    <main className="app-shell">

      {/* Header */}

      <header className="topbar">
        <button
          className="brand"
          onClick={home}
          disabled={screen === 'teacher'}
          aria-label="Back to home"
        >
          <span className="brand-mark" aria-hidden="true"><AvatarArt avatar={preferences.avatar} fallback="✦" /></span>
          <span>Little Explorers</span>
        </button>

        <div className="topbar-right">
          <span className={`connection ${
            connected ? 'is-online' : 'is-offline'
          }`}>
            <i />
            {connected ? 'Connected' : 'Backend not connected'}
          </span>

          <span className="screen-label">
            {screenNames[screen]}
          </span>
        </div>
      </header>

      {screen !== 'teacher' && <NavigationPanel enabled={navigationEnabled} connected={connected}
        available={Boolean(backend?.phase4 && Object.hasOwn(backend.phase4, 'navigation_event'))}
        screen={screen} lastAction={lastNavigation}
        onToggle={() => { setNavigationEnabled(v => !v); setLastNavigation(''); }} />}

      {screen !== 'teacher' && <AdaptiveGuidancePanel enabled={adaptiveEnabled} onToggle={() => setAdaptiveEnabled(v => !v)} />}

      {screen !== 'teacher' && (
        <FaceStatusPanel
          backend={backend}
          connected={connected}
          adaptiveEnabled={adaptiveEnabled}
          guidance={guidance}
          faceCheckStarted={faceCheckStarted}
          activePerk={activePerk}
          showLivePreview={screen === 'welcome'}
          faceService={screen === 'facecheck' ? null : faceServiceState}
        />
      )}

      {personSwitchNotice && screen === 'welcome' && (
        <p className="warning-note" role="status">
          {personSwitchNotice}
        </p>
      )}

      <div className="page-content">

        {screen === 'teacher' && <TeacherDashboard onClose={home} backend={backend} />}

        {/* Welcome Screen */}

        {screen === 'welcome' && (
          <section className="welcome-card">

            <div className="welcome-copy">
              <span className="eyebrow">
                A little game for curious minds
              </span>

              <h1>
                Let’s Learn<br />
                <span>and Play!</span>
              </h1>

              <p>
                Look, explore, and find familiar objects
                in a fun learning adventure.
              </p>

              <PersonalizationPanel
                preferences={preferences}
                onChange={setPreferences}
                onReset={() => setPreferences(DEFAULT_PREFERENCES)}
              />

              <button
                className="primary-btn"
                onClick={beginStartLearning}
              >
                {backend?.completed ? 'View Results' : 'Start Learning'} <span>→</span>
              </button>

              <p className="helper-text">
                A grown-up can help you get ready.
              </p>
              <button type="button" className="teacher-entry" onClick={() => { if (window.confirm('Open grown-up content tools?')) setScreen('teacher'); }}>Teacher content tools</button>

              <div className="backend-mini">
                Backend profile: <b>{backend?.user_id || 'Waiting…'}</b>
                {' · '}Pack: <b>{backend?.pack_title || 'Guest'}</b>
              </div>
            </div>

            <div className="welcome-art">
              <div className="art-sun">☀️</div>
              <div className="art-cloud cloud-one">☁️</div>
              <div className="art-cloud cloud-two">☁️</div>
              <div className="art-kid" aria-hidden="true"><AvatarArt avatar={preferences.avatar} /></div>
              <div className="art-block block-a">A</div>
              <div className="art-block block-b">B</div>
              <div className="art-block block-c">C</div>
              <div className="art-toy">🧸</div>
              <div className="art-star">⭐</div>
            </div>

          </section>
        )}

        {/* Face Recognition Check */}

        {screen === 'facecheck' && (
          <FaceCheckScreen
            backend={backend}
            connected={connected}
            adaptiveEnabled={adaptiveEnabled}
            guidance={guidance}
            activePerk={activePerk}
            onLearnerEnrolled={(uid) => setActivePerk(getOrAssignPerkForChild(uid).perk)}
            onContinue={enterModesFromFaceCheck}
            onBack={home}
          />
        )}

        {/* Mode Selection */}

        {screen === 'mode' && (
          <section className="standard-panel">

            <div className="section-heading">
              <span className="eyebrow">
                Choose how you want to play
              </span>

              <h1>How would you like to play?</h1>

              <p>
                Use real hand gestures or calibrated eye tracking with two cameras.
              </p>
            </div>

            <div className="mode-grid">

              <button
                className="mode-card"
                onClick={() => chooseMode('hand')}
              >
                <span className="mode-icon">👆</span>
                <h2>Hand Gestures</h2>
                <p>
                  Use your hand to point and choose an object.
                </p>
                <span className="card-action">
                  Choose this way →
                </span>
              </button>

              <button
                className="mode-card"
                onClick={() => chooseMode('eye')}
              >
                <span className="mode-icon">👀</span>
                <h2>Eye Tracking</h2>
                <p>
                  Look at a camera preview and hold your gaze on a detected object for 1.5 seconds.
                </p>
                <span className="card-action">
                  Choose this way →
                </span>
              </button>

            </div>

            {socketError && (
              <p className="error-note">{socketError}</p>
            )}

            <button className="text-btn" onClick={home}>
              ← Back
            </button>

          </section>
        )}

        {/* Hand Gesture Tutorial */}

        {screen === 'hand' && (
          <section className="standard-panel">

            <div className="section-heading">
              <span className="eyebrow">Let’s get ready</span>
              <h1>Let’s learn the hand gesture!</h1>
              <p>Follow these three simple steps.</p>
            </div>

            <div className="steps-grid">

              <article className="step-card">
                <span>🖐️</span>
                <b>1. Show your hand</b>
                <p>
                  Keep your hand where the camera can see it.
                </p>
              </article>

              <article className="step-card">
                <span>👆</span>
                <b>2. Move your hand</b>
                <p>
                  Point towards the object you want to choose.
                </p>
              </article>

              <article className="step-card">
                <span>🤏</span>
                <b>3. Pinch to choose</b>
                <p>
                  Bring your finger and thumb together to select.
                </p>
              </article>

            </div>

            <div className="info-banner">
              Tracking:
              <b>{backend?.tracking ? 'Detected' : 'Not detected'}</b>
              {' · '}
              Last gesture:
              <b>{backend?.last_gesture || 'None yet'}</b>
            </div>

            <div className="button-row">
              <button
                className="text-btn"
                onClick={() => setScreen('mode')}
              >
                Back
              </button>

              <button
                className="primary-btn"
                onClick={() => setScreen('camera')}
              >
                Continue →
              </button>
            </div>

          </section>
        )}

        {/* Eye Tracking Calibration — real face camera, no fabricated gaze */}
        {screen === 'eye' && (
          <GazeCalibration onContinue={() => setScreen('camera')}
                           onBack={() => setScreen('mode')} />
        )}

        {/* Camera and Object Setup */}

        {screen === 'camera' && (
          <section className="standard-panel">

            <div className="section-heading">
              <span className="eyebrow">Almost ready</span>
              <h1>Let’s get things ready!</h1>
              <p>Make sure the objects are easy to see.</p>
            </div>

            <div className="setup-grid">

              <CameraPreview showAR arSnapshot={connected ? arSnapshot : null} />

              <div className="setup-side">

                <h2>Object area</h2>

                <div className="object-row">
                  <span>🍎</span>
                  <span>📘</span>
                  <span>🥤</span>
                </div>

                <div className="readiness">
                  <b>
                    {engineMode === 'gaze' ? 'Hand camera (not used for gaze)' : 'Hand-tracking camera'}: {backend?.camera_ready ? 'Ready' : 'Not ready'}
                  </b>
                  <p>
                    This readiness belongs to hand tracking, not the separate YOLO object detector.
                  </p>
                </div>

                <div className={`readiness ${
                  backend?.lighting === 'low' ? 'warning' : ''
                }`}>
                  <b>Lighting: {backend?.lighting || 'unknown'}</b>
                  <p>
                    {backend?.lighting === 'low'
                      ? 'Increase lighting to improve tracking.'
                      : 'Lighting status from backend.'}
                  </p>
                </div>

                <div className="readiness">
                  <b>Object detector: {backend?.object_detection_active ? 'Active' : 'Inactive'}</b>
                  <p>{detections.length ? `${detections.length} object(s) detected` : 'No verified objects in the current frame'}</p>
                </div>

                <div className="readiness">
                  <b>Device</b>
                  <p>
                    {backend?.connected_device ||
                      'No registered device detected'}
                  </p>
                </div>

              </div>
            </div>

            <div className="button-row">

              <button
                className="text-btn"
                onClick={() =>
                  setScreen(mode === 'hand' ? 'hand' : 'eye')
                }
              >
                Back
              </button>

              <button
                className="primary-btn"
                disabled={!connected || !backend}
                onClick={() => {
                  setLocalSelection('');
                  setScreen(nextScreenAfterSetup(backend));
                }}
              >
                {backend?.completed ? 'View results →' : 'Open game →'}
              </button>

            </div>

          </section>
        )}

        {/* Game Screen */}

        {screen === 'game' && (
          <section className="game-layout">

            <div className="game-main">

              <div className="game-topline">

                <span className="tag">
                  {engineMode === 'gaze'
                    ? '👀 EYE TRACKING'
                    : '👆 HAND GESTURES'}
                </span>

                <span className="question-count">
                  {total
                    ? `Question ${questionNo} of ${total}`
                    : 'Waiting for question'}
                </span>

              </div>

              <div className="progress-track">
                <span style={{
                  width: `${
                    total
                      ? (questionDone / total) * 100
                      : 0
                  }%`
                }} />
              </div>

              {faceCheckStarted && activePerk && (
                <ChildPerkBanner
                  perk={activePerk}
                  questionDone={questionDone}
                  total={total || 5}
                  firstTryCorrect={backend?.first_try_correct || 0}
                  compact
                  soundMuted={perkSoundMuted}
                  onToggleSound={() => setPerkSoundMuted(v => !v)}
                />
              )}

              <h1>
                {question?.prompt ||
                  'Waiting for the backend question…'}
              </h1>

              <p className={`game-instruction ${guidance.hint && !(backend?.show_hint && question?.hint) ? 'adaptive-emphasis' : ''}`}>
                Choose the object that matches the question.
              </p>

              {engineMode === 'gaze' ? (
                <GazeGamePreview gaze={backend?.gaze_selection} arSnapshot={connected ? arSnapshot : null} />
              ) : (
              <div className="object-stage">

                <span className="big-object" aria-hidden="true">🔎</span>

                <span className="stage-caption">
                  Find the object! The answer is not shown here.
                </span>
                <span className="detection-note">
                  {detections.length
                    ? `${detections.length} real object detection(s) received`
                    : 'Waiting for real object detections'}
                </span>

              </div>
              )}

              {backend?.show_hint && question?.hint && (
                <p className={`hint-note ${guidance.hint ? 'adaptive-emphasis' : ''}`}>💡 Hint: {question.hint}</p>
              )}
              {notices.map(notice => (
                <p key={notice.code} className={notice.blocking ? 'warning-note' : 'hint-note'} role="status">
                  {notice.message}
                </p>
              ))}
              {backend?.input_blocked && (
                <p className="warning-note">Selections are blocked until sensors are ready.</p>
              )}
              {engineMode === 'gesture' && backend?.hand_selection?.hint && (
                <p className="hint-note" role="status">
                  Hand selection: {backend.hand_selection.hint}
                </p>
              )}

              {choices.length ? (

                <div className="choices-grid">

                  {choices.map(choice => (

                    <button
                      className={`answer-card ${
                        localSelection === choice ? 'selected' : ''
                      }`}
                      key={choice}
                      onClick={() => mousePreview(choice)}
                      title="Local preview only; does not submit an answer"
                    >

                      <span>{icons[choice] || '❔'}</span>
                      <b>{choice}</b>

                    </button>

                  ))}

                </div>

              ) : (

                <p className="info-banner">
                  No active backend question is available yet.
                </p>

              )}

              <p className="dev-note">
                Mouse selection is a local UI preview only;
                it is not sent to the backend. Sensor selections
                are processed by the backend.
              </p>

              {localSelection && (
                <p className="preview-note">
                  Local preview selection:
                  <b>{localSelection}</b>
                  {' — not sent to backend.'}
                </p>
              )}

            </div>

            <aside className="game-aside">

              {engineMode === 'gaze' ? (
                <p className="gaze-small-status">Look at the object in the large preview to the left. Hold your eyes there for 1.5 seconds.</p>
              ) : <CameraPreview compact showAR arSnapshot={connected ? arSnapshot : null} />}

              <h3>Your progress</h3>

              <div className="progress-number">
                  {questionDone}
                <small> / {total || '—'}</small>
              </div>

              <p>{status}</p>

              <div className="mini-stars" aria-label={`${questionDone} of ${total || '0'} questions completed`}>
                {stars.map((earned, i) => (
                  <span key={i} className={earned ? 'earned' : 'unearned'} aria-hidden="true">★</span>
                ))}
              </div>

              <div className="sensor-note">

                <b>Sensor connection</b>

                <span>
                  {connected
                    ? 'Backend connected'
                    : 'Waiting for backend'}
                </span>

                <span>
                  Object detector: {backend?.object_detection_active ? 'Active' : 'Inactive'}
                </span>

                <span>
                  Visible objects: {detections.map(d => `${d.object} (${d.target_id})`).join(', ') || 'none'}
                </span>

                <span>
                  Tracking: {backend?.tracking
                    ? 'Detected'
                    : 'Not detected'}
                </span>

                <span>
                  Hand camera: {backend?.camera_ready
                    ? 'Ready'
                    : 'Not ready'}
                </span>
                <span>
                  Pinch stage: {backend?.hand_selection?.phase || 'Not connected'}
                </span>
                {engineMode === 'gaze' && <span>
                  Real gaze calibration: {backend?.gaze_selection?.calibrated ? 'Ready' : 'Not ready'}
                  {' · '}Dwell: {backend?.gaze_selection?.phase || 'not connected'}
                </span>}

                <span>
                  Gesture: {backend?.last_gesture || '—'}
                </span>

                <span>
                  Lighting: {backend?.lighting || 'unknown'}
                </span>

                <span>
                  Device: {backend?.connected_device || '—'}
                </span>

              </div>

            </aside>

          </section>
        )}

        {/* Feedback Screen */}

        {screen === 'feedback' && (
          <section className="standard-panel feedback-panel">

            <div className={`feedback-icon ${feedbackType}`}>
              {feedbackType === 'correct' ? '🎉' : '💛'}
            </div>

            <span className="eyebrow">
              Backend game update
            </span>

            <h1>
              {feedbackType === 'correct'
                ? 'Great job!'
                : 'Almost there!'}
            </h1>

            <p>
              {feedbackType === 'correct'
                ? 'The backend confirmed a correct selection.'
                : 'The backend recorded an incorrect selection. Try the same question again.'}
            </p>

            <p className="backend-status-line">
              Backend status: {status}
            </p>

            {faceCheckStarted && activePerk && (
              <ChildPerkBanner
                perk={activePerk}
                questionDone={questionDone}
                total={total || 5}
                firstTryCorrect={backend?.first_try_correct || 0}
                compact
                soundMuted={perkSoundMuted}
                onToggleSound={() => setPerkSoundMuted(v => !v)}
              />
            )}

            <button
              className={`primary-btn ${guidance.next ? 'adaptive-emphasis' : ''}`}
              onClick={continueAfterFeedback}
              disabled={nextPending.current}
            >
              {feedbackType === 'correct'
                ? (backend?.completed ? 'View results →' : backend?.awaiting_next ? 'Next Object →' : 'Continue →')
                : 'Try again →'}
            </button>

          </section>
        )}

        {/* Results Screen */}

        {screen === 'results' && (
          <section className="standard-panel results-panel">

            <div className="results-art">
              🏆 ⭐ 🎈
            </div>

            <span className="eyebrow">
              You did it!
            </span>

            <h1>
              Great job completing the activity!
            </h1>

            <div className="results-stats">

              <div>
                <strong>
                  {questionDone}
                  /{total}
                </strong>

                <span>Questions completed</span>
              </div>

              <div>
                <strong>
                  {backend?.first_try_correct || 0}/{total}
                </strong>

                <span>Correct on first try</span>
              </div>

            </div>

            <p>
              Wrong attempts: {backend?.wrong_attempts || 0}
            </p>

            {faceCheckStarted && activePerk && (
              <ChildPerkBanner
                perk={activePerk}
                questionDone={questionDone}
                total={total || 5}
                firstTryCorrect={backend?.first_try_correct || 0}
                compact
                soundMuted={perkSoundMuted}
                onToggleSound={() => setPerkSoundMuted(v => !v)}
              />
            )}

            <div className="button-row centered">

              <button
                className="primary-btn"
                onClick={restart}
              >
                ↻ Play again
              </button>

              <button
                className="secondary-btn"
                onClick={home}
              >
                ⌂ Back to home
              </button>

            </div>

          </section>
        )}

      </div>

      {/* Footer */}

      <footer className="footer">

        <span>
          Little Explorers · HCI Phase IV
        </span>

        <span className="footer-status">
          Backend: {connected ? 'Connected' : 'Not connected'}
          {' · '}
          {backend?.event_source || 'No event source'}
          {isDemo ? ' · DEMO DATA' : ''}
        </span>

      </footer>

      {socketError && (
        <div className="socket-error" role="status">
          {socketError}
        </div>
      )}

    </main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
