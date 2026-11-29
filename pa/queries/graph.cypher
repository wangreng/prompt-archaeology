MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task})
RETURN 'conversation' AS kind,c.id AS id,'' AS source,'' AS target,c.created_at AS label,c.turns AS value,CASE WHEN c.model='unknown' THEN coalesce(c.model_era,'unknown era')+' (inferred)' ELSE c.model END AS detail
UNION ALL
MATCH (a:Conversation)-[e:RETRIED_AS]->(b:Conversation), (a)-[:ABOUT]->(t:TaskIntent {id:$task}), (b)-[:ABOUT]->(t)
WHERE e.schema_version=3 AND e.intent_verified=true AND t.verified=true
RETURN 'retry' AS kind,'' AS id,a.id AS source,b.id AS target,e.friction_signal AS label,e.gap_minutes AS value,'' AS detail
UNION ALL
MATCH (a:Conversation)-[e:REVISITED_AS]->(b:Conversation), (a)-[:ABOUT]->(t:TaskIntent {id:$task}), (b)-[:ABOUT]->(t)
WHERE e.schema_version=3 AND e.intent_verified=true AND t.verified=true
RETURN 'revisit' AS kind,'' AS id,a.id AS source,b.id AS target,e.friction_signal AS label,e.gap_minutes AS value,'' AS detail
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
UNION ALL
MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task}), (c)-[:DURING_ERA]->(e:ModelEra)
RETURN DISTINCT 'era' AS kind,e.id AS id,'' AS source,'' AS target,e.label AS label,0 AS value,'inferred' AS detail
UNION ALL
MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task}), (c)-[:DURING_ERA]->(e:ModelEra)
RETURN 'during_era' AS kind,'' AS id,c.id AS source,e.id AS target,'DURING_ERA (inferred)' AS label,0 AS value,'' AS detail
