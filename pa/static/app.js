function datasetUrl(path) {
  const url=new URL(path,location.origin);
  const dataset=new URLSearchParams(location.search).get('dataset');
  if(dataset && !url.searchParams.has('dataset'))url.searchParams.set('dataset',dataset);
  return url.pathname+url.search+url.hash;
}
if (location.pathname === '/') {
  if (location.hash === '#personal-bench') location.replace(datasetUrl('/bench'));
  else if (location.hash === '#your-profile') location.replace(datasetUrl('/wiki?page=profile'));
}
function countLabel(value, unit, signed=false) {
  if(value==null || !Number.isFinite(Number(value)))return 'Unavailable';
  const n=Number(value);return `${signed&&n>=0?'+':''}${n} ${unit}${Math.abs(n)===1?'':'s'}`;
}
function formatGap(value) {
  if(value==null || !Number.isFinite(Number(value)))return 'Unavailable';
  const n=Number(value);
  if(n<1)return '<1 min';
  if(n<60)return `${Math.round(n)} min`;
  if(n<1440)return countLabel(Math.round(n/60),'hour');
  return countLabel(Math.round(n/1440),'day');
}
function highlightTerms(element, text, query) {
  const terms=[...new Set(query.match(/[\p{L}\p{N}_]+/gu)||[])].sort((a,b)=>b.length-a.length);
  if(!terms.length){element.textContent=text;return;}
  let cursor=0;
  for(const match of text.matchAll(new RegExp(terms.join('|'),'giu'))){
    element.append(document.createTextNode(text.slice(cursor,match.index)));
    const mark=document.createElement('mark');mark.textContent=match[0];element.append(mark);cursor=match.index+match[0].length;
  }
  element.append(document.createTextNode(text.slice(cursor)));
}
const filter = document.querySelector('#filter');
const unmatched = document.querySelector('.unmatched');
const unmatchedInitiallyOpen = unmatched?.open ?? false;
filter?.addEventListener('input', () => {
  for (const row of document.querySelectorAll('.taskrow')) {
    row.hidden = !row.textContent.toLowerCase().includes(filter.value.toLowerCase());
    row.style.display = row.hidden ? 'none' : '';
  }
  if (unmatched) unmatched.open = filter.value.trim() ? Boolean(unmatched.querySelector('.taskrow:not([hidden])')) : unmatchedInitiallyOpen;
});
for (const button of document.querySelectorAll('.run-query')) {
  button.addEventListener('click', async () => {
    const result = button.nextElementSibling;
    button.disabled = true;
    result.textContent = 'Running query…';
    try {
      const response = await fetch(datasetUrl(`/api/query/${button.dataset.query}?task=${encodeURIComponent(button.dataset.task)}`));
      if (!response.ok) throw new Error('Query failed. Check the local server.');
      const {rows} = await response.json();
      result.replaceChildren();
      if (!rows.length) { result.textContent = 'No matching rows.'; return; }
      const table = document.createElement('table');
      const head = table.createTHead().insertRow();
      const keys = Object.keys(rows[0]);
      for (const key of keys) {
        const cell = document.createElement('th');
        cell.textContent = key.replaceAll('_', ' '); head.append(cell);
      }
      const body = table.createTBody();
      for (const row of rows) {
        const tr = body.insertRow();
        for (const key of keys) tr.insertCell().textContent = row[key] ?? 'unknown';
      }
      result.append(table);
    } catch(error) { result.textContent = error.message; }
    finally { button.disabled = false; }
  });
}


const searchForm = document.querySelector('#archive-search-form');
searchForm?.addEventListener('submit', async event => {
  event.preventDefault();
  const button = searchForm.querySelector('button');
  const status = document.querySelector('#search-status');
  const results = document.querySelector('#search-results');
  button.disabled = true; status.textContent = 'Searching your local archive…'; results.replaceChildren();
  try {
    const response = await fetch(datasetUrl('/api/search'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({q:document.querySelector('#archive-search-input').value})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Search is unavailable. Check the local embedding model and migrate the store.');
    for (const row of data.rows) {
      const item = document.createElement('li');
      const heading = document.createElement('h3');
      const link = document.createElement('a');
      link.textContent = row.title || 'Untitled conversation';
      link.href = datasetUrl(`/conversation/${encodeURIComponent(row.id)}?turn=${encodeURIComponent(row.turn_id)}#matched-turn`);
      heading.append(link);
      const meta = document.createElement('p');meta.className='search-meta';meta.title='RRF combines word and meaning ranks; the score is a ranking value, not confidence.';
      meta.textContent = `${(row.created_at || 'Date unavailable').slice(0,10)} · ${row.fulltext_rank && row.vector_rank ? 'Matched words and meaning' : row.fulltext_rank ? 'Matched words' : 'Matched meaning'} · ${countLabel(row.turns,'user turn')} · ${countLabel(row.corrections,'correction')} · RRF score ${row.score.toFixed(4)}`;
      const excerpt = document.createElement('p');excerpt.className='search-excerpt';highlightTerms(excerpt,row.excerpt,document.querySelector('#archive-search-input').value);
      item.append(heading,meta,excerpt); results.append(item);
    }
    status.textContent = data.rows.length ? `${countLabel(data.rows.length,'conversation')} · ranked by words and meaning` : 'No matching conversations.';
  } catch (error) {status.textContent=error.message;}
  finally {button.disabled=false;}
});

document.querySelector('[data-start-search]')?.addEventListener('click',event=>{
  const input=document.querySelector('#archive-search-input');
  if(event.currentTarget.dataset.startSearch){input.value=event.currentTarget.dataset.startSearch;searchForm.requestSubmit();}
  document.querySelector('.archive-search').scrollIntoView({behavior:'smooth',block:'start'});input.focus({preventScroll:true});
});
const graphPanel = document.querySelector('#relationship-graph');
const conversationDetails = new Map();
function selectConversation(id) {
  for (const element of document.querySelectorAll('[data-conversation]')) element.classList.toggle('is-selected',element.dataset.conversation===id);
  if (graphPanel && conversationDetails.has(id)) graphPanel.querySelector('.graph-status').textContent=conversationDetails.get(id);
}
for (const point of document.querySelectorAll('.timeline-point')) point.addEventListener('click',()=>selectConversation(point.dataset.conversation));
if (graphPanel) {
  const status=graphPanel.querySelector('.graph-status'),svg=graphPanel.querySelector('svg');
  const scope=document.querySelector('#graph-scope'),start=document.querySelector('#graph-start'),end=document.querySelector('#graph-end');
  const inspector=document.querySelector('#edge-inspector');
  const overview=document.querySelector('#community-overview');
  const palette=['#475166','#68758c','#2f3647','#828fa6','#c24e2e','#526278','#3f4a5e','#9e523c'];
  let rows=[],dates=[],communities=[];
  const make=(tag,attrs={},text='')=>{
    const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [key,value] of Object.entries(attrs)) el.setAttribute(key,value);
    if(text) el.textContent=text;
    return el;
  };
  const inspect=edge=>{
    inspector.hidden=false;
    document.querySelector('#edge-title').textContent=edge.kind==='retry'?'A fresh retry':'A later revisit';
    const lookup=new Map(rows.filter(r=>r.kind==='conversation').map(r=>[r.id,r]));
    document.querySelector('#edge-context').textContent=`${lookup.get(edge.source).label.slice(0,10)} → ${lookup.get(edge.target).label.slice(0,10)} · ${edge.properties.intent_verified ? 'Verified task match' : 'Heuristic prompt match'} · ${edge.label}`;
    const dl=document.querySelector('#edge-properties');dl.replaceChildren();
    for(const [key,label] of [['gap_minutes',edge.properties.sessions_overlap?'Time between chat starts (sessions overlap)':'Time between chats'],['turns_delta','Change in user turns'],['corrections_delta','Change in corrections'],['prompt_similarity','Prompt similarity']]) {
      const group=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');
      dt.textContent=label; const value=edge.properties[key];dd.textContent=value==null?'Unavailable':key==='gap_minutes'?formatGap(value):key==='prompt_similarity'?Number(value).toFixed(2):countLabel(value,key==='turns_delta'?'user turn':'correction',true);group.append(dt,dd);dl.append(group);
    }
    for(const element of svg.querySelectorAll('.history-edge')) element.classList.toggle('is-selected',element.dataset.source===edge.source&&element.dataset.target===edge.target);
  };
  const render=()=>{
    svg.replaceChildren();conversationDetails.clear();inspector.hidden=true;overview.replaceChildren();overview.hidden=scope.value!=='all';svg.parentElement.hidden=scope.value==='all';
    if(!dates.length){status.textContent='No conversations in this view.';svg.dataset.loaded='true';return;}
    const from=dates[Number(start.value)],through=dates[Number(end.value)];
    const span=Number(end.max),startPct=span>0?(Number(start.value)/span)*100:0,endPct=span>0?(Number(end.value)/span)*100:100;
    for(const slider of [start,end]){slider.style.setProperty('--range-start',`${startPct}%`);slider.style.setProperty('--range-end',`${endPct}%`);}
    document.querySelector('#graph-start-label').textContent=from;document.querySelector('#graph-end-label').textContent=through;
    const conversations=rows.filter(r=>r.kind==='conversation'&&(!scope.value.startsWith('community-')||r.community===scope.value)&&r.label.slice(0,10)>=from&&r.label.slice(0,10)<=through).sort((a,b)=>scope.value==='all' ? a.community.localeCompare(b.community)||a.label.localeCompare(b.label)||a.id.localeCompare(b.id) : a.label.localeCompare(b.label)||a.id.localeCompare(b.id));
    if(scope.value==='all'){
      document.querySelector('#community-legend').replaceChildren();
      for(const community of communities){
        const members=conversations.filter(c=>c.community===community).sort((a,b)=>a.label.localeCompare(b.label));
        if(!members.length)continue;
        const row=document.createElement('div');row.className='community-summary';
        const title=document.createElement('strong');title.textContent=`Community ${communities.indexOf(community)+1}`;
        title.style.setProperty('--community',palette[communities.indexOf(community)%palette.length]);
        const detail=document.createElement('span');detail.textContent=`${countLabel(members.length,'conversation')} · ${members[0].label.slice(0,10)} → ${members.at(-1).label.slice(0,10)}`;
        const button=document.createElement('button');button.textContent='Explore chain →';
        button.addEventListener('click',()=>{scope.value=community;render();});
        row.append(title,detail,button);overview.append(row);
      }
      status.textContent=`${countLabel(conversations.length,'conversation')} across similarity communities. Select a chain to inspect its links. Showing up to 200 recent conversations.`;
      svg.dataset.loaded='true';return;
    }
    const ids=new Set(conversations.map(c=>c.id));
    const active=rows.filter(r=>ids.has(r.source)&&(ids.has(r.target)||['uses_pattern','during_era'].includes(r.kind)));
    const targets=new Set(active.map(r=>r.target));
    const patterns=scope.value==='all'?[]:rows.filter(r=>r.kind==='pattern'&&targets.has(r.id));
    const eras=scope.value==='all'?[]:rows.filter(r=>r.kind==='era'&&targets.has(r.id));
    const width=Math.max(900,conversations.length*112),height=eras.length?440:350;
    svg.setAttribute('viewBox',`0 0 ${width} ${height}`);svg.style.minWidth=`${width}px`;
    const points=new Map(conversations.map((c,i)=>[c.id,{x:60+i*(width-120)/Math.max(1,conversations.length-1),y:140}]));
    const patternPoints=new Map(patterns.map((p,i)=>[p.id,{x:(i+1)*width/(patterns.length+1),y:290}]));
    const eraPoints=new Map(eras.map((e,i)=>[e.id,{x:(i+1)*width/(eras.length+1),y:385}]));
    const legend=document.querySelector('#community-legend');legend.replaceChildren();
    for(const community of [...new Set(conversations.map(c=>c.community))].sort()){
      const label=document.createElement('span'),dot=document.createElement('i');dot.style.background=palette[communities.indexOf(community)%palette.length];
      label.append(dot,document.createTextNode(`Community ${communities.indexOf(community)+1}`));label.title='Connected by similar prompts; not a verified task group.';legend.append(label);
    }
    const defs=make('defs'),marker=make('marker',{id:'history-arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:5,markerHeight:5,orient:'auto-start-reverse'});
    marker.append(make('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'context-stroke'}));defs.append(marker);svg.append(defs);
    const seen=new Set();let historyCount=0;
    for(const edge of active){
      const a=points.get(edge.source),b=edge.kind==='uses_pattern'?patternPoints.get(edge.target):edge.kind==='during_era'?eraPoints.get(edge.target):points.get(edge.target);
      if(!a||!b)continue;
      const history=['retry','revisit'].includes(edge.kind);
      if(edge.kind==='similarity'){
        const key=[edge.source,edge.target].sort().join('|');if(seen.has(key))continue;seen.add(key);
      }
      let d;
      if(history)d=`M ${a.x+19} ${a.y} L ${b.x-20} ${b.y}`;
      else if(edge.kind==='similarity'){
        const top=Math.max(20,110-Math.abs(a.x-b.x)*.14);d=`M ${a.x} ${a.y-19} C ${a.x} ${top}, ${b.x} ${top}, ${b.x} ${b.y-19}`;
      }else d=`M ${a.x} ${a.y+20} Q ${a.x} 240, ${b.x} ${b.y-16}`;
      const group=make('g',history?{class:'history-edge','data-source':edge.source,'data-target':edge.target}:{});
      const path=make('path',{d,class:`graph-edge ${edge.kind}`});
      if(history){
        historyCount++;path.setAttribute('marker-end','url(#history-arrow)');
        const hit=make('path',{d,class:'edge-target',tabindex:0,role:'button','aria-label':`Inspect ${edge.kind} from ${edge.source} to ${edge.target}`});
        hit.addEventListener('click',()=>inspect(edge));hit.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();inspect(edge);}});
        path.addEventListener('click',()=>inspect(edge));group.append(path,hit);
      }else group.append(path);
      group.append(make('title',{},history?`${edge.kind} · ${formatGap(edge.value)}`:edge.label));svg.append(group);
    }
    conversations.forEach((c,i)=>{
      const {x,y}=points.get(c.id),color=palette[communities.indexOf(c.community)%palette.length];
      const detail=`${c.label.slice(0,10)} · ${c.detail||'Model unavailable'} · ${countLabel(c.value||0,'user turn')}`;
      const group=make('g',{class:'conversation-node','data-conversation':c.id,'data-community':c.community,style:`--community:${color}`,tabindex:0,role:'button','aria-label':detail});
      group.append(make('rect',{x:x-50,y:y-20,width:100,height:90,fill:'transparent','pointer-events':'all'}),make('title',{},detail),make('circle',{cx:x,cy:y,r:18}),make('text',{x,y:y+4,'text-anchor':'middle',class:'node-number'},String(i+1)),make('text',{x,y:y+43,'text-anchor':'middle'},c.label.slice(0,10)),make('text',{x,y:y+60,'text-anchor':'middle',class:'node-effort'},`${countLabel(c.value||0,'turn')}`));
      conversationDetails.set(c.id,detail);group.addEventListener('click',()=>selectConversation(c.id));group.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();selectConversation(c.id);}});svg.append(group);
    });
    patterns.forEach(p=>{const {x,y}=patternPoints.get(p.id),g=make('g',{class:'pattern-node'});g.append(make('rect',{x:x-68,y:y-15,width:136,height:30,rx:3}),make('text',{x,y:y+4,'text-anchor':'middle'},p.label));svg.append(g);});
    eras.forEach(e=>{const {x,y}=eraPoints.get(e.id),g=make('g',{class:'era-node'});g.append(make('rect',{x:x-100,y:y-16,width:200,height:36,rx:3}),make('text',{x,y:y-1,'text-anchor':'middle'},e.label.replace('Claude ','')),make('text',{x,y:y+13,'text-anchor':'middle',class:'node-effort'},'inferred from date'));svg.append(g);});
    status.textContent=`${countLabel(conversations.length,'conversation')} · ${countLabel(historyCount,'retry/revisit link')} · ${countLabel(seen.size,'similar-prompt connection')}. Communities describe connected prompts, not verified shared intent. ${scope.value==='task'?'All conversations in this task.':scope.value==='topic'?'Topic evidence · up to 200 recent matching conversations.':'Community within the 200 most recent conversations.'}`;
    svg.dataset.loaded='true';
  };
  const load=async()=>{
    if(scope.value.startsWith('community-')){render();return;}
    svg.dataset.loaded='false';status.textContent='Loading relationships…';
    try{
      const response=await fetch(datasetUrl(`/api/graph?${scope.value==='topic'?'topic':'task'}=${encodeURIComponent(scope.value==='topic'?graphPanel.dataset.topic:scope.value==='task'?graphPanel.dataset.task:'')}`));
      if(!response.ok)throw new Error('Could not load relationships.');
      const data=await response.json();rows=data.rows;document.querySelector('#graph-cypher').textContent=data.cypher;
      dates=[...new Set(rows.filter(r=>r.kind==='conversation').map(r=>r.label.slice(0,10)))].sort();
      communities=[...new Set(rows.filter(r=>r.kind==='conversation').map(r=>r.community))].sort();
      scope.querySelectorAll('option[data-community]').forEach(option=>option.remove());
      if(scope.value==='all')communities.forEach((community,i)=>{const option=document.createElement('option');option.value=community;option.dataset.community='true';option.textContent=`Community ${i+1}`;scope.append(option);});
      start.max=end.max=Math.max(0,dates.length-1);start.value=0;end.value=end.max;render();
    }catch(error){status.textContent=error.message;}
  };
  start.addEventListener('input',()=>{if(+start.value>+end.value)end.value=start.value;render();});
  end.addEventListener('input',()=>{if(+end.value<+start.value)start.value=end.value;render();});
  document.querySelector('#graph-reset').addEventListener('click',()=>{start.value=0;end.value=end.max;render();});
  scope.addEventListener('change',load);
  for(const button of document.querySelectorAll('[data-investigate-topic]'))button.addEventListener('click',async event=>{
    event.preventDefault();
    graphPanel.dataset.topic=button.dataset.investigateTopic;
    let option=scope.querySelector('[value="topic"]');
    if(!option){option=document.createElement('option');option.value='topic';scope.append(option);}
    option.textContent=`Topic: ${button.dataset.topicLabel}`;scope.value='topic';
    await load();
    graphPanel.scrollIntoView({behavior:'smooth',block:'start'});
  });
  if(graphPanel.dataset.topic){
    let option=scope.querySelector('[value="topic"]');
    if(!option){option=document.createElement('option');option.value='topic';scope.append(option);}
    option.textContent=`Topic: ${graphPanel.dataset.topicLabel||graphPanel.dataset.topic}`;
    scope.value='topic';
    if(!graphPanel.dataset.task)scope.querySelector('[value="task"]').disabled=true;
  }else if(!graphPanel.dataset.task){scope.value='all';scope.querySelector('[value="task"]').disabled=true;}
  load();
}
