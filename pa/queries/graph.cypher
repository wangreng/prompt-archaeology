MATCH(c:Conversation) WHERE c.id IN $ids
RETURN 'conversation' AS kind,c.id AS id,'' AS source,'' AS target,c.created_at AS label,c.turns AS value,CASE WHEN c.model='unknown' THEN coalesce(c.model_era,'unknown era')+' (inferred)' ELSE c.model END AS detail,coalesce(c.community_id,'unassigned') AS community,{} AS properties
UNION ALL
MATCH(a:Conversation)-[e:RETRIED_AS|REVISITED_AS]->(b:Conversation)
WHERE a.id IN $ids AND b.id IN $ids AND e.schema_version=3 AND (e.intent_verified=true OR e.source="local-agents")
RETURN CASE type(e) WHEN 'RETRIED_AS' THEN 'retry' ELSE 'revisit' END AS kind,'' AS id,a.id AS source,b.id AS target,coalesce(e.friction_signal,'Initial-prompt similarity (heuristic)') AS label,e.gap_minutes AS value,'' AS detail,'' AS community,properties(e) AS properties
UNION ALL
MATCH(a:Conversation)-[:CONTAINS]->(x:Turn)-[s:SIMILAR_TO]->(y:Turn)<-[:CONTAINS]-(b:Conversation)
WHERE a.id IN $ids AND b.id IN $ids AND x.position=0 AND y.position=0
RETURN 'similarity' AS kind,'' AS id,a.id AS source,b.id AS target,'SIMILAR_TO' AS label,s.score AS value,'' AS detail,'' AS community,properties(s) AS properties
UNION ALL
MATCH(c:Conversation)-[:USES_PATTERN]->(p:Pattern) WHERE c.id IN $ids
RETURN DISTINCT 'pattern' AS kind,p.id AS id,'' AS source,'' AS target,p.id AS label,0 AS value,'' AS detail,'' AS community,{} AS properties
UNION ALL
MATCH(c:Conversation)-[:USES_PATTERN]->(p:Pattern) WHERE c.id IN $ids
RETURN 'uses_pattern' AS kind,'' AS id,c.id AS source,p.id AS target,'USES_PATTERN' AS label,0 AS value,'' AS detail,'' AS community,{} AS properties
UNION ALL
MATCH(c:Conversation)-[:DURING_ERA]->(e:ModelEra) WHERE c.id IN $ids
RETURN DISTINCT 'era' AS kind,e.id AS id,'' AS source,'' AS target,e.label AS label,0 AS value,'inferred' AS detail,'' AS community,{} AS properties
UNION ALL
MATCH(c:Conversation)-[:DURING_ERA]->(e:ModelEra) WHERE c.id IN $ids
RETURN 'during_era' AS kind,'' AS id,c.id AS source,e.id AS target,'DURING_ERA (inferred)' AS label,0 AS value,'' AS detail,'' AS community,{} AS properties
