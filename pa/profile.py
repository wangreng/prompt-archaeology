"""Local, descriptive profile from persisted extraction; never calls a provider."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
import math
import re
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import numpy as np


# Lightweight noun-phrase candidates: contiguous content words after removing
# function words and common task verbs. No language model or downloaded tagger.
LABEL_STOP = set("a an the and or to of for in on with from by as at into about how what why is are be it its your my their this that these those help please analyze analyse discuss explain create write generate make provide get find use using custom specific detailed design behavior behaviour options details task request question answer understand compare improve develop implement build plan solve review debug fix diagnose parse determine whether provided difference between two three summarize identify evaluate assess recommend troubleshoot translate convert information explanation regarding particular given related desired format output based following requested current latest".split())


def short_labels(topics, mapping, intents):
    documents={t['id']:Counter() for t in topics}
    for intent in intents:
        if intent['id'] not in mapping:continue
        words=re.findall(r"[^\W_]+(?:[-'][^\W_]+)*",intent['label'].lower(),re.UNICODE)
        phrases=set()
        for start in range(len(words)):
            for size in range(1,5):
                phrase=words[start:start+size]
                if len(phrase)==size and all(w not in LABEL_STOP for w in phrase):
                    phrases.add(' '.join(phrase))
        documents[mapping[intent['id']]].update(phrases)
    frequency=Counter(phrase for counts in documents.values() for phrase in counts)
    for topic in topics:
        topic['full_label']=topic['label']
        counts=documents[topic['id']]
        if counts:
            # Document-frequency TF-IDF across clusters, weighted by intent
            # occurrence (not repeated words inside one intent).
            def score(phrase):
                return counts[phrase]*(1+math.log((1+len(topics))/(1+frequency[phrase])))*(1+.3*(len(phrase.split())-1))
            candidates=[phrase for phrase in counts if len(phrase.split())>=2 and counts[phrase]>=2] or [phrase for phrase in counts if len(phrase.split())>=2] or list(counts)
            topic['label']=min(candidates,key=lambda phrase:(-score(phrase),-len(phrase.split()),phrase)).capitalize()
        else:topic['label']=' '.join(topic['label'].split()[:4]) or 'Other topics'


def cluster_intents(intents, target=10):
    """Deterministic spherical k-means with short phrase labels and anchor tooltips."""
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
    short_labels(topics,mapping,usable)
    return mapping, topics


def load_profile(db):
    rows = db.execute('MATCH(p:Profile {id:"local"}) RETURN p.payload AS payload')
    return json.loads(rows[0]['payload']) if rows else None


def invalidate_profile(db):
    db.execute('MATCH(p:WikiPage {slug:"profile"}) SET p.payload=null')
    for label in ('Profile','Habit','Topic'):
        db.execute(f'MATCH(n:{label}) DETACH DELETE n')


def build_profile(db, timezone='Asia/Shanghai', now=None):
    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        raise ValueError('Unknown IANA timezone: ' + timezone) from None
    now = (now or datetime.now(tz)).astimezone(tz)
    chats = db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.created_at AS created_at,c.prompt AS prompt,c.turns AS turns,c.corrections AS corrections,c.patterns AS patterns,c.source AS source,c.platform AS platform,c.model AS model ORDER BY c.id')
    intents = db.execute('MATCH(t:TaskIntent) RETURN t.id AS id,t.label AS label,t.embedding AS embedding ORDER BY t.id')
    membership = db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN c.id AS cid,t.id AS tid ORDER BY t.id')
    mapping, topics = cluster_intents(intents)
    unclustered = [t for t in intents if t['id'] not in mapping]
    mapping.update({t['id']: 'topic-unclustered' for t in unclustered})
    assignment = {}
    for row in membership:
        if row['tid'] in mapping:
            assignment.setdefault(row['cid'], mapping[row['tid']])
    if unclustered or any(c['id'] not in assignment for c in chats):
        topics.append({'id':'topic-unclustered','label':'Unclustered','full_label':'Unclustered — no intent embedding','intent_count':len(unclustered)})
    topic_by_id = {t['id']:t for t in topics}
    heatmap = [[0]*24 for _ in range(7)]
    dates = [datetime.fromisoformat(c['created_at'].replace('Z','+00:00')).astimezone(tz) for c in chats]
    observed=sorted(d.strftime('%Y-%m') for d in dates if d<=now)
    monthly={}
    if observed:
        year,month=map(int,observed[0].split('-'))
        while f'{year}-{month:02}'<=observed[-1]:
            key=f'{year}-{month:02}'
            monthly[key]={'month':key,'count':0,'topics':{},'patterns':{},'partial':key==now.strftime('%Y-%m')}
            month+=1
            if month==13:year+=1;month=1
    members = {t['id']:[] for t in topics}
    for c, date in zip(chats, dates):
        tid = assignment.setdefault(c['id'], 'topic-unclustered')
        members[tid].append(c)
        heatmap[date.weekday()][date.hour] += 1
        if date>now or date.strftime('%Y-%m') not in monthly:continue
        month = monthly[date.strftime('%Y-%m')]
        month['count'] += 1
        month['topics'][tid] = month['topics'].get(tid,0)+1
        for pattern in c['patterns'] or []:
            month['patterns'][pattern] = month['patterns'].get(pattern,0)+1
    for tid, group in members.items():
        t=topic_by_id[tid]
        denominator=sum(max((c['turns'] or 0)-1,0) for c in group)
        corrections=sum(c['corrections'] or 0 for c in group)
        broken=sum((c['turns'] or 0)>=8 or (c['corrections'] or 0)>=3 for c in group)
        t.update(count=len(group), broken_count=broken, broken_share=broken/len(group) if group else 0, corrections=corrections, followups=denominator,
                 correction_rate=corrections/denominator if denominator else 0,
                 median_turns=median(c['turns'] or 0 for c in group) if group else 0)
    taxonomy_topics = topics[:]
    topics = [t for t in topics if t['count']]
    topics.sort(key=lambda t:(-t['broken_share'],-t['median_turns'],t['label']))
    followups={name:0 for name in ('correction','refinement','new-question','unknown')}
    for row in db.execute('MATCH(t:Turn) WHERE t.position>0 RETURN CASE WHEN t.followup_kind IS NULL AND t.is_correction=true THEN "correction" ELSE t.followup_kind END AS kind,count(t) AS n'):
        followups[row['kind'] if row['kind'] in followups else 'unknown'] += row['n']
    retry_count = db.execute('MATCH()-[:RETRIED_AS]->(c:Conversation) RETURN count(DISTINCT c.id) AS n')[0]['n']
    source_names={'claude-code':'Claude Code','codex':'Codex','antigravity':'agy'}
    platform_names={'claude':'Claude web','chatgpt':'ChatGPT web','gemini':'Gemini web'}
    sources=Counter(source_names.get(c['source'],platform_names.get(c['platform'] or 'claude',c['platform'])) for c in chats)
    models=Counter(c['model'] for c in chats if c['model'] and c['model'] not in ('unknown','<synthetic>'))
    n=len(chats)
    p={'schema_version':2,'timezone':timezone,'total':n,'sources':[{'label':k,'count':v} for k,v in sorted(sources.items())],'models':[{'label':k,'count':v} for k,v in sorted(models.items(),key=lambda pair:(-pair[1],pair[0]))],'heatmap':heatmap,
       'hours':[sum(day[h] for day in heatmap) for h in range(24)],
       'weekday':[sum(day) for day in heatmap], 'monthly':list(monthly.values()),'topics':topics,
       'median_prompt_chars':median(len(c['prompt'] or '') for c in chats) if n else 0,
       'one_shot_share':sum(c['turns']==1 for c in chats)/n if n else 0,
       'retry_share':retry_count/n if n else 0,'retry_chats':retry_count,'followups':followups}
    pattern_counts = Counter(tag for c in chats for tag in set(c['patterns'] or []))
    p['recurring_patterns'] = [{'name': tag, 'evidence_count': count} for tag, count in sorted(pattern_counts.items()) if count >= 3]
    retry_ids = {r['id'] for r in db.execute('MATCH()-[:RETRIED_AS]->(c:Conversation) RETURN DISTINCT c.id AS id')}
    habits = [
        ('median_first_prompt_characters', p['median_prompt_chars'], [c['id'] for c in chats]),
        ('one_shot_share', p['one_shot_share'], [c['id'] for c in chats if c['turns'] == 1]),
        ('retry_share', p['retry_share'], sorted(retry_ids)),
        ('followup_mix', json.dumps(followups), [c['id'] for c in chats if (c['turns'] or 0) > 1]),
    ]
    habits = [(name, value, sorted(set(ids))) for name, value, ids in habits if len(set(ids)) >= 3]
    p['habits'] = [{'name': name, 'evidence_count': len(ids)} for name, _, ids in habits]
    from .ontology import ensure_schema, materialize_lexical
    ensure_schema(db)
    db.begin()
    try:
        invalidate_profile(db)
        materialize_lexical(db)
        db.execute('CREATE(p:Profile {id:"local",timezone:$tz,payload:$payload,conversation_count:$n})',{'tz':timezone,'payload':json.dumps(p,ensure_ascii=False),'n':n})
        for t in taxonomy_topics:
            db.execute('CREATE(t:Topic) SET t += $props',{'props':t})
        for tid, topic in mapping.items():
            db.execute('MATCH(t:TaskIntent {id:$id}),(p:Topic {id:$topic}) CREATE(t)-[:IN_TOPIC]->(p)', {'id':tid,'topic':topic})
        for topic in topics:
            db.execute('MATCH(p:Profile {id:"local"}),(t:Topic {id:$id}) CREATE(p)-[:FOCUSES_ON {share:$share,correction_rate:$rate}]->(t)', {'id':topic['id'],'share':topic['count']/n if n else 0,'rate':topic['correction_rate']})
        for name,value,ids in habits:
            db.execute('MATCH(p:Profile {id:"local"}) CREATE(p)-[:HAS_HABIT]->(h:Habit {name:$name,value:$value,evidence_count:$evidence,denominator:$n}) WITH h UNWIND $ids AS id MATCH(c:Conversation {id:id}) CREATE(h)-[:EVIDENCED_BY]->(c)', {'name':name,'value':value,'evidence':len(ids),'n':n,'ids':ids})
        db.commit()
    except Exception:
        db.rollback()
        raise
    from .wiki import compile_wiki
    compile_wiki(db)
    return p


def profile_view(profile):
    """Presentation-only coordinates; stored values remain unrounded."""
    if profile is None or profile.get('schema_version') != 2:
        return None
    p = json.loads(json.dumps(profile))
    colors = ['#111315','#2c3138','#48505a','#66707c','#ff6b7f','#87909c','#a3abb5','#bcc3cc','#3a414a','#d2d7de','#e2e6ea']
    for i,t in enumerate(p['topics']):
        t['color']=colors[i%len(colors)]
    # Heatmap normalizes cells, not hourly totals.
    p['break_topics']=[t for t in p['topics'] if t['broken_count']>=3]
    p['peak_hour']=max(1,max(max(day) for day in p['heatmap']))
    p['peak_month']=max(1,max((m['count'] for m in p['monthly']),default=0))
    points=[f"{5+i*530/max(len(p['monthly'])-1,1):.2f},{140-m['count']*110/p['peak_month']:.2f}" for i,m in enumerate(p['monthly'])]
    partial=bool(p['monthly'] and p['monthly'][-1].get('partial'))
    p['sparkline']=' '.join(points[:-1] if partial else points)
    p['partial_sparkline']=' '.join(points[-2:]) if partial else ''
    p['correction_share']=p['followups']['correction']/max(sum(p['followups'].values()),1)
    return p
