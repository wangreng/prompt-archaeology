MATCH (intent:TaskIntent)<-[:ABOUT]-(earlier:Conversation)-[r:RETRIED_AS]->(later:Conversation)-[:ABOUT]->(intent),
      (earlier)-[:CONTAINS]->(turn:Turn)
WHERE intent.verified=true AND r.intent_verified=true AND r.schema_version=3 AND turn.is_correction=true
  AND ($task='' OR intent.id=$task OR intent.label=$task)
RETURN turn.text AS correction_phrase,coalesce(r.sessions_overlap,false) AS sessions_overlap,count(DISTINCT earlier.id) AS earlier_started_chats,
       avg(r.turns_delta) AS mean_turns_delta,avg(r.corrections_delta) AS mean_corrections_delta
ORDER BY earlier_started_chats DESC,correction_phrase
