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
  const terms=[...new Set((query.match(/[\p{L}\p{N}_]+/gu)||[]).filter(t=>t.length>=3||/[^\x00-\x7F]/.test(t)))].sort((a,b)=>b.length-a.length);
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


const searchSection = document.querySelector('#archive-search');
const searchForm = document.querySelector('#archive-search-form');
const recallPanel = document.querySelector('#recall-panel');
const recallBriefHead = document.querySelector('#recall-brief-head');
const recallTopicsEl = document.querySelector('#recall-topics');
const recallGraphWrap = document.querySelector('#recall-graph-wrap');
const recallSvg = document.querySelector('#recall-svg');
const recallDigestEl = document.querySelector('#recall-digest');
const recallRawWrap = document.querySelector('#recall-raw-wrap');
const recallTokenMeta = document.querySelector('#recall-token-meta');
const recallMdPreview = document.querySelector('#recall-markdown-preview');
const recallMcpHint = document.querySelector('#recall-mcp-hint');
const recallCopyPromptBtn = document.querySelector('#recall-copy-prompt-btn');
const recallSetupToggle = document.querySelector('#recall-setup-toggle');
const recallSetupPopover = document.querySelector('#recall-setup-popover');
const recallMcpCmd = document.querySelector('#recall-mcp-cmd');
const recallCopyBtn = document.querySelector('#recall-copy-btn');
let currentStarterPrompt = '';

function truncateText(text, maxLen) {
  const s = String(text || '').replace(/\s+/g, ' ').trim();
  return s.length <= maxLen ? s : s.slice(0, maxLen - 1).trimEnd() + '…';
}

function renderRecallSubgraph(svg, data) {
  svg.replaceChildren();
  const sg = data.subgraph || {nodes: [], edges: []};
  const nodes = sg.nodes || [];
  const edges = sg.edges || [];
  if (!nodes.length) return false;

  const make = (tag, attrs = {}, text = '') => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    if (text) el.textContent = text;
    return el;
  };

  const topics = nodes.filter(n => n.kind === 'Topic');
  const intents = nodes.filter(n => n.kind === 'TaskIntent');
  const convs = nodes.filter(n => n.kind === 'Conversation');
  const facts = nodes.filter(n => n.kind === 'Fact').slice(0, 4);
  const linked = nodes.filter(n => n.kind === 'LinkedTopic').slice(0, 4);
  const convMap = new Map((data.conversations || []).map(c => [c.id, c]));

  const width = Math.max(720, Math.max(convs.length, facts.length * 1.4, 3) * 116 + 56);
  const pos = new Map();

  // Tier 1: Topic pills
  const topicY = 34;
  const topicWidths = topics.map(t => Math.min(280, Math.max(150, t.label.length * 7.2 + 52)));
  const topicGap = 24;
  const topicTotalW = topicWidths.reduce((a, b) => a + b, 0) + Math.max(0, topics.length - 1) * topicGap;
  let cursorX = (width - topicTotalW) / 2;
  topics.forEach((t, i) => {
    const w = topicWidths[i];
    pos.set(t.id, {x: cursorX + w / 2, y: topicY, w, h: 32, kind: 'Topic'});
    cursorX += w + topicGap;
  });

  // Tier 2: TaskIntent pills (optional)
  const hasIntents = intents.length > 0;
  const intentY = 92;
  if (hasIntents) {
    const intentWidths = intents.map(n => Math.min(250, Math.max(130, n.label.length * 6.5 + 34)));
    const gap = 16;
    const totalW = intentWidths.reduce((a, b) => a + b, 0) + Math.max(0, intents.length - 1) * gap;
    let ix = Math.max(24, (width - totalW) / 2);
    intents.forEach((n, i) => {
      const w = intentWidths[i];
      pos.set(n.id, {x: ix + w / 2, y: intentY, w, h: 26, kind: 'TaskIntent'});
      ix += w + gap;
    });
  }

  // Tier 3: Chronological Conversation chain
  const convY = hasIntents ? 184 : 138;
  if (convs.length === 1) {
    pos.set(convs[0].id, {x: width / 2, y: convY, r: 17, kind: 'Conversation'});
  } else if (convs.length > 1) {
    const pad = 76;
    const step = (width - pad * 2) / (convs.length - 1);
    convs.forEach((c, i) => {
      pos.set(c.id, {x: pad + i * step, y: convY, r: 17, kind: 'Conversation'});
    });
  }

  // Tier 4: Facts (decisions / proposals / topic observations)
  let nextY = convY + 72;
  if (facts.length) {
    const factY = nextY + 26;
    const gap = 28;
    const pad = 28;
    const cardW = Math.min(310, Math.floor((width - pad * 2 - gap * (facts.length - 1)) / facts.length));
    const totalW = facts.length * cardW + (facts.length - 1) * gap;
    let fx = (width - totalW) / 2;
    facts.forEach(f => {
      pos.set(f.id, {x: fx + cardW / 2, y: factY, w: cardW, h: 48, kind: 'Fact'});
      fx += cardW + gap;
    });
    nextY = factY + 42;
  }

  // Tier 5: Linked topics (optional)
  if (linked.length) {
    const linkedY = nextY + 26;
    const widths = linked.map(l => Math.min(200, Math.max(120, l.label.length * 6.5 + 32)));
    const gap = 14;
    const totalW = widths.reduce((a, b) => a + b, 0) + (linked.length - 1) * gap;
    let lx = Math.max(24, (width - totalW) / 2);
    linked.forEach((l, i) => {
      const w = widths[i];
      pos.set(l.id, {x: lx + w / 2, y: linkedY, w, h: 30, kind: 'LinkedTopic'});
      lx += w + gap;
    });
    nextY = linkedY + 32;
  }

  const height = Math.max(220, nextY + 12);
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.style.minWidth = `${Math.min(width, Math.max(460, convs.length * 88))}px`;

  // Arrow markers
  const defs = make('defs');
  for (const [id, fill] of [['rc-arrow-retry', '#f2556b'], ['rc-arrow-revisit', '#111315'], ['rc-arrow-fact', '#4a525c']]) {
    const marker = make('marker', {id, viewBox: '0 0 10 10', refX: 8, refY: 5, markerWidth: 5, markerHeight: 5, orient: 'auto-start-reverse'});
    marker.append(make('path', {d: 'M 0 1 L 9 5 L 0 9 z', fill}));
    defs.append(marker);
  }
  svg.append(defs);

  // Layer 1: Structural & background edges
  const edgeLayer = make('g', {class: 'rc-edges'});
  const convIndex = new Map(convs.map((c, i) => [c.id, i]));
  for (const e of edges) {
    const a = pos.get(e.source), b = pos.get(e.target);
    if (!a || !b) continue;
    if (e.relation === 'IN_TOPIC') {
      const midY = (a.y + b.y) / 2;
      edgeLayer.append(make('path', {d: `M ${a.x} ${a.y - a.h / 2} C ${a.x} ${midY}, ${b.x} ${midY}, ${b.x} ${b.y + b.h / 2}`, class: 'rc-edge rc-edge-tax'}));
    } else if (e.relation === 'ABOUT') {
      const topY = b.y + (b.h ? b.h / 2 : 16);
      const botY = a.y - (a.r ? a.r + 3 : a.h / 2);
      const midY = (topY + botY) / 2;
      edgeLayer.append(make('path', {d: `M ${a.x} ${botY} C ${a.x} ${midY}, ${b.x} ${midY}, ${b.x} ${topY}`, class: 'rc-edge rc-edge-about'}));
    } else if (e.relation === 'EVIDENCED_BY') {
      const midY = (a.y - a.h / 2 + b.y + (b.r || 16) + 26) / 2;
      edgeLayer.append(make('path', {d: `M ${a.x} ${a.y - a.h / 2} C ${a.x} ${midY}, ${b.x} ${midY}, ${b.x} ${b.y + (b.r || 16) + 34}`, class: 'rc-edge rc-edge-evidence'}));
    } else if (e.relation === 'SIMILAR_TO') {
      const dist = Math.abs(b.x - a.x);
      const lift = Math.min(54, 24 + dist * 0.08);
      const d = `M ${a.x} ${a.y - 18} Q ${(a.x + b.x) / 2} ${a.y - 18 - lift}, ${b.x} ${b.y - 18}`;
      edgeLayer.append(make('path', {d, class: 'rc-edge rc-edge-sim'}));
    } else if (e.relation === 'LINKED_TOPIC') {
      const d = `M ${a.x} ${a.y + a.h / 2} C ${a.x} ${(a.y + b.y) / 2}, ${b.x} ${(a.y + b.y) / 2}, ${b.x} ${b.y - b.h / 2}`;
      edgeLayer.append(make('path', {d, class: 'rc-edge rc-edge-linked'}));
    } else if (e.relation === 'LANDED_AS' || e.relation === 'SUPERSEDED_BY' || e.relation === 'CONTRADICTS') {
      const dir = b.x >= a.x ? 1 : -1;
      const x1 = a.x + dir * (a.w / 2);
      const x2 = b.x - dir * (b.w / 2 + 2);
      const p = make('path', {d: `M ${x1} ${a.y} L ${x2} ${b.y}`, class: 'rc-edge rc-edge-factlink', 'marker-end': 'url(#rc-arrow-fact)'});
      edgeLayer.append(p);
    }
  }

  // Highlighted evolution edges (RETRIED_AS / REVISITED_AS) drawn on top of structural edges
  for (const e of edges) {
    if (e.relation !== 'RETRIED_AS' && e.relation !== 'REVISITED_AS') continue;
    const a = pos.get(e.source), b = pos.get(e.target);
    if (!a || !b) continue;
    const ia = convIndex.get(e.source) ?? 0, ib = convIndex.get(e.target) ?? 0;
    const span = Math.abs(ib - ia);
    const dir = b.x >= a.x ? 1 : -1;
    const isRetry = e.relation === 'RETRIED_AS';
    let d, labelX, labelY;
    if (span <= 1) {
      const x1 = a.x + dir * 22, x2 = b.x - dir * 23;
      d = `M ${x1} ${a.y} L ${x2} ${b.y}`;
      labelX = (x1 + x2) / 2;
      labelY = a.y - 10;
    } else {
      const lift = Math.min(58, 28 + span * 10);
      d = `M ${a.x} ${a.y - 20} Q ${(a.x + b.x) / 2} ${a.y - 20 - lift}, ${b.x} ${b.y - 20}`;
      labelX = (a.x + b.x) / 2;
      labelY = a.y - 20 - lift * 0.54;
    }
    const g = make('g', {class: `rc-evo ${isRetry ? 'is-retry' : 'is-revisit'}`});
    g.append(make('path', {
      d,
      class: `rc-edge ${isRetry ? 'rc-edge-retry' : 'rc-edge-revisit'}`,
      'marker-end': isRetry ? 'url(#rc-arrow-retry)' : 'url(#rc-arrow-revisit)',
    }));
    if (e.turns_delta != null) {
      const sign = e.turns_delta >= 0 ? '+' : '';
      const deltaText = `${sign}${e.turns_delta}t`;
      const tw = deltaText.length * 6.5 + 10;
      g.append(make('rect', {x: labelX - tw / 2, y: labelY - 10, width: tw, height: 15, rx: 4, class: 'rc-delta-bg'}));
      g.append(make('text', {x: labelX, y: labelY + 1, 'text-anchor': 'middle', class: `rc-delta-text ${isRetry ? 'is-retry' : ''}`}, deltaText));
    }
    g.append(make('title', {}, `${e.relation}${e.gap_minutes != null ? ' · ' + formatGap(e.gap_minutes) : ''}${e.turns_delta != null ? ' · ' + countLabel(e.turns_delta, 'turn', true) : ''}`));
    edgeLayer.append(g);
  }
  svg.append(edgeLayer);

  // Layer 2: Nodes
  const nodeLayer = make('g', {class: 'rc-nodes'});

  for (const t of topics) {
    const p = pos.get(t.id);
    const g = make('g', {class: 'rc-node-topic'});
    g.append(make('rect', {x: p.x - p.w / 2, y: p.y - p.h / 2, width: p.w, height: p.h, rx: 16}));
    g.append(make('circle', {cx: p.x - p.w / 2 + 16, cy: p.y, r: 4, class: 'rc-topic-dot'}));
    g.append(make('text', {x: p.x + 6, y: p.y + 4, 'text-anchor': 'middle'}, truncateText(t.label, 30)));
    g.append(make('title', {}, `Topic: ${t.label} (${t.id}) · ${countLabel(t.conversation_count || 0, 'conversation')}`));
    nodeLayer.append(g);
  }

  for (const n of intents) {
    const p = pos.get(n.id);
    const g = make('g', {class: 'rc-node-intent'});
    g.append(make('rect', {x: p.x - p.w / 2, y: p.y - p.h / 2, width: p.w, height: p.h, rx: 13}));
    g.append(make('text', {x: p.x, y: p.y + 4, 'text-anchor': 'middle'}, truncateText(n.label, 30)));
    g.append(make('title', {}, `TaskIntent: ${n.label} (${n.id})`));
    nodeLayer.append(g);
  }

  for (const c of convs) {
    const p = pos.get(c.id);
    const full = convMap.get(c.id) || {};
    const wrapper = full.url ? make('a', {href: full.url, class: 'rc-conv-link'}) : make('g', {});
    const g = make('g', {class: `rc-node-conv ${c.matched ? 'is-matched' : ''}`});
    if (c.matched) {
      g.append(make('circle', {cx: p.x, cy: p.y, r: 21, class: 'rc-conv-halo'}));
    }
    g.append(make('circle', {cx: p.x, cy: p.y, r: 16, class: 'rc-conv-dot'}));
    g.append(make('text', {x: p.x, y: p.y + 4, 'text-anchor': 'middle', class: 'rc-conv-turns'}, `${c.turns || 0}t`));
    g.append(make('text', {x: p.x, y: p.y + 33, 'text-anchor': 'middle', class: 'rc-conv-date'}, c.date || 'undated'));
    const sub = c.corrections > 0 ? `${c.corrections} corr` : (c.matched ? 'matched' : '0 corr');
    g.append(make('text', {x: p.x, y: p.y + 47, 'text-anchor': 'middle', class: `rc-conv-sub ${c.corrections > 0 ? 'has-corr' : ''}`}, sub));
    g.append(make('title', {}, `${c.date || ''} · ${c.label}\n${countLabel(c.turns || 0, 'turn')} · ${countLabel(c.corrections || 0, 'correction')}\n${full.matched_excerpt || full.prompt || ''}`));
    wrapper.append(g);
    nodeLayer.append(wrapper);
  }

  for (const f of facts) {
    const p = pos.get(f.id);
    const state = f.state || 'current';
    const baseTag = state === 'decided'
      ? 'DECIDED'
      : state === 'open_proposal'
        ? 'OPEN PROPOSAL'
        : state === 'landed'
          ? 'PROPOSED → LANDED'
          : state === 'superseded'
            ? 'SUPERSEDED'
            : state === 'conflict'
              ? 'CONFLICT'
              : 'OBSERVATION';
    const tag = f.period ? `${baseTag} · ${f.period}` : baseTag;
    const g = make('g', {class: `rc-node-fact is-${state}`});
    g.append(make('rect', {x: p.x - p.w / 2, y: p.y - p.h / 2, width: p.w, height: p.h, rx: 8, class: 'rc-fact-box'}));
    g.append(make('rect', {x: p.x - p.w / 2, y: p.y - p.h / 2, width: 3.5, height: p.h, rx: 2, class: 'rc-fact-bar'}));
    g.append(make('text', {x: p.x - p.w / 2 + 12, y: p.y - 6, class: 'rc-fact-tag'}, tag));
    const maxChars = Math.max(22, Math.floor((p.w - 22) / 5.7));
    g.append(make('text', {x: p.x - p.w / 2 + 12, y: p.y + 12, class: 'rc-fact-label'}, truncateText(f.label, maxChars)));
    g.append(make('title', {}, `[${tag}] ${f.label}`));
    nodeLayer.append(g);
  }

  for (const l of linked) {
    const p = pos.get(l.id);
    const g = make('g', {class: 'rc-node-linked'});
    g.append(make('rect', {x: p.x - p.w / 2, y: p.y - p.h / 2, width: p.w, height: p.h, rx: 15}));
    g.append(make('text', {x: p.x, y: p.y + 4, 'text-anchor': 'middle'}, truncateText(l.label, 24)));
    g.append(make('title', {}, `Linked topic: ${l.label} (${l.detail || l.link_relation || ''})`));
    nodeLayer.append(g);
  }

  svg.append(nodeLayer);
  return true;
}

function closeSetupPopover() {
  if (recallSetupPopover) recallSetupPopover.hidden = true;
  if (recallSetupToggle) recallSetupToggle.setAttribute('aria-expanded', 'false');
}

function renderRecallResult(data, queryText) {
  const status = document.querySelector('#search-status');
  const brief = data.brief || {};
  recallBriefHead.replaceChildren();
  recallTopicsEl.replaceChildren();
  recallDigestEl.replaceChildren();
  recallSvg.replaceChildren();
  closeSetupPopover();

  if (data.mcp_command && recallMcpCmd) recallMcpCmd.textContent = data.mcp_command;
  if (recallMdPreview) recallMdPreview.textContent = data.markdown || '';
  currentStarterPrompt = brief.starter_prompt || '';

  if (!data.matched) {
    status.textContent = '';
    const unavailable = data.match_status === 'unavailable' || brief.match_status === 'unavailable';
    const card = document.createElement('div');
    card.className = 'recall-no-match';
    const badge = document.createElement('span');
    badge.className = 'recall-status-pill is-none mono';
    badge.textContent = unavailable ? 'Search unavailable' : 'No relevant history found';
    const msg = document.createElement('p');
    msg.textContent = brief.message || (unavailable
      ? 'Local recall search was unavailable. Check the local embedding model and store search indexes.'
      : 'Nothing in this local graph cleared the confidence threshold. Treat this as a fresh conversation.');
    card.append(badge, msg);
    recallBriefHead.append(card);
    recallGraphWrap.hidden = true;
    if (recallRawWrap) recallRawWrap.hidden = true;
    if (recallMcpHint) recallMcpHint.hidden = true;
    recallPanel.hidden = false;
    return;
  }

  const topics = brief.topics || data.topics || [];
  const currentState = brief.current_state || [];
  const superseded = brief.superseded || [];
  const corrections = brief.corrections || [];
  const evolutionArc = brief.evolution_arc || [];
  const handles = brief.handles || {};
  const neighborTopics = handles.neighbor_topics || [];
  const convHandles = handles.conversations || [];
  const patterns = handles.patterns || [];
  const habits = handles.habits || [];
  const cypherHint = handles.cypher_hint || '';

  const matchLabel = brief.match_status === 'strong' ? 'Strong match' : 'Moderate match';
  const tokStr = brief.approx_tokens ? `~${brief.approx_tokens} tokens` : '';
  status.textContent = '';

  // 1. Topic Brief status bar (mirrors MCP header)
  const headBar = document.createElement('div');
  headBar.className = 'recall-brief-bar';
  const pill = document.createElement('span');
  pill.className = `recall-status-pill ${brief.match_status === 'strong' ? 'is-strong' : 'is-moderate'} mono`;
  pill.textContent = `${matchLabel} · ${Number(brief.confidence || 0).toFixed(2)}`;
  const briefMeta = document.createElement('span');
  briefMeta.className = 'mono muted recall-brief-budget';
  briefMeta.textContent = tokStr + (brief.trimmed ? ' (trimmed to budget)' : ' · Topic Brief');
  headBar.append(pill, briefMeta);
  recallBriefHead.append(headBar);
  if (data.search_degraded || brief.search_degraded) {
    const warn = document.createElement('p');
    warn.className = 'recall-degraded-note muted';
    const reason = data.search_error || brief.search_error;
    warn.textContent = reason
      ? `Search degraded (${reason}); showing fallback matches only.`
      : 'Local search was degraded; showing fallback matches only.';
    recallBriefHead.append(warn);
  }

  // Located top 1-2 topics
  for (const t of topics) {
    const row = document.createElement('div');
    row.className = 'recall-topic-row';
    const left = document.createElement('div');
    left.className = 'recall-topic-main';
    const head = document.createElement('div');
    head.className = 'recall-topic-title';
    const dot = document.createElement('i');
    dot.className = 'recall-topic-dot';
    const name = document.createElement('strong');
    name.textContent = t.label;
    const idTag = document.createElement('span');
    idTag.className = 'mono muted';
    idTag.textContent = t.id;
    head.append(dot, name, idTag);
    const meta = document.createElement('p');
    meta.className = 'recall-topic-meta mono';
    const span = t.first_date && t.last_date && t.first_date !== t.last_date ? `${t.first_date} → ${t.last_date}` : (t.first_date || 'undated');
    const parts = [countLabel(t.conversation_count, 'chat'), span];
    if (t.retry_count) parts.push(`${t.retry_count} ${t.retry_count === 1 ? 'retry' : 'retries'}`);
    if (t.revisit_count) parts.push(countLabel(t.revisit_count, 'revisit'));
    meta.textContent = parts.join(' · ');
    left.append(head, meta);
    if (t.intents && t.intents.length) {
      const intentLine = document.createElement('p');
      intentLine.className = 'recall-topic-intents';
      intentLine.textContent = 'Intents: ' + t.intents.slice(0, 3).map(i => i.label).join(', ');
      left.append(intentLine);
    }
    row.append(left);
    const links = document.createElement('div');
    links.className = 'recall-topic-links mono';
    if (t.wiki_url) {
      const a = document.createElement('a');
      a.href = t.wiki_url;
      a.textContent = 'Wiki ↗';
      links.append(a);
    }
    if (t.graph_url) {
      const a = document.createElement('a');
      a.href = t.graph_url;
      a.textContent = 'Graph ↓';
      links.append(a);
    }
    if (links.childNodes.length) row.append(links);
    recallTopicsEl.append(row);
  }

  // Visual subgraph overview
  const drew = renderRecallSubgraph(recallSvg, data);
  recallGraphWrap.hidden = !drew;

  const makeSection = (title) => {
    const sec = document.createElement('div');
    sec.className = 'recall-section';
    const h = document.createElement('h3');
    h.className = 'recall-subhead';
    h.textContent = title;
    sec.append(h);
    return sec;
  };

  // 2. Current state & decisions (clearly separated from superseded/landed)
  if (currentState.length || superseded.length) {
    const sec = makeSection('Current state & decisions');
    if (currentState.length) {
      const list = document.createElement('ul');
      list.className = 'recall-list';
      for (const item of currentState) {
        const li = document.createElement('li');
        const state = item.state || 'current';
        const tag = document.createElement('span');
        tag.className = `recall-tag ${state === 'decided' ? 'is-decided' : state === 'open_proposal' ? 'is-proposed' : state === 'conflict' ? 'is-conflict' : 'is-observed'}`;
        tag.textContent = state === 'decided' ? 'decided' : state === 'open_proposal' ? 'open proposal' : state === 'conflict' ? 'conflict' : 'observed';
        const txt = document.createElement('span');
        txt.className = 'recall-list-text';
        txt.textContent = item.statement;
        const meta = document.createElement('span');
        meta.className = 'mono muted recall-list-meta';
        meta.textContent = [item.period, item.id ? item.id.slice(0, 10) : ''].filter(Boolean).join(' · ');
        meta.title = `fact ${item.id || ''}`;
        li.append(tag, txt, meta);
        list.append(li);
      }
      sec.append(list);
    }
    if (superseded.length) {
      const subBlock = document.createElement('div');
      subBlock.className = 'recall-superseded-block';
      const subHead = document.createElement('h4');
      subHead.className = 'recall-superseded-head';
      subHead.textContent = 'Superseded / landed earlier (historical)';
      const subList = document.createElement('ul');
      subList.className = 'recall-list recall-list-muted';
      for (const item of superseded) {
        const li = document.createElement('li');
        const isLanded = item.state === 'landed';
        const tag = document.createElement('span');
        tag.className = `recall-tag ${isLanded ? 'is-landed' : 'is-superseded'}`;
        tag.textContent = isLanded ? 'landed' : 'superseded';
        const txt = document.createElement('span');
        txt.className = 'recall-list-text';
        txt.textContent = item.statement;
        const meta = document.createElement('span');
        meta.className = 'mono muted recall-list-meta';
        meta.textContent = item.period || '';
        li.append(tag, txt, meta);
        subList.append(li);
      }
      subBlock.append(subHead, subList);
      sec.append(subBlock);
    }
    recallDigestEl.append(sec);
  }

  // 3. Corrections & constraints (first-class)
  if (corrections.length) {
    const sec = makeSection('Corrections & constraints');
    const list = document.createElement('ul');
    list.className = 'recall-list';
    for (const corr of corrections) {
      const li = document.createElement('li');
      const link = document.createElement('a');
      link.className = 'recall-list-text recall-quote';
      link.href = corr.url || datasetUrl(`/conversation/${encodeURIComponent(corr.conversation_id)}?turn=${encodeURIComponent(corr.turn_id)}#matched-turn`);
      link.textContent = `“${corr.text}”`;
      const meta = document.createElement('span');
      meta.className = 'mono muted recall-list-meta';
      meta.textContent = corr.date || '';
      meta.title = `${corr.conversation_id} / ${corr.turn_id}`;
      li.append(link, meta);
      list.append(li);
    }
    sec.append(list);
    recallDigestEl.append(sec);
  }

  // 4. Evolution arc (2-4 chronological bullets)
  if (evolutionArc.length) {
    const sec = makeSection('Evolution arc');
    const list = document.createElement('ul');
    list.className = 'recall-list';
    for (const b of evolutionArc) {
      const li = document.createElement('li');
      const tag = document.createElement('span');
      const kind = b.kind || 'milestone';
      tag.className = `recall-tag ${kind === 'retry' ? 'is-retry' : kind === 'decision' ? 'is-decided' : ''}`;
      tag.textContent = kind;
      const txt = document.createElement('span');
      txt.className = 'recall-list-text';
      const dateEl = document.createElement('strong');
      dateEl.className = 'mono recall-arc-date';
      dateEl.textContent = b.date || 'undated';
      txt.append(dateEl, document.createTextNode(` — ${b.summary}`));
      li.append(tag, txt);
      list.append(li);
    }
    sec.append(list);
    recallDigestEl.append(sec);
  }

  // 5. Drill-down handles (neighbor topics, clickable conversation/prompt IDs, patterns/habits, Cypher)
  const handlesSec = makeSection('Drill-down handles');
  if (neighborTopics.length) {
    const nb = document.createElement('div');
    nb.className = 'recall-neighbors mono';
    const lbl = document.createElement('span');
    lbl.className = 'muted';
    lbl.textContent = 'Neighbor topics: ';
    nb.append(lbl);
    neighborTopics.forEach((lt, idx) => {
      if (idx > 0) nb.append(document.createTextNode(' · '));
      const el = lt.graph_url ? document.createElement('a') : document.createElement('span');
      if (lt.graph_url) el.href = lt.graph_url;
      el.textContent = `${lt.label} (${lt.detail})`;
      el.title = lt.id;
      nb.append(el);
    });
    handlesSec.append(nb);
  }
  if (convHandles.length) {
    const list = document.createElement('ol');
    list.id = 'search-results';
    list.className = 'recall-list recall-handles-list';
    for (const ch of convHandles) {
      const li = document.createElement('li');
      const main = document.createElement('div');
      main.className = 'recall-handle-main';
      const titleRow = document.createElement('div');
      titleRow.className = 'recall-handle-title';
      const a = document.createElement('a');
      a.href = ch.url || datasetUrl(`/conversation/${encodeURIComponent(ch.id)}`);
      a.textContent = ch.title || ch.id;
      const idSpan = document.createElement('code');
      idSpan.className = 'recall-handle-id';
      idSpan.textContent = ch.matched_turn_id || ch.id;
      titleRow.append(a, idSpan);
      main.append(titleRow);
      if (ch.excerpt) {
        const ex = document.createElement('p');
        ex.className = 'recall-handle-excerpt search-excerpt';
        highlightTerms(ex, ch.excerpt, queryText);
        main.append(ex);
      }
      const meta = document.createElement('span');
      meta.className = 'mono muted recall-list-meta';
      const mParts = [ch.date, `${ch.turns}t`, `${ch.corrections}c`];
      if (ch.match_channels) mParts.push(ch.match_channels);
      meta.textContent = mParts.filter(Boolean).join(' · ');
      li.append(main, meta);
      list.append(li);
    }
    handlesSec.append(list);
  }
  if (patterns.length || habits.length) {
    const strip = document.createElement('p');
    strip.className = 'recall-context-line mono';
    const bits = [];
    if (patterns.length) bits.push('Patterns: ' + patterns.slice(0, 4).map(p => `${p.name} (${p.count})`).join(', '));
    if (habits.length) bits.push('Habits: ' + habits.slice(0, 3).map(h => h.formatted).join(', '));
    strip.textContent = bits.join(' · ');
    handlesSec.append(strip);
  }
  if (cypherHint) {
    const cypherLine = document.createElement('p');
    cypherLine.className = 'recall-cypher-line mono';
    const lbl = document.createElement('span');
    lbl.className = 'muted';
    lbl.textContent = 'Relate Cypher: ';
    const code = document.createElement('code');
    code.textContent = cypherHint;
    cypherLine.append(lbl, code);
    handlesSec.append(cypherLine);
  }
  recallDigestEl.append(handlesSec);

  if (recallRawWrap) {
    recallRawWrap.open = false;
    recallRawWrap.hidden = false;
  }
  if (recallTokenMeta) {
    recallTokenMeta.textContent = tokStr ? `${tokStr} · Markdown` : 'Markdown';
  }
  if (recallMcpHint) recallMcpHint.hidden = false;
  recallPanel.hidden = false;

  if (drew) {
    const scroller = recallSvg.parentElement;
    if (scroller) scroller.scrollLeft = 0;
  }
}

searchForm?.addEventListener('submit', async event => {
  event.preventDefault();
  const input = document.querySelector('#archive-search-input');
  const queryText = input.value.trim();
  if (!queryText) return;
  const button = searchForm.querySelector('button[type="submit"]');
  const status = document.querySelector('#search-status');
  button.disabled = true;
  status.textContent = 'Locating topic & subgraph…';
  try {
    const response = await fetch(datasetUrl('/api/recall'), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({q: queryText}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Topic recall is unavailable. Check the local embedding model and store.');
    renderRecallResult(data, queryText);
  } catch (error) {
    status.textContent = error.message;
    if (recallPanel) recallPanel.hidden = true;
  } finally {
    button.disabled = false;
  }
});

for (const sampleBtn of document.querySelectorAll('[data-start-search]')) {
  sampleBtn.addEventListener('click', event => {
    const input = document.querySelector('#archive-search-input');
    if (event.currentTarget.dataset.startSearch) {
      input.value = event.currentTarget.dataset.startSearch;
      searchForm.requestSubmit();
    }
    document.querySelector('.archive-search').scrollIntoView({behavior: 'smooth', block: 'start'});
    input.focus({preventScroll: true});
  });
}

recallCopyPromptBtn?.addEventListener('click', async () => {
  if (!currentStarterPrompt) return;
  try {
    await navigator.clipboard.writeText(currentStarterPrompt);
    recallCopyPromptBtn.textContent = 'Copied starter prompt';
  } catch {
    recallCopyPromptBtn.textContent = 'Copy unavailable';
  }
  setTimeout(() => { recallCopyPromptBtn.textContent = 'Copy starter prompt'; }, 1800);
});

recallSetupToggle?.addEventListener('click', () => {
  if (!recallSetupPopover) return;
  const open = recallSetupPopover.hidden;
  recallSetupPopover.hidden = !open;
  recallSetupToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
});

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && recallSetupPopover && !recallSetupPopover.hidden) {
    closeSetupPopover();
    recallSetupToggle?.focus();
  }
});

recallCopyBtn?.addEventListener('click', async () => {
  const cmd = recallMcpCmd?.textContent?.trim();
  if (!cmd) return;
  try {
    await navigator.clipboard.writeText(cmd);
    recallCopyBtn.textContent = 'Copied';
  } catch {
    recallCopyBtn.textContent = 'Select command';
  }
  setTimeout(() => { recallCopyBtn.textContent = 'Copy'; }, 1600);
});

if (searchForm && window.location.hash.startsWith('#recall=')) {
  const input = document.querySelector('#archive-search-input');
  try {
    const hashQuery = decodeURIComponent(window.location.hash.slice('#recall='.length)).trim().slice(0, 2000);
    if (hashQuery && input) {
      input.value = hashQuery;
      searchForm.requestSubmit();
    }
  } catch {
    // Ignore malformed URI fragments.
  }
}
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
  const palette=['#111315','#3d444d','#666f7a','#8d95a0','#f2556b','#282d34','#525a64','#a8b0ba'];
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
    for(const [key,label] of [['gap_minutes','Time between chats'],['turns_delta','Change in user turns'],['corrections_delta','Change in corrections'],['prompt_similarity','Prompt similarity']]) {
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
    patterns.forEach(p=>{const {x,y}=patternPoints.get(p.id),g=make('g',{class:'pattern-node'});g.append(make('rect',{x:x-68,y:y-15,width:136,height:30,rx:15}),make('text',{x,y:y+4,'text-anchor':'middle'},p.label));svg.append(g);});
    eras.forEach(e=>{const {x,y}=eraPoints.get(e.id),g=make('g',{class:'era-node'});g.append(make('rect',{x:x-100,y:y-16,width:200,height:36,rx:10}),make('text',{x,y:y-1,'text-anchor':'middle'},e.label.replace('Claude ','')),make('text',{x,y:y+13,'text-anchor':'middle',class:'node-effort'},'inferred from date'));svg.append(g);});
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
