// Original low-poly bipyramid: 3D vertices, triangle faces, perspective projection,
// back-face culling and depth sorting. Rendered as SVG polygons, no external assets.
const vertices = [[0,-1.25,0], [1,0,0], [0,0,1], [-1,0,0], [0,0,-1], [0,1.25,0]];
const faces = [[0,1,2],[0,2,3],[0,3,4],[0,4,1],[5,2,1],[5,3,2],[5,4,3],[5,1,4]];
const colors = ['#fff0a3','#ffda69','#f4ae39','#e78a24','#f5bc45','#d77a22','#c2681b','#ffdd74'];
export function projectGem(yaw = .55, pitch = -.18) {
  const c = Math.cos(yaw), s = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
  const v = vertices.map(([x,y,z]) => {
    const a = x*c+z*s, b = -x*s+z*c;
    return [a,y*cp-b*sp,y*sp+b*cp];
  });
  const projected = v.map(([x,y,z]) => [50+x*130/(3.8-z),50+y*130/(3.8-z)]);
  return faces.map((ids,i) => {
    const [a,b,c] = ids.map(j=>projected[j]);
    const winding = (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
    return { points: ids.map(j=>projected[j]), depth: ids.reduce((sum,j)=>sum+v[j][2],0)/3, fill: colors[i], winding };
  }).filter(face=>face.winding>0).sort((a,b)=>a.depth-b.depth);
}
