// Phase IV proposed API. Keep transport isolated for Ramadan's final contract.
export const PACKS = ['guest', 'beginner', 'advanced'];
export const OBJECTS = ['apple', 'book', 'cup'];
export const API_ROOT = 'http://127.0.0.1:8771/api/questions';
const validPack = pack => PACKS.includes(pack);
export function questionPayload(row) {
  if (!row || !validPack(row.pack)) throw new Error('Choose a valid pack.');
  const {pack, answer, choices, enabled, order_index} = row;
  const prompt = typeof row.prompt === 'string' ? row.prompt.trim() : '';
  const hint = typeof row.hint === 'string' ? row.hint.trim() : '';
  if (!prompt || !hint) throw new Error('Prompt and hint are required.');
  if (!Array.isArray(choices) || choices.length !== 3 || new Set(choices).size !== 3 ||
      !choices.every(c => OBJECTS.includes(c)) || !choices.includes(answer)) throw new Error('Use apple, book and cup exactly once; choose a supported answer.');
  if (typeof enabled !== 'boolean' || !Number.isSafeInteger(order_index) || order_index < 0) throw new Error('Provide a nonnegative whole-number order and valid enabled status.');
  return {pack, prompt, answer, hint, choices:[...choices], enabled, order_index};
}
function rowId(id) {
  // Restrict path segments; no traversal or arbitrary URL.
  if (!(typeof id === 'string' || Number.isSafeInteger(id)) || !/^[A-Za-z0-9_-]{1,128}$/.test(String(id))) throw new Error('Invalid question ID.');
  return String(id);
}
export function parseQuestions(data, pack) {
  const rows = Array.isArray(data) ? data : data?.questions;
  if (!validPack(pack) || !Array.isArray(rows)) throw new Error('Unexpected question-list response. Confirm API contract.');
  const ids = new Set();
  return rows.map(row => {
    const id = rowId(row?.id);
    if (ids.has(id) || row.pack !== pack) throw new Error('Duplicate ID or wrong pack in response.');
    ids.add(id);
    return {...questionPayload(row), id:row.id};
  }).sort((a,b) => a.order_index-b.order_index);
}
export function blankQuestion(pack, rows = []) {
  if (!validPack(pack)) throw new Error('Invalid pack.');
  return {pack, prompt:'', hint:'', answer:'apple', choices:[...OBJECTS], enabled:false,
    order_index:rows.length ? Math.max(...rows.map(r=>r.order_index))+1 : 0};
}
export function createTeacherApi(fetcher = globalThis.fetch, timeout = 5000) {
  async function request(url, method, body) {
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(),timeout);
    try {
      let response;
      try { response = await fetcher(url,{method, signal:controller.signal, cache:'no-store', credentials:'omit', redirect:'error',
        ...(body ? {headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {})}); }
      catch { throw new Error(method === 'GET' ? 'Content service unavailable. Start Ramadan’s API and check origin settings.' : 'Request outcome unknown. Reload the pack before trying again.'); }
      if (!response.ok) {
        let detail = '';
        try { const data = await response.json(); if (typeof data?.error === 'string') detail = data.error.slice(0,300); else if(typeof data?.detail === 'string') detail=data.detail.slice(0,300); } catch {}
        throw new Error(`API ${response.status}${detail ? ': '+detail : ' — request rejected'}`);
      }
      if (method === 'GET') {
        try { return await response.json(); } catch { throw new Error('Invalid API response.'); }
      }
      // A 2xx mutation is followed by a fresh GET. Never invent local saved rows.
    } finally { clearTimeout(timer); }
  }
  return {
    async list(pack) { if (!validPack(pack)) throw new Error('Invalid pack.'); return parseQuestions(await request(`${API_ROOT}?pack=${pack}`,'GET'),pack); },
    async create(row) { await request(API_ROOT,'POST',questionPayload(row)); },
    async update(id,row) { await request(`${API_ROOT}/${rowId(id)}`,'PATCH',questionPayload(row)); },
    async remove(id) { await request(`${API_ROOT}/${rowId(id)}`,'DELETE'); },
    async swap(deactivateId,activateId) {
      await request(`${API_ROOT}/swap`,'POST',{deactivate_id:rowId(deactivateId),activate_id:rowId(activateId)});
    }
  };
}
