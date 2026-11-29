MATCH (p:Profile)-[:HAS_HABIT]->(h:Habit)
RETURN p.timezone AS timezone,p.conversation_count AS conversations,
       h.name AS habit,h.value AS value,h.evidence_count AS evidence_count
ORDER BY habit
