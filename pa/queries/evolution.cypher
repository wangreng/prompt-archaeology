MATCH (newer:Conversation)-[e:EVOLVED_FROM]->(older:Conversation), (newer)-[:ABOUT]->(task:TaskIntent)
WHERE $task = '' OR task.id = $task OR task.label = $task
RETURN task.label AS task, older.created_at AS earlier, newer.created_at AS later,
       older.model AS earlier_model, newer.model AS later_model,
       e.turns_delta AS turns_delta, e.correction_delta AS correction_delta,
       e.days_apart AS days_apart, e.verdict AS verdict
ORDER BY task, earlier
