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
