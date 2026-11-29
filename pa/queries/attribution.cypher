MATCH (:Conversation)-[e:EVOLVED_FROM]->(:Conversation)
RETURN e.verdict AS verdict, count(e) AS pairs
ORDER BY pairs DESC
