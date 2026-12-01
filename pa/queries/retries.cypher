MATCH (intent:TaskIntent)<-[:ABOUT]-(earlier:Conversation)-[r:RETRIED_AS]->(later:Conversation)-[:ABOUT]->(intent)
WHERE intent.verified=true AND r.intent_verified=true AND r.schema_version=3 AND (r.broke_before=true OR (r.sessions_overlap=true AND r.whole_session_friction=true))
  AND ($task='' OR intent.id=$task OR intent.label=$task)
RETURN intent.id AS task_id,intent.label AS task,earlier.id AS earlier_id,later.id AS later_id,
       earlier.created_at AS earlier,later.created_at AS later,
       earlier.turns AS earlier_turns,later.turns AS later_turns,
       earlier.corrections AS earlier_corrections,later.corrections AS later_corrections,
       coalesce(r.sessions_overlap,false) AS sessions_overlap,r.gap_minutes AS gap_minutes,r.gap_basis AS gap_basis,r.prompt_similarity AS prompt_similarity,
       r.turns_delta AS turns_delta,r.corrections_delta AS corrections_delta,r.friction_signal AS signal
ORDER BY turns_delta,corrections_delta,earlier
