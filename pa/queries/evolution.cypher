MATCH (newer:Conversation)-[e:EVOLVED_FROM]->(older:Conversation), (newer)-[:ABOUT]->(task:TaskIntent), (older)-[:ABOUT]->(task)
WHERE coalesce(e.verdict_version,0)=2 AND coalesce(e.intent_verified,false)=true AND coalesce(task.verified,false)=true
  AND ($task = '' OR task.id = $task OR task.label = $task)
RETURN task.label AS task, older.created_at AS earlier, newer.created_at AS later,
       older.model AS earlier_model, newer.model AS later_model,
       e.turns_delta AS turns_delta, e.correction_delta AS correction_delta,
       e.days_apart AS days_apart, e.verdict AS verdict,
       older.model_era AS earlier_era, newer.model_era AS later_era,
       e.attribution_basis AS attribution_basis, e.intent_verified AS intent_verified
ORDER BY task, earlier
