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
