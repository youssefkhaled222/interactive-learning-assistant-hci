import React, {useState, useRef} from 'react';
import {PACKS, OBJECTS, blankQuestion, questionPayload, createTeacherApi} from './teacherApi.js';
import './teacherDashboard.css';
const api = createTeacherApi();
export default function TeacherDashboard({onClose, backend}) {
  const [pack,setPack] = useState('guest');
  const [rows,setRows] = useState(null);
  const [draft,setDraft] = useState(null);
  const [swapPick,setSwapPick] = useState({});
  const [busy,setBusy] = useState(false);
  const [message,setMessage] = useState('Select a pack and load its questions.');
  const [error,setError] = useState('');
  const lock = useRef(false);
  const inactiveRows = rows ? rows.filter(r => !r.enabled) : [];
  function changePack(value) { setPack(value); setRows(null); setDraft(null); setSwapPick({}); setError(''); setMessage('Load this pack to continue.'); }
  async function execute(operation, success, mutation=false) {
    if (lock.current) return;
    lock.current=true; setBusy(true); setError(''); setMessage('');
    try {
      if (operation) { await operation(); setDraft(null); }
      const actual = await api.list(pack);
      setRows(actual); setSwapPick({}); setMessage(success);
    } catch(e) {
      setRows(null); setDraft(null); setSwapPick({}); setError(`${e.message}${mutation?' Reload the pack to check current server state.':''}`);
    } finally { lock.current=false; setBusy(false); }
  }
  function save(e) {
    e.preventDefault();
    if (!draft || !rows || lock.current) return;
    let body;
    try { body=questionPayload(draft); } catch(e) {setError(e.message);return;}
    if (!window.confirm('Save this question to the selected content pack?')) return;
    execute(()=>draft.id == null ? api.create(body) : api.update(draft.id,body),'Server accepted save; pack reloaded.',true);
  }
  function remove(row) {
    if (lock.current || !rows || !window.confirm(`Request deletion or deactivation of “${row.prompt}”? The server will enforce pack rules.`)) return;
    execute(()=>api.remove(row.id),'Server accepted removal; pack reloaded.',true);
  }
  function replace(activeRow) {
    const activateId = swapPick[activeRow.id] || inactiveRows[0]?.id;
    const replacement = inactiveRows.find(r => String(r.id) === String(activateId));
    if (lock.current || !rows || !replacement) return;
    if (!window.confirm(`Replace active question “${activeRow.prompt}” with “${replacement.prompt}”? The running game session stays unchanged until restart.`)) return;
    execute(()=>api.swap(activeRow.id, replacement.id),'Questions swapped atomically; restart the game session to use the new pack.',true);
  }
  const field=(name,value)=>setDraft(d=>({...d,[name]:value}));
  return <section className="teacher-dashboard" aria-labelledby="teacher-title">
    <div className="teacher-heading"><div><span className="eyebrow">Grown-up tools</span><h1 id="teacher-title">Teacher content dashboard</h1></div><button type="button" disabled={busy} onClick={onClose}>Back to welcome</button></div>
    <p>Manage the questions used by Guest, Beginner and Advanced contexts. Changes are submitted to the local content service, not directly to the game.</p>
    {backend?.content_source && <p className="teacher-note">Live game snapshot: <strong>{backend.content_source}</strong>{backend.content_revision != null ? ` (revision ${backend.content_revision})` : ''}. Saved edits apply at the next session start or restart.</p>}
    <p className="teacher-note">Classroom prototype. Adult supervision required; this screen is not authentication. The backend controls teacher access, pack validity and when edits become active.</p>
    <fieldset disabled={busy} className="teacher-controls"><legend>Content pack</legend>
      <label>Pack <select value={pack} onChange={e=>changePack(e.target.value)}>{PACKS.map(p=><option key={p} value={p}>{p[0].toUpperCase()+p.slice(1)}</option>)}</select></label>
      <button type="button" onClick={()=>execute(null,'Questions loaded from content service.')}>Load / refresh</button>
      <button type="button" disabled={!rows || !!draft} onClick={()=>{setDraft(blankQuestion(pack,rows));setError('');}}>Add question</button>
    </fieldset>
    <div role="status" aria-live="polite">{busy?'Contacting content service…':message}</div>
    {error && <p role="alert" className="teacher-error">{error}</p>}
    {rows && <><p><strong>{rows.filter(r=>r.enabled).length} active / {rows.length} total</strong> · A playable pack needs five valid active questions. The server validates the complete pack.</p>
      <div className="teacher-table-wrap"><table><caption>Questions in {pack} pack</caption><thead><tr><th>Order</th><th>Prompt and hint</th><th>Answer</th><th>Status</th><th>Actions</th></tr></thead><tbody>{rows.map(r=><tr key={r.id}><td>{r.order_index}</td><td><strong>{r.prompt}</strong><br/>{r.hint}</td><td>{r.answer}</td><td>{r.enabled?'Active':'Inactive'}</td><td><button disabled={busy} onClick={()=>{setDraft({...r,choices:[...r.choices]});setError('');}}>Edit</button> <button disabled={busy} onClick={()=>remove(r)}>Remove</button>{r.enabled && inactiveRows.length > 0 && <> <select aria-label={`Replacement for ${r.prompt}`} disabled={busy} value={swapPick[r.id] || inactiveRows[0].id} onChange={e=>setSwapPick(p=>({...p,[r.id]:e.target.value}))}>{inactiveRows.map(cand=><option key={cand.id} value={cand.id}>{cand.prompt}</option>)}</select> <button type="button" disabled={busy} onClick={()=>replace(r)}>Swap</button></>}</td></tr>)}</tbody></table></div>
      {!rows.length && <p>No questions returned.</p>}
    </>}
    {draft && <form onSubmit={save} className="teacher-form"><fieldset disabled={busy}><legend>{draft.id == null?'New question':'Edit question'}</legend>
      <label>Prompt<textarea required value={draft.prompt} onChange={e=>field('prompt',e.target.value)}/></label>
      <label>Hint<textarea required value={draft.hint} onChange={e=>field('hint',e.target.value)}/></label>
      <label>Correct answer<select value={draft.answer} onChange={e=>field('answer',e.target.value)}>{OBJECTS.map(o=><option key={o}>{o}</option>)}</select></label>
      <label>Choice order<select value={draft.choices.join(',')} onChange={e=>field('choices',e.target.value.split(','))}>{OBJECTS.flatMap(a=>OBJECTS.filter(b=>b!==a).map(b=>[a,b,OBJECTS.find(c=>c!==a&&c!==b)])).map(c=><option key={c.join(',')} value={c.join(',')}>{c.join(' / ')}</option>)}</select></label>
      <label>Order index<input type="number" min="0" step="1" required value={Number.isNaN(draft.order_index)?'':draft.order_index} onChange={e=>field('order_index',e.target.valueAsNumber)}/></label>
      <label className="teacher-check"><input type="checkbox" checked={draft.enabled} onChange={e=>field('enabled',e.target.checked)}/> Active question</label>
      <p>New questions default to inactive to preserve the playable pack. The server may reject changes that would invalidate the pack.</p>
      <div className="teacher-actions"><button type="submit">Save question</button><button type="button" onClick={()=>{setDraft(null);setError('');}}>Cancel</button></div>
    </fieldset></form>}
  </section>;
}
