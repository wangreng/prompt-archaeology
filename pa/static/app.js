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
      const width = Math.max(900,conversations.length * 112);
      svg.setAttribute('viewBox',`0 0 ${width} 350`);
      svg.style.minWidth = `${width}px`;
      const points = new Map(conversations.map((c,i) => [c.id,{x:60+i*(width-120)/Math.max(1,conversations.length-1),y:140}]));
      const patternPoints = new Map(patterns.map((p,i) => [p.id,{x:(i+1)*width/(patterns.length+1),y:290}]));
      const defs = make('defs');
      const marker = make('marker',{id:'evolution-arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:5,markerHeight:5,orient:'auto-start-reverse'});
      marker.append(make('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#315e49'}));defs.append(marker);svg.append(defs);
      const seen = new Set();
      for (const edge of rows.filter(r => ['evolution','similarity','uses_pattern'].includes(r.kind))) {
        const a = points.get(edge.source);
        const b = edge.kind === 'uses_pattern' ? patternPoints.get(edge.target) : points.get(edge.target);
        if (!a || !b) continue;
        if (edge.kind === 'similarity') {
          const key = [edge.source,edge.target].sort().join('|');
          if (seen.has(key)) continue;
          seen.add(key);
        }
        let d;
        if (edge.kind === 'evolution') d = `M ${a.x-19} ${a.y} L ${b.x+20} ${b.y}`;
        else if (edge.kind === 'similarity') {
          const top = Math.max(20,110-Math.abs(a.x-b.x)*.14);
          d = `M ${a.x} ${a.y-19} C ${a.x} ${top}, ${b.x} ${top}, ${b.x} ${b.y-19}`;
        } else d = `M ${a.x} ${a.y+20} Q ${a.x} 240, ${b.x} ${b.y-16}`;
        const path = make('path',{d,class:`graph-edge ${edge.kind}`});
        if (edge.kind === 'evolution') path.setAttribute('marker-end','url(#evolution-arrow)');
        path.append(make('title',{},edge.kind === 'similarity' ? `SIMILAR_TO · score ${Number(edge.value).toFixed(3)}` : edge.kind === 'evolution' ? `EVOLVED_FROM · ${edge.label} · ${Number(edge.value).toFixed(1)} days` : 'USES_PATTERN'));
        svg.append(path);
      }
      conversations.forEach((c,i) => {
        const {x,y} = points.get(c.id);
        const group = make('g',{class:'conversation-node',tabindex:0,role:'button','aria-label':`${c.label.slice(0,10)}, ${c.value} user turns, ${c.detail}`});
        const detail = `${c.label.slice(0,10)} · ${c.detail} · ${c.value} user turns`;
        group.append(make('rect',{x:x-50,y:y-20,width:100,height:90,fill:'transparent','pointer-events':'all'}),make('title',{},detail),make('circle',{cx:x,cy:y,r:18}),make('text',{x,y:y+4,'text-anchor':'middle',class:'node-number'},String(i+1)),make('text',{x,y:y+43,'text-anchor':'middle'},c.label.slice(0,10)),make('text',{x,y:y+60,'text-anchor':'middle',class:'node-effort'},`${c.value} turns`));
        const select = () => { status.textContent=detail; };
        group.addEventListener('click',select);
        group.addEventListener('keydown',e => { if (e.key==='Enter' || e.key===' ') {e.preventDefault();select();} });
        svg.append(group);
      });
      patterns.forEach(p => {
        const {x,y}=patternPoints.get(p.id);
        const group=make('g',{class:'pattern-node'});
        group.append(make('rect',{x:x-68,y:y-15,width:136,height:30,rx:3}),make('text',{x,y:y+4,'text-anchor':'middle'},p.label));svg.append(group);
      });
      const evolutionCount=rows.filter(r=>r.kind==='evolution').length;
      status.textContent=`${evolutionCount} verified evolution links · ${seen.size} similar-prompt connections · ${patterns.length} patterns. Select a conversation for details. Arrows point back to earlier chats; spacing follows order.`;
      svg.dataset.loaded='true';
    } catch(error) {status.textContent=error.message;}
  })();
}
