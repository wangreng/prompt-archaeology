"""Local, descriptive profile from persisted extraction; never calls a provider."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import numpy as np


def cluster_intents(intents, target=10):
    """Deterministic spherical k-means; labels are the closest original intent."""
    usable = [i for i in intents if i.get('embedding') and np.linalg.norm(i['embedding']) > 0]
    if not usable:
        return {}, []
    # Existing FastEmbed intent vectors have one dimension; ignore malformed vectors.
    dimensions = Counter(len(i['embedding']) for i in usable).most_common(1)[0][0]
    usable = [i for i in usable if len(i['embedding']) == dimensions]
    x = np.asarray([i['embedding'] for i in usable], dtype=float)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    centers = [x[0]]
    for _ in range(min(target, len(x))-1):
        distance = 1 - (x @ np.array(centers).T).max(axis=1)
        if distance.max() < 1e-8:
            break
        centers.append(x[int(distance.argmax())])
    centers = np.array(centers)
    for _ in range(60):
        assignment = (x @ centers.T).argmax(axis=1)
        updated = centers.copy()
        for j in range(len(centers)):
            if np.any(assignment == j):
                mean = x[assignment == j].mean(axis=0)
                updated[j] = mean / max(np.linalg.norm(mean), 1e-12)
        if np.allclose(centers, updated, atol=1e-7):
            break
        centers = updated
    assignment = (x @ centers.T).argmax(axis=1)
    mapping, topics = {}, []
    for j in sorted(set(assignment)):
        members = np.where(assignment == j)[0]
        anchor = usable[int(members[(x[members] @ centers[j]).argmax()])]
        tid = 'topic-' + sha256(anchor['id'].encode()).hexdigest()[:16]
        topics.append({'id':tid, 'label':anchor['label'], 'intent_count':len(members)})
        mapping.update({usable[int(i)]['id']:tid for i in members})
    return mapping, topics


def load_profile(db):
    rows = db.execute('MATCH(p:Profile {id:"local"}) RETURN p.payload AS payload')
    return json.loads(rows[0]['payload']) if rows else None


def invalidate_profile(db):
    for label in ('Profile','Habit','Topic'):
        db.execute(f'MATCH(n:{label}) DETACH DELETE n')


def build_profile(db, timezone='Asia/Shanghai'):
    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        raise ValueError('Unknown IANA timezone: ' + timezone) from None
    chats = db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.created_at AS created_at,c.prompt AS prompt,c.turns AS turns,c.corrections AS corrections,c.patterns AS patterns ORDER BY c.id')
    intents = db.execute('MATCH(t:TaskIntent) RETURN t.id AS id,t.label AS label,t.embedding AS embedding ORDER BY t.id')
    membership = db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN c.id AS cid,t.id AS tid ORDER BY t.id')
    mapping, topics = cluster_intents(intents)
    assignment = {}
    for row in membership:
        if row['tid'] in mapping:
            assignment.setdefault(row['cid'], mapping[row['tid']])
    if any(c['id'] not in assignment for c in chats):
        topics.append({'id':'topic-unclustered','label':'Unclustered — no intent embedding','intent_count':0})
    topic_by_id = {t['id']:t for t in topics}
    heatmap = [[0]*24 for _ in range(7)]
    dates = [datetime.fromisoformat(c['created_at'].replace('Z','+00:00')).astimezone(tz) for c in chats]
    first_year = min([2024]+[d.year for d in dates])
    last_year = max([2026]+[d.year for d in dates])
    monthly = {f'{y}-{m:02}': {'month':f'{y}-{m:02}','count':0,'topics':{},'patterns':{}} for y in range(first_year,last_year+1) for m in range(1,13)}
    members = {t['id']:[] for t in topics}
    for c, date in zip(chats, dates):
        tid = assignment.setdefault(c['id'], 'topic-unclustered')
        members[tid].append(c)
        heatmap[date.weekday()][date.hour] += 1
        month = monthly[date.strftime('%Y-%m')]
        month['count'] += 1
        month['topics'][tid] = month['topics'].get(tid,0)+1
        for pattern in c['patterns'] or []:
            month['patterns'][pattern] = month['patterns'].get(pattern,0)+1
    for tid, group in members.items():
        t=topic_by_id[tid]
        denominator=sum(max((c['turns'] or 0)-1,0) for c in group)
        corrections=sum(c['corrections'] or 0 for c in group)
        t.update(count=len(group), corrections=corrections, followups=denominator,
                 correction_rate=corrections/denominator if denominator else 0,
                 median_turns=median(c['turns'] or 0 for c in group) if group else 0)
    topics = [t for t in topics if t['count']]
    topics.sort(key=lambda t:(-t['correction_rate'],-t['median_turns'],t['label']))
    followups={name:0 for name in ('correction','refinement','new-question','unknown')}
    for row in db.execute('MATCH(t:Turn) WHERE t.position>0 RETURN t.followup_kind AS kind,count(t) AS n'):
        followups[row['kind'] if row['kind'] in followups else 'unknown'] += row['n']
    retry_count = db.execute('MATCH()-[:RETRIED_AS]->(c:Conversation) RETURN count(DISTINCT c.id) AS n')[0]['n']
    n=len(chats)
    p={'timezone':timezone,'total':n,'heatmap':heatmap,
       'hours':[sum(day[h] for day in heatmap) for h in range(24)],
       'weekday':[sum(day) for day in heatmap], 'monthly':list(monthly.values()),'topics':topics,
       'median_prompt_chars':median(len(c['prompt'] or '') for c in chats) if n else 0,
       'one_shot_share':sum(c['turns']==1 for c in chats)/n if n else 0,
       'retry_share':retry_count/n if n else 0,'retry_chats':retry_count,'followups':followups}
    habits=[('median_first_prompt_characters',p['median_prompt_chars'],n),
            ('one_shot_share',p['one_shot_share'],n),
            ('retry_share',p['retry_share'],n),
            ('followup_mix',json.dumps(followups),sum(followups.values()))]
    db.begin()
    try:
        invalidate_profile(db)
        db.execute('CREATE(p:Profile {id:"local",timezone:$tz,payload:$payload,conversation_count:$n})',{'tz':timezone,'payload':json.dumps(p,ensure_ascii=False),'n':n})
        for t in topics:
            db.execute('CREATE(t:Topic) SET t += $props',{'props':t})
        for cid, tid in assignment.items():
            db.execute('MATCH(c:Conversation {id:$cid}),(t:Topic {id:$tid}) CREATE(c)-[:ABOUT {source:"local intent clustering"}]->(t)',{'cid':cid,'tid':tid})
        for name,value,evidence in habits:
            db.execute('MATCH(p:Profile {id:"local"}) CREATE(p)-[:HAS_HABIT]->(h:Habit {name:$name,value:$value,evidence_count:$evidence})',{'name':name,'value':value,'evidence':evidence})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return p


def profile_view(profile):
    """Presentation-only coordinates; stored values remain unrounded."""
    if profile is None:
        return None
    p = json.loads(json.dumps(profile))
    colors = ['#315e49','#71816a','#9d8c72','#526d7a','#b2b99f','#8d7050','#7e8d9c','#6d7660','#c6b89f','#9caea1','#c8ccc3']
    for i,t in enumerate(p['topics']):
        t['color']=colors[i%len(colors)]
    # Heatmap normalizes cells, not hourly totals.
    p['peak_hour']=max(1,max(max(day) for day in p['heatmap']))
    p['peak_month']=max(1,max(m['count'] for m in p['monthly']))
    p['sparkline']=' '.join(f"{5+i*530/max(len(p['monthly'])-1,1):.2f},{140-m['count']*110/p['peak_month']:.2f}" for i,m in enumerate(p['monthly']))
    p['correction_share']=p['followups']['correction']/max(sum(p['followups'].values()),1)
    return p
