/* Evidence flow only: conflict annotations do not imply ancestry. */
'use strict';
function lineagePath(id, edges) {
  const found=new Set([id]);
  for (const direction of ['up','down']) {
    const visited=new Set([id]), pending=[id];
    while (pending.length) {
      const current=pending.pop();
      for (const e of edges) {
        if (e.kind==='CONTRADICTS') continue;
        const from=direction==='up'?e.target:e.source, to=direction==='up'?e.source:e.target;
        if (from===current && !visited.has(to)) {visited.add(to);found.add(to);pending.push(to);}
      }
    }
  }
  return found;
}
if (typeof module!=='undefined') module.exports={lineagePath};
if (typeof document!=='undefined') (async function () {
  const shell=document.querySelector('.lineage-shell'), svg=document.querySelector('#lineage-graph');
  const focus=document.querySelector('#lineage-focus'), status=document.querySelector('#lineage-status');
  const detail=document.querySelector('#lineage-detail');
  const NS='http://www.w3.org/2000/svg';
  function el(tag, attrs={}, text) {
    const node=document.createElementNS(NS,tag);
    Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v));
    if(text!==undefined) node.textContent=text;
    return node;
  }
  document.querySelector('#lineage-dataset').addEventListener('change',event=>{
    location.href='/lineage?dataset='+encodeURIComponent(event.target.value);
  });
  try {
    const response=await fetch('/api/lineage?dataset='+encodeURIComponent(shell.dataset.dataset));
    if (!response.ok) throw new Error('Unable to load provenance ('+response.status+').');
    const data=await response.json(), byId=new Map(data.nodes.map(n=>[n.id,n]));
    for(const note of data.notes) {const li=document.createElement('li');li.textContent=note;document.querySelector('#lineage-notes').append(li);}
    const facts=data.nodes.filter(n=>n.stage===2).sort((a,b)=>a.label.localeCompare(b.label)||a.id.localeCompare(b.id));
    focus.replaceChildren();
    for(const fact of facts) {const option=document.createElement('option');option.value=fact.id;option.textContent=fact.label;focus.append(option);}
    if(byId.has('fact:synthetic-checkout-current')) focus.value='fact:synthetic-checkout-current';
    let visible=[], edges=[];
    function highlight(id) {
      const path=id?lineagePath(id,edges):null;
      svg.querySelectorAll('.lineage-node').forEach(n=>{
        n.classList.toggle('dimmed',!!path&&!path.has(n.dataset.id));
        n.classList.toggle('selected',n.dataset.id===id);
        n.setAttribute('aria-pressed',String(n.dataset.id===id));
      });
      svg.querySelectorAll('.lineage-edge').forEach((n,i)=>{
        const e=edges[i];n.classList.toggle('dimmed',!!path&&!(path.has(e.source)&&path.has(e.target)&&e.kind!=='CONTRADICTS'));
        n.classList.toggle('traced',!!path&&path.has(e.source)&&path.has(e.target)&&e.kind!=='CONTRADICTS');
      });
      detail.replaceChildren();
      if(!id) {detail.textContent='Select a node to highlight its upstream and downstream path. Conflicts remain annotations.';return;}
      const n=byId.get(id),strong=document.createElement('strong');strong.textContent=n.label;detail.append(strong);
      const p=document.createElement('p');p.textContent=n.kind+' · '+path.size+' nodes on this visible path'+(n.derived?' · Derived projection':'')+(n.retained?' · Retained evidence':'');detail.append(p);
      if(n.stage===0) {const a=document.createElement('a');a.href='/ontology/conversation/'+encodeURIComponent(n.source_id)+'?dataset='+encodeURIComponent(shell.dataset.dataset)+(n.version_fact?'&fact='+encodeURIComponent(n.version_fact):'');a.textContent='Read source conversation →';detail.append(a);}
    }
    function render() {
      const ids=new Set(focus.value?[focus.value]:[]);
      // Include the complete history/conflict component, then only its own evidence and consumers.
      let changed=true;
      while(changed) {changed=false;for(const e of data.edges) if(['SUPERSEDED_BY','CONTRADICTS'].includes(e.kind)&&(ids.has(e.source)||ids.has(e.target))) for(const id of [e.source,e.target]) if(!ids.has(id)){ids.add(id);changed=true;}}
      for(const e of data.edges) if(e.kind==='COMPILED_AS'&&ids.has(e.target)) ids.add(e.source);
      for(const e of data.edges) if(e.kind==='EVIDENCE_FOR'&&ids.has(e.target)) ids.add(e.source);
      for(const e of data.edges) if(e.kind==='SHARED_SOURCE'&&ids.has(e.source)) ids.add(e.target);
      // With no facts, still show honest source → bench provenance, or isolated sources.
      if(!facts.length) data.nodes.forEach(n=>ids.add(n.id));
      visible=data.nodes.filter(n=>ids.has(n.id));edges=data.edges.filter(e=>ids.has(e.source)&&ids.has(e.target));
      const cols=[0,1,2,3].map(stage=>visible.filter(n=>n.stage===stage).sort((a,b)=>a.id.localeCompare(b.id)));
      const height=Math.max(460,Math.max(...cols.map(c=>c.length))*132+90),positions=new Map();
      svg.replaceChildren();svg.setAttribute('viewBox','0 0 1280 '+height);svg.style.height=height+'px';
      const defs=el('defs');const marker=el('marker',{id:'arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});marker.append(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'context-stroke'}));defs.append(marker);svg.append(defs);
      const names=['Source conversation','Extracted observation','Wiki fact','Bench task'];
      cols.forEach((col,i)=>{
        const x=20+i*320;
        svg.append(el('text',{x,y:28,class:'lineage-column'},'0'+(i+1)+' / '+names[i]));
        svg.append(el('line',{x1:x,y1:45,x2:x+270,y2:45,class:'lineage-rule'}));
        col.forEach((n,j)=>positions.set(n.id,{x,y:76+j*132}));
        if(!col.length) svg.append(el('text',{x,y:100,class:'lineage-empty'},'No linked '+(i===3?'bench task':'evidence')));
      });
      for(const e of edges) {
        const a=positions.get(e.source),b=positions.get(e.target),same=a.x===b.x;
        const d=same?`M ${a.x+266} ${a.y+42} C ${a.x+310} ${a.y+42}, ${b.x+310} ${b.y+42}, ${b.x+266} ${b.y+42}`:`M ${a.x+266} ${a.y+42} C ${a.x+294} ${a.y+42}, ${b.x-28} ${b.y+42}, ${b.x} ${b.y+42}`;
        const path=el('path',{d,class:'lineage-edge '+(e.kind==='CONTRADICTS'?'conflict':e.kind==='SUPERSEDED_BY'?'history':e.derived?'derived':'stored'),'marker-end':e.kind==='CONTRADICTS'?'':'url(#arrow)'});
        path.append(el('title',{},e.kind+(e.derived?' · deterministic derivation':'')));svg.append(path);
      }
      for(const n of visible) {
        const {x,y}=positions.get(n.id),g=el('g',{class:'lineage-node stage-'+n.stage,transform:`translate(${x},${y})`,tabindex:0,role:'button','aria-label':n.kind+': '+n.label,'aria-pressed':'false','data-id':n.id});
        g.append(el('rect',{width:266,height:100,rx:4}));
        g.append(el('text',{x:14,y:21,class:'lineage-meta'},n.kind+(n.status?' / '+n.status:n.date?' / '+n.date.slice(0,10):'')));
        const words=n.label.split(/\s+/),lines=[];let line='';
        for(const word of words){if((line+' '+word).trim().length>33&&line){lines.push(line);line=word;}else line=(line+' '+word).trim();}if(line)lines.push(line);
        lines.slice(0,3).forEach((text,i)=>g.append(el('text',{x:14,y:43+i*17,class:'lineage-label'},text.slice(0,35)+(i===2&&lines.length>3?'…':''))));
        g.append(el('title',{},n.label));
        g.addEventListener('click',()=>highlight(n.id));g.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();highlight(n.id);}});svg.append(g);
      }
      status.textContent=visible.length+' nodes · '+edges.length+' relations · '+(facts.length?'History and evidence for the selected fact':'No wiki facts; showing available source provenance');highlight(null);
    }
    focus.addEventListener('change',render);document.querySelector('#lineage-reset').addEventListener('click',()=>highlight(null));render();
  } catch(error) {status.textContent=error.message;focus.disabled=true;}
})();
