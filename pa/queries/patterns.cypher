MATCH (c:Conversation)-[:USES_PATTERN]->(p:Pattern)
RETURN substring(c.created_at,0,7) AS month, p.id AS pattern, count(c) AS conversations
ORDER BY month, pattern
