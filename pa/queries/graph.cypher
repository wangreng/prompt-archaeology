MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task})
RETURN 'conversation' AS kind,c.id AS id,'' AS source,'' AS target,c.created_at AS label,c.turns AS value,c.model AS detail
UNION ALL
MATCH (a:Conversation)-[e:EVOLVED_FROM]->(b:Conversation), (a)-[:ABOUT]->(t:TaskIntent {id:$task}), (b)-[:ABOUT]->(t)
WHERE coalesce(e.verdict_version,0)=2 AND coalesce(e.intent_verified,false)=true AND coalesce(t.verified,false)=true
RETURN 'evolution' AS kind,'' AS id,a.id AS source,b.id AS target,e.verdict AS label,e.days_apart AS value,'' AS detail
UNION ALL
MATCH (a:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task}), (b:Conversation)-[:ABOUT]->(t), (a)-[:CONTAINS]->(x:Turn)-[s:SIMILAR_TO]->(y:Turn)<-[:CONTAINS]-(b)
WHERE x.position=0 AND y.position=0
RETURN 'similarity' AS kind,'' AS id,a.id AS source,b.id AS target,'SIMILAR_TO' AS label,s.score AS value,'' AS detail
UNION ALL
MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task}), (c)-[:USES_PATTERN]->(p:Pattern)
RETURN DISTINCT 'pattern' AS kind,p.id AS id,'' AS source,'' AS target,p.id AS label,0 AS value,'' AS detail
UNION ALL
MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task}), (c)-[:USES_PATTERN]->(p:Pattern)
RETURN 'uses_pattern' AS kind,'' AS id,c.id AS source,p.id AS target,'USES_PATTERN' AS label,0 AS value,'' AS detail
