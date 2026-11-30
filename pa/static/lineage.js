/* Evidence flow only: conflict annotations do not imply ancestry. */
'use strict';
function lineageTrace(id, edges) {
  const found=new Set([id]), traversed=new Set();
  for (const direction of ['up','down']) {
    const visited=new Set([id]), pending=[id];
    while (pending.length) {
      const current=pending.pop();
      for (const e of edges) {
        if (e.kind==='CONTRADICTS') continue;
        const from=direction==='up'?e.target:e.source, to=direction==='up'?e.source:e.target;
        if (from===current) traversed.add(e);
        if (from===current && !visited.has(to)) {visited.add(to);found.add(to);pending.push(to);}
      }
    }
  }
  return {nodes:found,edges:traversed};
}
function lineagePath(id, edges) { return lineageTrace(id,edges).nodes; }
// Stable forward barycenter sweeps preserve source groups through adjacent columns.
function lineageColumns(nodes, edges) {
  const cols=[0,1,2,3].map(stage=>nodes.filter(n=>n.stage===stage).sort((a,b)=>a.id.localeCompare(b.id)));
  for(let stage=1;stage<4;stage++) {
    const ranks=new Map(cols[stage-1].map((n,i)=>[n.id,i]));
    const score=n=>{const parents=edges.filter(e=>e.target===n.id&&ranks.has(e.source)).map(e=>ranks.get(e.source));return parents.length?parents.reduce((a,b)=>a+b,0)/parents.length:Infinity;};
    cols[stage].sort((a,b)=>score(a)-score(b)||a.id.localeCompare(b.id));
  }
  return cols;
}
function lineageCurve(a,b,kind) {
  if(a.x===b.x) {
    // Reserve a narrow gutter INSIDE the column, with separate annotation lanes.
    const x=a.x+246, lane=a.x+(kind==='CONTRADICTS'?258:268);
    return `M ${x} ${a.y+50} C ${lane} ${a.y+50}, ${lane} ${b.y+50}, ${x} ${b.y+50}`;
  }
  return `M ${a.x+246} ${a.y+50} C ${a.x+284} ${a.y+50}, ${b.x-20} ${b.y+50}, ${b.x} ${b.y+50}`;
}
if (typeof module!=='undefined') module.exports={lineageTrace,lineagePath,lineageColumns,lineageCurve};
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
    const requested=new URLSearchParams(location.search).get('fact');
    const requestedId=requested && (byId.has(requested)?requested:'fact:'+requested);
    const facts=data.nodes.filter(n=>n.stage===2 && (shell.dataset.demo!=='true' || (n.id.startsWith('fact:synthetic-')&&n.status==='current') || n.id===requestedId)).sort((a,b)=>a.label.localeCompare(b.label)||a.id.localeCompare(b.id));
    focus.replaceChildren();
    for(const fact of facts) {const option=document.createElement('option');option.value=fact.id;option.textContent=fact.label;focus.append(option);}
    if(byId.has('fact:synthetic-checkout-current')) focus.value='fact:synthetic-checkout-current';
    if(facts.some(n=>n.id===requestedId)) focus.value=requestedId;
    let visible=[], edges=[];
    function highlight(id) {
      const trace=id?lineageTrace(id,edges):null, path=trace?.nodes;
      svg.querySelectorAll('.lineage-node').forEach(n=>{
        n.classList.toggle('dimmed',!!path&&!path.has(n.dataset.id));
        n.classList.toggle('selected',n.dataset.id===id);
        n.setAttribute('aria-pressed',String(n.dataset.id===id));
      });
      svg.querySelectorAll('.lineage-edge').forEach((n,i)=>{
        const e=edges[i];n.classList.toggle('dimmed',!!path&&!trace.edges.has(e));
        n.classList.toggle('traced',!!path&&trace.edges.has(e));
      });
      detail.replaceChildren();
      if(!id) {detail.textContent='Select a node to highlight its upstream and downstream path. Conflicts remain annotations.';return;}
      const n=byId.get(id),strong=document.createElement('strong');strong.textContent=n.label;detail.append(strong);
      const p=document.createElement('p');p.textContent=n.kind+' · '+path.size+' nodes on this visible path'+(n.derived?' · Derived projection':'')+(n.retained?' · Retained evidence':'');detail.append(p);
      const links=document.createElement('div');links.className='lineage-detail-links';
      if(n.stage===0) {const a=document.createElement('a');a.href='/ontology/conversation/'+encodeURIComponent(n.source_id)+'?dataset='+encodeURIComponent(shell.dataset.dataset)+(n.version_fact?'&fact='+encodeURIComponent(n.version_fact):'')+'&ref=lineage';a.textContent='Read source conversation →';links.append(a);}
      if(n.stage===2 && n.page) {const a=document.createElement('a');a.href=(shell.dataset.dataset==='demo'?'/ontology/wiki?dataset=demo&page=':'/wiki?page=')+encodeURIComponent(n.page)+'#fact-'+encodeURIComponent(n.source_id);a.textContent='Open in self-wiki →';links.append(a);}
      if(n.stage===3) {const a=document.createElement('a');a.href='/bench';a.textContent='Open personal bench →';links.append(a);}
      if(links.childElementCount) detail.append(links);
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
      // Direct source → bench edges duplicate the selected fact's shared-source path.
      // Keep them for the no-facts fallback; the API always retains stored relations.
      if(facts.length) edges=edges.filter(e=>e.kind!=='DERIVED_FROM');
      const cols=lineageColumns(visible,edges);
      const height=Math.max(240,Math.max(...cols.map(c=>c.length))*116+70),positions=new Map();
      svg.replaceChildren();svg.setAttribute('viewBox','0 0 1280 '+height);svg.style.height=height+'px';
      const defs=el('defs');const marker=el('marker',{id:'arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});marker.append(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'context-stroke'}));defs.append(marker);svg.append(defs);
      const names=['Source conversation','Extracted observation','Wiki fact','Bench task'];
      cols.forEach((col,i)=>{
        const x=20+i*320;
        svg.append(el('text',{x,y:28,class:'lineage-column'},'0'+(i+1)+' / '+names[i]));
        svg.append(el('line',{x1:x,y1:45,x2:x+270,y2:45,class:'lineage-rule'}));
        col.forEach((n,j)=>positions.set(n.id,{x,y:76+j*116}));
        if(!col.length) svg.append(el('text',{x,y:100,class:'lineage-empty'},'No linked '+(i===3?'bench task':'evidence')));
      });
      for(const e of edges) {
        const a=positions.get(e.source),b=positions.get(e.target);
        const d=lineageCurve(a,b,e.kind);
        const path=el('path',{d,class:'lineage-edge '+(e.kind==='CONTRADICTS'?'conflict':e.kind==='SUPERSEDED_BY'?'history':e.derived?'derived':'stored'),'marker-end':e.kind==='CONTRADICTS'?'':'url(#arrow)'});
        path.append(el('title',{},e.kind+(e.derived?' · deterministic derivation':'')));svg.append(path);
      }
      for(const n of visible) {
        const {x,y}=positions.get(n.id),g=el('g',{class:'lineage-node stage-'+n.stage,transform:`translate(${x},${y})`,tabindex:0,role:'button','aria-label':n.kind+': '+n.label,'aria-pressed':'false','data-id':n.id});
        g.append(el('rect',{width:246,height:100,rx:4}));
        g.append(el('text',{x:14,y:21,class:'lineage-meta'},n.kind+(n.status?' / '+n.status:n.date?' / '+n.date.slice(0,10):'')));
        const words=n.label.split(/\s+/),lines=[];let line='';
        for(const word of words){if((line+' '+word).trim().length>30&&line){lines.push(line);line=word;}else line=(line+' '+word).trim();}if(line)lines.push(line);
        lines.slice(0,3).forEach((text,i)=>g.append(el('text',{x:14,y:43+i*17,class:'lineage-label'},text.slice(0,32)+(i===2&&lines.length>3?'…':''))));
        g.append(el('title',{},n.label));
        g.addEventListener('click',()=>highlight(n.id));g.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();highlight(n.id);}});svg.append(g);
      }
      status.textContent=visible.length+' nodes · '+edges.length+' relations · '+(facts.length?'History and evidence for the selected fact':'No wiki facts; showing available source provenance');highlight(focus.value||null);
    }
    focus.addEventListener('change',()=>{const url=new URL(location.href);url.searchParams.set('fact',focus.value.replace(/^fact:/,''));history.replaceState(null,'',url);render();});document.querySelector('#lineage-reset').addEventListener('click',()=>highlight(null));render();
  } catch(error) {status.textContent=error.message;focus.disabled=true;}
})();
