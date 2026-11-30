(()=>{
'use strict';
const shell=document.querySelector('.ontology-shell');if(!shell)return;
const $=s=>document.querySelector(s),svg=$('#ontology-map'),canvas=$('#ontology-canvas');
const ns='http://www.w3.org/2000/svg',levels=['domains','subdomains','types','entities'],names=['Domains','Sub-domains','Types','Entities'];
let state={level:'domains',id:'',offset:0},current=null,controller=null,requestId=0,searchController=null,searchId=0;
const params=new URLSearchParams(location.search);
const make=(tag,attrs={},text)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(text!==undefined)e.textContent=text;return e;};
function query(extra){return new URLSearchParams({dataset:$('#ontology-dataset').value,...extra});}
function nodeVisual(n,maxCount){
 const ratio=(n.count||0)/Math.max(1,maxCount);
 const isMuted=n.label==='Unclustered'||n.kind==='Unassigned'||(n.kind==='Fact'&&n.status==='superseded');
 let fill='var(--ont-entity-fill)',prov='prov-retained';
 if(isMuted){
  fill=n.kind==='Fact'?'var(--paper)':'var(--ont-muted-fill)';
  prov='prov-muted';
 }else if(n.kind==='Domain'){
  fill=ratio>=0.65?'var(--ont-domain-high)':ratio>=0.28?'var(--ont-domain-mid)':'var(--ont-domain-low)';
  prov='prov-cluster';
 }else if(n.kind==='Topic'){
  fill=ratio>=0.65?'var(--ont-topic-high)':ratio>=0.28?'var(--ont-topic-mid)':'var(--ont-topic-low)';
  prov='prov-cluster';
 }else if(n.kind==='TaskIntent'){
  fill='var(--ont-type-fill)';
  prov='prov-cluster';
 }else if(n.kind==='Pattern'||n.kind==='Habit'){
  fill='var(--ont-type-alt)';
  prov='prov-derived';
 }else if(n.kind==='Fact'){
  fill=n.status==='conflict'?'var(--warn-bg)':'var(--ont-fact-fill)';
  prov=n.status==='conflict'?'prov-conflict':'prov-derived';
 }
 return {fill,prov};
}
function inspect(n){
 svg.querySelectorAll('.ontology-node').forEach(e=>e.classList.toggle('is-selected',e.dataset.id===n.id));
 const panel=$('#ontology-inspector');panel.hidden=false;$('#ontology-entity-kind').textContent=n.kind;$('#ontology-entity-title').textContent=n.label;
 $('#ontology-entity-meta').textContent=n.count+' distinct source'+(n.count===1?'':'s')+(n.date?' · '+n.date.slice(0,10):'')+(n.status?' · '+n.status:'')+(n.total_evidence_count>n.count?' · '+n.total_evidence_count+' sources across the full fact':'');
 const actions=$('#ontology-entity-actions');actions.replaceChildren();
 for(const [label,href] of [['Open conversation',n.conversation_url],['Trace in lineage',n.lineage_url],['Investigate in graph',n.graph_url],['Open self-wiki',n.wiki_url]])if(href){const a=document.createElement('a');a.href=href;a.textContent=label+' ↗';actions.append(a);}
 $('#ontology-wiki-hook').textContent=n.wiki_url?'':'Self-wiki links appear when a compiled page is available for this dataset.';
 panel.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'nearest'});
}
function render(data){
 current=data;const width=Math.max(280,Math.floor(canvas.clientWidth)),layout=OntologyLayout.pack(data.nodes,width);
 svg.replaceChildren();svg.setAttribute('viewBox','0 0 '+width+' '+layout.height);svg.style.height=layout.height+'px';
 const byId=new Map(layout.nodes.map(n=>[n.id,n]));
 for(const edge of data.links){const a=byId.get(edge.source),b=byId.get(edge.target);if(!a||!b)continue;
  const cx=(a.x+b.x)/2+18,cy=(a.y+b.y)/2-36,d='M'+a.x+' '+a.y+' Q'+cx+' '+cy+' '+b.x+' '+b.y;
  svg.append(make('path',{d,class:'ontology-link'}));const hit=make('path',{d,class:'ontology-link-hit'});hit.append(make('title',{},edge.label));svg.append(hit);
  for(const t of [.32,.67])svg.append(make('circle',{cx:(1-t)**2*a.x+2*(1-t)*t*cx+t*t*b.x,cy:(1-t)**2*a.y+2*(1-t)*t*cy+t*t*b.y,r:1.5,class:'ontology-dot'}));
 }
 const maxCount=Math.max(1,...layout.nodes.map(n=>n.count||0));
 layout.nodes.forEach(n=>{
  const {fill,prov}=nodeVisual(n,maxCount);
  const compact=n.r<106?' node-compact':'';
  const g=make('g',{transform:'translate('+n.x+','+n.y+')',class:'ontology-node '+prov+compact,role:'button',tabindex:0,'aria-label':n.label+', '+n.kind+', '+n.count+' sources'+(n.next_level?', open '+n.next_level:', inspect evidence'),'data-id':n.id,style:'--node-fill:'+fill});
  g.append(make('title',{},n.label+(n.status?' ('+n.status+')':'')),make('path',{d:OntologyLayout.blobPath(n.r,n.id),class:'node-shape'}));
  const kindY=-Math.min(46,Math.round(n.r*0.44));
  g.append(make('text',{y:kindY,class:'node-kind'},n.kind.toUpperCase()));
  const maxLines=n.date?2:3,wrap=OntologyLayout.lines(n.label,n.r>130?24:18),shown=wrap.slice(0,maxLines);if(wrap.length>maxLines)shown[maxLines-1]=shown[maxLines-1].slice(0,-1)+'…';
  const lineGap=n.r<106?17:19;
  const label=make('text',{class:'node-label',y:-(shown.length-1)*(lineGap/2)-(n.date?4:0)});shown.forEach((line,j)=>label.append(make('tspan',{x:0,dy:j===0?0:lineGap},line)));g.append(label);
  const badgeY=Math.min(40,Math.round(n.r*0.38));
  if(n.date)g.append(make('text',{y:badgeY-10,class:'node-date'},n.date.slice(0,10)));
  const badgeText=n.count+' source'+(n.count===1?'':'s');
  const badgeW=Math.max(76,badgeText.length*7+18);
  g.append(make('rect',{x:-badgeW/2,y:badgeY,width:badgeW,height:22,rx:3,class:'badge-bg'}),make('text',{y:badgeY+15,class:'node-badge'},badgeText));
  const activate=()=>n.next_level?navigate(n.next_level,n.id):inspect(n);
  g.addEventListener('click',activate);g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();activate();}});svg.append(g);
 });
 $('#ontology-status').textContent=data.nodes.length?'':data.level==='search'?'No matching names.':'No evidence at this level yet. Import conversations or build a local profile to add topics.';
 $('#ontology-count').textContent=data.total+' '+(data.level==='domains'?'domains':data.level==='subdomains'?'topics':data.level==='types'?'types':'entities');
 $('#ontology-trail').textContent=data.breadcrumbs.map(b=>b.label).join(' / ');
 const crumbs=$('#ontology-breadcrumb');crumbs.replaceChildren();
 levels.forEach((level,i)=>{if(i)crumbs.append(Object.assign(document.createElement('span'),{className:'ontology-chevron',textContent:'›'}));const b=document.createElement('button');b.className='ontology-crumb';b.textContent=names[i];const target=data.breadcrumbs.find(c=>c.level===level);b.disabled=!target;if(level===data.level)b.setAttribute('aria-current','page');if(target)b.addEventListener('click',()=>navigate(level,target.id));crumbs.append(b);});
 const pagination=$('#ontology-pagination');pagination.replaceChildren();
 for(const [label,offset,available] of [['Previous',data.offset-data.limit,data.offset>0],['Next',data.offset+data.limit,data.offset+data.limit<data.total]])if(available){const b=document.createElement('button');b.textContent=label;b.addEventListener('click',()=>navigate(state.level,state.id,offset));pagination.append(b);}
 $('#ontology-title').textContent=data.level==='graph'?'Evidence connections':'Map your archive';
 $('#ontology-dataset-note').textContent=$('#ontology-dataset').value==='demo'?'Demo · Authored synthetic histories':'Current store · Read-only local evidence';
 if(!matchMedia('(prefers-reduced-motion: reduce)').matches)canvas.animate([{opacity:0.4},{opacity:1}],{duration:220,easing:'ease-out'});
}
async function navigate(level,id='',offset=0,push=true){
 const sequence=++requestId;if(controller)controller.abort();controller=new AbortController();state={level,id,offset};current=null;svg.replaceChildren();$('#ontology-status').textContent='Loading this level…';$('#ontology-inspector').hidden=true;shell.setAttribute('aria-busy','true');
 try{const response=await fetch('/api/ontology?'+query(state),{signal:controller.signal});if(!response.ok)throw new Error(response.status===404?'That view is no longer available. Choose Domains to start again.':'Could not read this dataset.');const data=await response.json();if(sequence!==requestId)return;render(data);
 if(push)history.pushState({...state,dataset:$('#ontology-dataset').value},'','/ontology?'+query(state));
 return data;
 }catch(error){if(error.name!=='AbortError'&&sequence===requestId){$('#ontology-status').textContent=error.message;svg.replaceChildren();const b=document.createElement('button');b.textContent='Back to domains';b.addEventListener('click',()=>navigate('domains'));$('#ontology-pagination').replaceChildren(b);}}
 finally{if(sequence===requestId)shell.removeAttribute('aria-busy');}
}
let timer;
async function search(q,offset=0){
 const sequence=++searchId;if(searchController)searchController.abort();searchController=new AbortController();
 $('#ontology-results').replaceChildren();$('#ontology-search-status').textContent='Searching…';
 try{
  const response=await fetch('/api/ontology?'+query({level:'search',q,offset}),{signal:searchController.signal});
  if(!response.ok)throw new Error('Search unavailable');
  const data=await response.json();if(sequence!==searchId)return;
  $('#ontology-search-status').textContent=data.total?data.total+' matches · '+(data.offset+1)+'–'+(data.offset+data.nodes.length):'No matching names';
  for(const n of data.nodes){
   const b=document.createElement('button');b.className='ontology-result';b.textContent=n.label;
   const small=document.createElement('small');small.textContent=n.kind+' · '+n.count+' sources'+(n.date?' · '+n.date.slice(0,10):'');b.append(small);
   b.addEventListener('click',async()=>{if(n.next_level)await navigate(n.next_level,n.id);else{const target=n.location||n.trail.at(-1);const shown=await navigate(target.level,target.id,target.offset||0);if(shown&&shown===current&&shown.dataset===$('#ontology-dataset').value){const leaf=shown.nodes.find(x=>x.id===n.id);if(leaf)inspect(leaf);}}});
   $('#ontology-results').append(b);
  }
  for(const [label,next,show] of [['Previous matches',data.offset-data.limit,data.offset>0],['Next matches',data.offset+data.limit,data.offset+data.limit<data.total]])if(show){
   const b=document.createElement('button');b.className='ontology-result';b.textContent=label;b.addEventListener('click',()=>search(q,next));$('#ontology-results').append(b);
  }
 }catch(error){if(error.name!=='AbortError'&&sequence===searchId)$('#ontology-search-status').textContent='Search unavailable. Try again.';}
}
$('#ontology-search').addEventListener('input',()=>{
 clearTimeout(timer);++searchId;if(searchController)searchController.abort();
 const q=$('#ontology-search').value.trim();$('#ontology-results').replaceChildren();$('#ontology-search-status').textContent='';
 if(q)timer=setTimeout(()=>search(q),180);
});
$('#ontology-dataset').addEventListener('change',()=>{++searchId;clearTimeout(timer);if(searchController)searchController.abort();$('#ontology-search').value='';$('#ontology-results').replaceChildren();$('#ontology-search-status').textContent='';const lin=$('#ontology-lineage-link');if(lin)lin.href='/lineage?dataset='+encodeURIComponent($('#ontology-dataset').value);navigate('domains');});
$('#ontology-close').addEventListener('click',()=>{$('#ontology-inspector').hidden=true;svg.querySelectorAll('.is-selected').forEach(n=>n.classList.remove('is-selected'));});
window.addEventListener('popstate',()=>{++searchId;clearTimeout(timer);if(searchController)searchController.abort();$('#ontology-search').value='';$('#ontology-results').replaceChildren();$('#ontology-search-status').textContent='';const p=new URLSearchParams(location.search);$('#ontology-dataset').value=p.get('dataset')||'store';navigate(p.get('level')||(location.pathname.endsWith('/graph')?'graph':'domains'),p.get('id')||'',Number(p.get('offset')||0),false);});
let resizeTimer,lastWidth=0;new ResizeObserver(()=>{const width=canvas.clientWidth;if(width===lastWidth)return;lastWidth=width;clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(current)render(current);},180);}).observe(canvas);
navigate(params.get('level')||(shell.dataset.graph==='true'?'graph':'domains'),params.get('id')||shell.dataset.focus,Number(params.get('offset')||0),false);
})();
