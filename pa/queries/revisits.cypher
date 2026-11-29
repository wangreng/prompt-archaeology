MATCH (intent:TaskIntent)<-[:ABOUT]-(earlier:Conversation)-[r:REVISITED_AS]->(later:Conversation)-[:ABOUT]->(intent)
WHERE intent.verified=true AND r.intent_verified=true AND r.schema_version=3
  AND r.inferred_era_from<>r.inferred_era_to AND ($task='' OR intent.id=$task OR intent.label=$task)
OPTIONAL MATCH (earlier)-[:DURING_ERA]->(from_era:ModelEra)
OPTIONAL MATCH (later)-[:DURING_ERA]->(to_era:ModelEra)
RETURN intent.id AS task_id,intent.label AS task,earlier.id AS earlier_id,later.id AS later_id,
       earlier.created_at AS earlier,later.created_at AS later,
       earlier.turns AS earlier_turns,later.turns AS later_turns,
       earlier.corrections AS earlier_corrections,later.corrections AS later_corrections,
       r.gap_minutes AS gap_minutes,r.turns_delta AS turns_delta,r.corrections_delta AS corrections_delta,
       coalesce(from_era.label,r.inferred_era_from) AS inferred_era_from,
       coalesce(to_era.label,r.inferred_era_to) AS inferred_era_to,r.eras_inferred AS eras_inferred,
       r.model_signal AS model_signal,r.friction_signal AS signal
ORDER BY turns_delta,corrections_delta,earlier
