MATCH (newer:Conversation)-[e:EVOLVED_FROM]->(:Conversation), (newer)-[:ABOUT]->(task:TaskIntent)
WHERE coalesce(e.intent_verified,false)=true AND coalesce(task.verified,false)=true
RETURN e.verdict AS verdict, count(e) AS pairs
ORDER BY pairs DESC
