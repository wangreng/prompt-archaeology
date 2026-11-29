const assert=require('node:assert/strict');
const {pack,blobPath,lines}=require('../pa/static/ontology_layout.js');
for(const width of [300,700,1100]){
 const rows=Array.from({length:24},(_,i)=>({id:'n-'+i,count:i%7}));
 const a=pack(rows,width);assert.equal(a.nodes.length,rows.length);assert.deepEqual(a,pack([...rows].reverse(),width));
 for(const n of a.nodes){assert(n.x-n.r>=0&&n.x+n.r<=width);assert(n.y-n.r>=0&&n.y+n.r<=a.height);}
 for(let i=0;i<a.nodes.length;i++)for(let j=i+1;j<a.nodes.length;j++){const a1=a.nodes[i],b=a.nodes[j];assert(Math.hypot(a1.x-b.x,a1.y-b.y)>=a1.r+b.r+19.9);}
}
assert.deepEqual(pack([]).nodes,[]);assert.equal(blobPath(100,'stable'),blobPath(100,'stable'));
assert(lines('A very long source label with several words',18).every(s=>s.length<=18));
console.log('PASS: deterministic collision-free packing at narrow/medium/desktop widths; empty layout and label wrapping.');
// Sparse drilled levels and dense pages must share balanced canvas margins.
for(const width of [280,390,700,1126,1800])for(const count of [1,2,4,24]){
 const layout=pack(Array.from({length:count},(_,i)=>({id:'fit-'+i,count:i*3})),width);
 const left=Math.min(...layout.nodes.map(n=>n.x-n.r));
 const right=Math.max(...layout.nodes.map(n=>n.x+n.r));
 assert(Math.abs(left-(width-right))<1e-7,`unbalanced margins: ${width}px, ${count} nodes`);
 if(count>1&&new Set(layout.nodes.map(n=>n.x)).size>1){
  assert(Math.abs(left-24)<1e-7,'multiple columns should fit the available width');
 }
 for(let i=0;i<layout.nodes.length;i++)for(let j=i+1;j<layout.nodes.length;j++){
  const a=layout.nodes[i],b=layout.nodes[j];
  assert(Math.hypot(a.x-b.x,a.y-b.y)>=a.r+b.r+19.9);
 }
}
console.log('PASS: centered, width-fitted sparse and dense layouts across resize widths.');
