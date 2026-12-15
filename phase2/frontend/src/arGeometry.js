// Pure visual helpers. No game commands, question answers or synthetic detection inputs.
export const AR_MAX_AGE_MS = 2500;
export function freshAt(at, now, maxAge = AR_MAX_AGE_MS) {
  return Number.isFinite(at) && Number.isFinite(now) && now >= at && now - at < maxAge;
}
export function paintedRect(rect, naturalWidth, naturalHeight) {
  if (![rect?.left, rect?.top, rect?.width, rect?.height, naturalWidth, naturalHeight].every(Number.isFinite)
      || Math.min(rect.width, rect.height, naturalWidth, naturalHeight) <= 0) return null;
  const scale = Math.min(rect.width / naturalWidth, rect.height / naturalHeight);
  const width = naturalWidth * scale, height = naturalHeight * scale;
  return { left: rect.left + (rect.width - width) / 2, top: rect.top + (rect.height - height) / 2, width, height };
}
export function realARTargets(snapshot, loadedAt, now) {
  const state = snapshot?.state;
  if (!freshAt(snapshot?.receivedAt, now) || !freshAt(loadedAt, now) ||
      state?.object_detection_active !== true || state.object_detection_source !== 'yolo' ||
      !Array.isArray(state.detected_objects)) return [];
  const seen = new Set();
  return state.detected_objects.filter(item => {
    const b = item?.box;
    if (!['apple', 'cup', 'book'].includes(item?.object) || typeof item.target_id !== 'string' ||
        !item.target_id || seen.has(item.target_id) || !b ||
        ![b.x_min,b.y_min,b.x_max,b.y_max].every(n => Number.isFinite(n) && n >= 0 && n <= 1) ||
        b.x_min >= b.x_max || b.y_min >= b.y_max) return false;
    seen.add(item.target_id);
    return true;
  }).slice(0, 6);
}
export function gemPlacement(box, width, height, mirrored = false) {
  if (![width,height].every(n => Number.isFinite(n) && n > 0)) return null;
  const center = (box.x_min + box.x_max) / 2;
  const size = Math.min(68, Math.max(30, (box.x_max-box.x_min)*width*.48), width/4, height/4);
  const anchorX = (mirrored ? 1-center : center) * width;
  const anchorY = box.y_min * height;
  const x = Math.min(width-size/2, Math.max(size/2, anchorX));
  // Prefer above the physical object, then below if space is unavailable.
  const below = box.y_max * height + size/2 + 5;
  const above = anchorY-size/2-5;
  // If neither fits, omit rather than obscure the selectable object.
  const y = above >= size/2 ? above : below <= height-size/2 ? below : null;
  return y === null ? null : { x, y, size, anchorX, anchorY: y === below ? box.y_max*height : anchorY };
}
