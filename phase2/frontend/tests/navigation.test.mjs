import test from 'node:test';
import assert from 'node:assert/strict';
import { createNavigationGate, freshIntent, navigationRoute, navigationHint } from '../src/navigation.js';
const now = 10000;
const evt = (id=1, action='confirm', source='mediapipe-hand', time=now) => ({id,action,source,issued_at_ms:time});
const state = (e, extra={}) => ({phase4:{navigation_event:e}, ...extra});
const ctx = (screen, extra={}) => ({enabled:true,connected:true,backend:{mode:'gesture'},screen,...extra});
const route = (screen, action, extra={}, source='mediapipe-hand') => navigationRoute(evt(1,action,source),ctx(screen,extra),now);
test('initial snapshot is ignored even if fresh; first later intent works',()=>{
  const gate=createNavigationGate(); assert.equal(gate.receive(state(evt()),now),null);
  assert.deepEqual(gate.receive(state(evt(2)),now),evt(2));
});
test('empty initial snapshot permits later first intent',()=>{
  const gate=createNavigationGate(); gate.receive({},now); assert.deepEqual(gate.receive(state(evt()),now),evt());
});
test('same ID, older IDs, and repeats after null state are rejected',()=>{
  const gate=createNavigationGate(); gate.receive({},now); gate.receive(state(evt(3)),now);
  assert.equal(gate.receive(state(evt(3,'next')),now),null); gate.receive(state(null),now);
  assert.equal(gate.receive(state(evt(2)),now),null);
});
test('reconnect ignores initial snapshot and earlier time/ID even after empty snapshot',()=>{
  const gate=createNavigationGate(); gate.receive({},now); gate.receive(state(evt(5)),now);
  gate.beginConnection(); assert.equal(gate.receive(state(evt(5)),now),null);
  assert.deepEqual(gate.receive(state(evt(6)),now),evt(6));
  gate.beginConnection(); gate.receive({},now); assert.equal(gate.receive(state(evt(5)),now),null);
  assert.deepEqual(gate.receive(state(evt(7)),now),evt(7));
});
test('broker restart can use smaller IDs with newer timestamps',()=>{
  const gate=createNavigationGate(); gate.receive({},now); gate.receive(state(evt(50)),now);
  gate.beginConnection(); gate.receive({},now+100); assert.deepEqual(gate.receive(state(evt(1,'confirm','mediapipe-hand',now+100)),now+100),evt(1,'confirm','mediapipe-hand',now+100));
});
test('malformed, future, unsupported, and exactly expired events fail closed',()=>{
  for(const e of [null,evt('1'),evt(0),evt(1,'game.select'),evt(1,'confirm','simulator'),evt(1,'confirm','mediapipe-hand',now+1),evt(1,'confirm','mediapipe-hand',now-1000),{...evt(),issued_at_ms:NaN}]) assert.equal(freshIntent(e,now),false);
  assert.equal(freshIntent(evt(1,'confirm','mediapipe-hand',now-999),now),true);
});
test('expired event ID is consumed and cannot be replayed with a new time',()=>{
  const gate=createNavigationGate(); gate.receive({},now); assert.equal(gate.receive(state(evt(1,'confirm','mediapipe-hand',now-1000)),now),null);
  assert.equal(gate.receive(state(evt(1)),now),null);
});
test('demo and simulator states cannot produce menu actions',()=>{
  const gate=createNavigationGate(); gate.receive({},now);
  assert.equal(gate.receive(state(evt(),{demo_mode:true}),now),null);
  assert.equal(gate.receive(state(evt(2),{event_source:'simulator'}),now),null);
});
test('opt-in, connection, backend state and socket success are mandatory',()=>{
  for(const extra of [{enabled:false},{connected:false},{backend:null},{socketError:'error'},{demo:true}]) assert.equal(route('welcome','confirm',extra),null);
  assert.equal(navigationRoute(evt(),ctx('welcome'),now+1000),null);
});
test('welcome supports independent avatar/theme cycling and optional skip',()=>{
  assert.equal(route('welcome','choice_a'),'cycle-avatar'); assert.equal(route('welcome','choice_b'),'cycle-theme');
  assert.equal(route('welcome','skip'),'skip-avatar'); assert.equal(route('welcome','confirm'),'start');
  assert.equal(route('welcome','confirm',{},'mediapipe-gaze'),null);
});
test('mode choices and hand tutorial use explicit route whitelist',()=>{
  assert.equal(route('mode','choice_a'),'choose-hand'); assert.equal(route('mode','choice_b'),'choose-eye');
  assert.equal(route('mode','confirm'),null); assert.equal(route('mode','back'),'home');
  assert.equal(route('hand','confirm'),'setup'); assert.equal(route('hand','back'),'mode');
});
test('camera route requires matching selected mode and gaze calibration',()=>{
  assert.equal(route('camera','confirm',{mode:'eye'}),null);
  assert.equal(route('camera','confirm',{backend:{mode:'gaze',gaze_selection:{calibrated:false}}},'mediapipe-gaze'),null);
  assert.equal(route('camera','confirm',{backend:{mode:'gaze',gaze_selection:{calibrated:true}}},'mediapipe-gaze'),'open-game');
  assert.equal(route('camera','confirm',{backend:{mode:'gaze',gaze_selection:{calibrated:true}}}),null);
  assert.equal(route('camera','confirm'),'open-game'); assert.equal(route('camera','back'),'tutorial');
});
test('eye calibration and gameplay cannot be bypassed by any menu event',()=>{
  for(const screen of ['eye','game','unknown']) for(const a of ['confirm','next','back','pause','choice_a','choice_b','skip']) assert.equal(route(screen,a),null);
});
test('feedback next is permitted only with correct authoritative state',()=>{
  const extra={feedbackType:'correct',backend:{mode:'gesture',awaiting_next:true}};
  assert.equal(route('feedback','next',extra),'feedback-next'); assert.equal(route('feedback','next',{...extra,pending:true}),null);
  assert.equal(route('feedback','next',{feedbackType:'correct'}),null);
  assert.equal(route('feedback','next',{feedbackType:'correct',backend:{mode:'gesture',completed:true}}),'feedback-next');
  assert.equal(route('feedback','confirm',{feedbackType:'incorrect'}),'feedback-next'); assert.equal(route('feedback','back',extra),null);
});
test('restart and back are limited to completed sessions; no pretend pause',()=>{
  const extra={backend:{mode:'gesture',completed:true}};
  assert.equal(route('results','confirm',extra),'restart'); assert.equal(route('results','back',extra),'home');
  assert.equal(route('results','confirm'),null); assert.equal(route('results','pause',extra),null);
  assert.match(navigationHint('eye'),/grown-up/);
});
