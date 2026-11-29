MATCH (newer:Conversation)-[e:EVOLVED_FROM]->(older:Conversation), (newer)-[:ABOUT]->(task:TaskIntent), (older)-[:ABOUT]->(task)
WHERE coalesce(e.verdict_version,0)=2 AND coalesce(e.intent_verified,false)=true AND coalesce(task.verified,false)=true
RETURN e.verdict AS verdict, count(e) AS pairs
ORDER BY pairs DESC
