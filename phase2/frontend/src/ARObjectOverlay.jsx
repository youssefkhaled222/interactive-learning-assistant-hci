import React, { useEffect, useLayoutEffect, useState } from 'react';
import { paintedRect, realARTargets, gemPlacement } from './arGeometry.js';
import { projectGem } from './arMesh.js';

const faces = projectGem();
/** Purely visual augmentation. Never intercepts input or sends commands. */
export default function ARObjectOverlay({ imageRef, stageRef, snapshot, loadedAt }) {
  const [rect, setRect] = useState(null);
  const [now, setNow] = useState(() => performance.now());
  useLayoutEffect(() => {
    const image = imageRef.current, stage = stageRef.current;
    if (!image || !stage) return;
    const measure = () => {
      const r = image.getBoundingClientRect(), parent = stage.getBoundingClientRect();
      const next = paintedRect({left:r.left-parent.left,top:r.top-parent.top,width:r.width,height:r.height},
        image.naturalWidth,image.naturalHeight);
      setRect(old => old && next && Object.keys(next).every(key=>old[key]===next[key]) ? old : next);
    };
    measure();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    observer?.observe(image);
    observer?.observe(stage);
    image.addEventListener('load',measure);
    window.addEventListener('resize',measure);
    return () => { observer?.disconnect(); image.removeEventListener('load',measure); window.removeEventListener('resize',measure); };
  }, [imageRef,stageRef]);
  useEffect(() => {
    const timer = setInterval(()=>setNow(performance.now()),150);
    return ()=>clearInterval(timer);
  }, []);
  // Receipt/load timestamps may be newer than the last watchdog tick.
  const current = Math.max(now, snapshot?.receivedAt ?? 0, loadedAt ?? 0);
  if (!rect) return null;
  const targets = realARTargets(snapshot,loadedAt,current);
  const gems = targets.map(target=>({id:target.target_id, placement:gemPlacement(target.box,rect.width,rect.height)}))
    .filter(item=>item.placement);
  if (!gems.length) return null;
  return <svg className="ar-overlay" aria-hidden="true" focusable="false"
      viewBox={`0 0 ${rect.width} ${rect.height}`} style={rect}>
    {gems.map(({id,placement:p})=><g key={id} data-ar-target={id}>
      <line x1={p.anchorX} y1={p.anchorY} x2={p.x} y2={p.y} stroke="#fff4c5" strokeWidth="1.5" strokeDasharray="3 3" />
      <svg x={p.x-p.size/2} y={p.y-p.size/2} width={p.size} height={p.size} viewBox="0 0 100 100">
        {faces.map((face,i)=><polygon key={i} points={face.points.map(point=>point.join(',')).join(' ')}
          fill={face.fill} stroke="#874410" strokeWidth="1.2" strokeLinejoin="round" />)}
      </svg>
    </g>)}
  </svg>;
}
