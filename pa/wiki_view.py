"""Read-only presentation of compiled observations; never infer new facts."""
from collections import defaultdict
from datetime import date
from .wiki import fact_metric


def period_label(fact):
    start=date.fromisoformat(fact['period_start'])
    end=fact['period_end']
    if fact['period_start']==f'{start.year}-01-01' and end==f'{start.year}-06-30':return f'H1 {start.year}'
    if fact['period_start']==f'{start.year}-07-01' and end==f'{start.year}-12-31':return f'H2 {start.year}'
    if fact['period_start']==f'{start.year}-01-01' and end==f'{start.year}-12-31':return str(start.year)
    return f"{fact['period_start']} – {end}"



def prose(f):
    return {'chat_style':f"Most chats were {f['value']}",
            'peak_hour':f['statement'].replace('Peak hour:','Chats peaked at',1),
            'friction':f"Most chats were {f['value']}"}.get(f['metric'],f['statement'])


def present_wiki(data):
    buckets=defaultdict(list)
    mixed_timezones=data.get('mixed_timezones',len({f.get('timezone') for f in data['facts']})>1)
    for raw in data['facts']:
        f=dict(raw);f['period_label']=period_label(f)
        f['prose']=prose(f)
        if mixed_timezones:f['period_label']+=f" ({f.get('timezone','unknown')})"
        buckets[(f['page'],fact_metric(f))].append(f)
    rows=[]
    for key,facts in buckets.items():
        facts.sort(key=lambda f:(f['period_start'],f.get('generation',0),f['id']),reverse=True)
        overall=[f for f in facts if f['source']=='all']
        sources=[f for f in facts if f['source']!='all']
        by_id={f['id']:f for f in sources};neighbors=defaultdict(set)
        for edge in data['links']:
            if edge['kind']=='CONTRADICTS' and edge['a'] in by_id and edge['b'] in by_id:
                neighbors[edge['a']].add(edge['b']);neighbors[edge['b']].add(edge['a'])
        used=set();conflicts=[]
        for f in sources:
            if f['id'] in used or f['id'] not in neighbors:continue
            pending=[f['id']];ids=set(pending)
            while pending:
                for other in neighbors[pending.pop()]-ids:ids.add(other);pending.append(other)
            used.update(ids);conflicts.append([s for s in sources if s['id'] in ids])
        quiet=[f for f in sources if f['id'] not in used]
        lead=next((f for f in overall if f.get('active',True) and not f.get('superseded',False)),overall[0] if overall else None)
        # Source-only search results remain readable without inventing an aggregate.
        if lead is None and quiet:lead=quiet.pop(0)
        history=[f for f in overall if f is not lead]
        predecessors={e['a'] for e in data['links'] if lead and e['kind']=='SUPERSEDED_BY' and e['b']==lead['id']}
        history.sort(key=lambda f:(f['id'] in predecessors,f.get('generation',0) if f['id'] in predecessors else 0,f['period_start']),reverse=True)
        rows.append({'lead':lead,'history':history,'sources':quiet,'conflicts':conflicts})
    return rows
