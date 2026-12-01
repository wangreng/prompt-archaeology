const assert=require('node:assert/strict');
const {lineagePath}=require('../pa/static/lineage.js');
const edges=[
 {source:'source',target:'old',kind:'EVIDENCE_FOR'},
 {source:'old',target:'new',kind:'SUPERSEDED_BY'},
 {source:'new',target:'bench',kind:'SHARED_SOURCE'},
 {source:'conflict',target:'new',kind:'CONTRADICTS'},
 {source:'source',target:'sibling',kind:'EVIDENCE_FOR'}
];
assert.deepEqual([...lineagePath('new',edges)].sort(),['bench','new','old','source']);
assert.deepEqual([...lineagePath('conflict',edges)],['conflict']);
assert.deepEqual([...lineagePath('missing',edges)],['missing']);
assert.deepEqual([...lineagePath('old',[...edges,{source:'new',target:'old',kind:'SUPERSEDED_BY'}])].sort(),['bench','new','old','source']);
console.log('lineage path: ancestry, descendants, conflicts, siblings and cycles passed');
const {lineageColumns,lineageCurve}=require('../pa/static/lineage.js');
const nodes=[{id:'s-a',stage:0},{id:'s-b',stage:0},{id:'o-a',stage:1},{id:'o-b',stage:1},{id:'f-z',stage:2},{id:'f-a',stage:2}];
const links=[{source:'s-a',target:'o-a'},{source:'s-b',target:'o-b'},{source:'o-a',target:'f-z'},{source:'o-b',target:'f-a'}];
const columns=lineageColumns(nodes,links);
assert.deepEqual(columns[2].map(n=>n.id),['f-z','f-a']);
assert.deepEqual(lineageColumns([...nodes].reverse(),links),columns);
const curve=lineageCurve({x:660,y:76},{x:660,y:340},'SUPERSEDED_BY');
const coords=curve.match(/-?\d+(?:\.\d+)?/g).map(Number);
assert.ok(coords.filter((_,i)=>i%2===0).every(x=>x>=660 && x<=930),'history stays inside wiki column');
console.log('lineage layout: stable connected ordering and contained history arcs passed');
for(let stage=0;stage<2;stage++) {
  const left=new Map(columns[stage].map((n,i)=>[n.id,i]));
  const right=new Map(columns[stage+1].map((n,i)=>[n.id,i]));
  const adjacent=links.filter(e=>left.has(e.source)&&right.has(e.target));
  for(const a of adjacent) for(const b of adjacent)
    assert.ok((left.get(a.source)-left.get(b.source))*(right.get(a.target)-right.get(b.target))>=0,'adjacent evidence edges do not cross');
}
const shortcut={source:'old',target:'bench',kind:'SHARED_SOURCE'};
const {lineageTrace}=require('../pa/static/lineage.js');
const trace=lineageTrace('new',[...edges,shortcut]);
assert.deepEqual([...trace.nodes].sort(),['bench','new','old','source']);
assert.deepEqual([...trace.edges], [edges[1],edges[0],edges[2]]);
assert.ok(!trace.edges.has(shortcut),'ancestor-to-descendant shortcut bypasses selected fact');
console.log('lineage trace: only traversed edges highlighted');
const {lineageVisible}=require('../pa/static/lineage.js');
const landing={source:'proposal',target:'decision',kind:'LANDED_AS'};
const landingEdges=[landing,
 {source:'proposal-observation',target:'proposal',kind:'COMPILED_AS'},
 {source:'proposal-source',target:'proposal-observation',kind:'EVIDENCE_FOR'},
 {source:'decision-observation',target:'decision',kind:'COMPILED_AS'},
 {source:'decision-source',target:'decision-observation',kind:'EVIDENCE_FOR'},
 {source:'unrelated-source',target:'unrelated',kind:'EVIDENCE_FOR'}];
const landingNodes=['proposal','decision','proposal-observation','proposal-source','decision-observation','decision-source','unrelated-source','unrelated'].map(id=>({id}));
const shown=lineageVisible('proposal',landingNodes,landingEdges);
assert.equal(shown.nodes.length,6);
assert.ok(shown.edges.includes(landing));
assert.ok(shown.nodes.some(n=>n.id==='decision-source'));
assert.deepEqual(lineageVisible('decision',landingNodes,landingEdges),shown);
const landingTrace=lineageTrace('proposal',shown.edges);
assert.ok(landingTrace.nodes.has('decision'));
assert.ok(landingTrace.edges.has(landing),'proposal to decision arrow is highlighted');
assert.ok(!landingTrace.nodes.has('unrelated'));
console.log('lineage landing: focused proposal includes decision, evidence and traced landing edge');
