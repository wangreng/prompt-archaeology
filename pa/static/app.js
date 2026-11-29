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
      const response = await fetch(`/api/query/${button.dataset.query}?task=${encodeURIComponent(button.dataset.task)}`);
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

const graphPanel = document.querySelector('#relationship-graph');
const conversationDetails = new Map();
function selectConversation(id) {
  for (const element of document.querySelectorAll('[data-conversation]')) {
    element.classList.toggle('is-selected',element.dataset.conversation===id);
  }
  if (graphPanel && conversationDetails.has(id)) graphPanel.querySelector('.graph-status').textContent=conversationDetails.get(id);
}
for (const point of document.querySelectorAll('.timeline-point')) point.addEventListener('click',()=>selectConversation(point.dataset.conversation));
if (graphPanel) {
  (async () => {
    const status = graphPanel.querySelector('.graph-status');
    const svg = graphPanel.querySelector('svg');
    const ns = 'http://www.w3.org/2000/svg';
    const make = (tag, attrs = {}, text = '') => {
      const el = document.createElementNS(ns, tag);
      for (const [key,value] of Object.entries(attrs)) el.setAttribute(key,value);
      if (text) el.textContent = text;
      return el;
    };
    try {
      const response = await fetch(`/api/graph?task=${encodeURIComponent(graphPanel.dataset.task)}`);
      if (!response.ok) throw new Error('Could not load task relationships.');
      const {rows,cypher} = await response.json();
      document.querySelector('#graph-cypher').textContent = cypher;
      const conversations = rows.filter(r => r.kind === 'conversation').sort((a,b) => a.label.localeCompare(b.label) || a.id.localeCompare(b.id));
      const patterns = rows.filter(r => r.kind === 'pattern').sort((a,b) => a.label.localeCompare(b.label));
      const eras = rows.filter(r => r.kind === 'era').sort((a,b)=>a.label.localeCompare(b.label));
      const width = Math.max(900,conversations.length * 112);
      svg.setAttribute('viewBox',`0 0 ${width} ${eras.length ? 440 : 350}`);
      svg.style.minWidth = `${width}px`;
      const points = new Map(conversations.map((c,i) => [c.id,{x:60+i*(width-120)/Math.max(1,conversations.length-1),y:140}]));
      const patternPoints = new Map(patterns.map((p,i) => [p.id,{x:(i+1)*width/(patterns.length+1),y:290}]));
      const eraPoints=new Map(eras.map((e,i)=>[e.id,{x:(i+1)*width/(eras.length+1),y:385}]));
      const defs = make('defs');
      const marker = make('marker',{id:'history-arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:5,markerHeight:5,orient:'auto-start-reverse'});
      marker.append(make('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#315e49'}));defs.append(marker);svg.append(defs);
      const seen = new Set();
      for (const edge of rows.filter(r => ['retry','revisit','similarity','uses_pattern','during_era'].includes(r.kind))) {
        const a = points.get(edge.source);
        const b = edge.kind === 'uses_pattern' ? patternPoints.get(edge.target) : edge.kind === 'during_era' ? eraPoints.get(edge.target) : points.get(edge.target);
        if (!a || !b) continue;
        if (edge.kind === 'similarity') {
          const key = [edge.source,edge.target].sort().join('|');
          if (seen.has(key)) continue;
          seen.add(key);
        }
        let d;
        if (['retry','revisit'].includes(edge.kind)) d = `M ${a.x+19} ${a.y} L ${b.x-20} ${b.y}`;
        else if (edge.kind === 'similarity') {
          const top = Math.max(20,110-Math.abs(a.x-b.x)*.14);
          d = `M ${a.x} ${a.y-19} C ${a.x} ${top}, ${b.x} ${top}, ${b.x} ${b.y-19}`;
        } else d = `M ${a.x} ${a.y+20} Q ${a.x} 240, ${b.x} ${b.y-16}`;
        const path = make('path',{d,class:`graph-edge ${edge.kind}`});
        if (['retry','revisit'].includes(edge.kind)) path.setAttribute('marker-end','url(#history-arrow)');
        path.append(make('title',{},edge.kind === 'similarity' ? `SIMILAR_TO · score ${Number(edge.value).toFixed(3)}` : ['retry','revisit'].includes(edge.kind) ? `${edge.kind==='retry'?'RETRIED_AS':'REVISITED_AS'} · ${edge.label} · ${Number(edge.value).toFixed(1)} minutes` : edge.label));
        svg.append(path);
      }
      conversations.forEach((c,i) => {
        const {x,y} = points.get(c.id);
        const group = make('g',{class:'conversation-node','data-conversation':c.id,tabindex:0,role:'button','aria-label':`${c.label.slice(0,10)}, ${c.value} user turns, ${c.detail}`});
        const detail = `${c.label.slice(0,10)} · ${c.detail} · ${c.value} user turns`;
        group.append(make('rect',{x:x-50,y:y-20,width:100,height:90,fill:'transparent','pointer-events':'all'}),make('title',{},detail),make('circle',{cx:x,cy:y,r:18}),make('text',{x,y:y+4,'text-anchor':'middle',class:'node-number'},String(i+1)),make('text',{x,y:y+43,'text-anchor':'middle'},c.label.slice(0,10)),make('text',{x,y:y+60,'text-anchor':'middle',class:'node-effort'},`${c.value} turns`));
        conversationDetails.set(c.id,detail);
        const select = () => selectConversation(c.id);
        group.addEventListener('click',select);
        group.addEventListener('keydown',e => { if (e.key==='Enter' || e.key===' ') {e.preventDefault();select();} });
        svg.append(group);
      });
      patterns.forEach(p => {
        const {x,y}=patternPoints.get(p.id);
        const group=make('g',{class:'pattern-node'});
        group.append(make('rect',{x:x-68,y:y-15,width:136,height:30,rx:3}),make('text',{x,y:y+4,'text-anchor':'middle'},p.label));svg.append(group);
      });
      eras.forEach(e=>{
        const {x,y}=eraPoints.get(e.id);const group=make('g',{class:'era-node'});
        group.append(make('rect',{x:x-100,y:y-16,width:200,height:36,rx:3}),make('text',{x,y:y-1,'text-anchor':'middle'},e.label.replace('Claude ','')),make('text',{x,y:y+13,'text-anchor':'middle',class:'node-effort'},'inferred from date'));svg.append(group);
      });
      status.textContent=`${rows.filter(r=>r.kind==='retry').length} retries · ${rows.filter(r=>r.kind==='revisit').length} revisits · ${seen.size} similar-prompt connections. Arrows follow time; spacing follows order.`;
      svg.dataset.loaded='true';
    } catch(error) {status.textContent=error.message;}
  })();
}
