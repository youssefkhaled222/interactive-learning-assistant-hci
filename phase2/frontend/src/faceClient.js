/** Loopback-only HTTP client for live Face Recognition Check and opt-in enrollment. */
export const FACE_API = 'http://127.0.0.1:8772';

export async function getFaceStatus() {
  const response = await fetch(`${FACE_API}/status`, { cache: 'no-store' });
  if (!response.ok) throw new Error(`Face service HTTP ${response.status}`);
  return response.json();
}

export async function sendFaceCommand(path, payload = {}) {
  const response = await fetch(`${FACE_API}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    cache: 'no-store',
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Face service HTTP ${response.status}`);
  return result;
}
