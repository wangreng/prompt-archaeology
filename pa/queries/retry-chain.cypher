MATCH p = SHORTEST 1 (a:Conversation)-[:RETRIED_AS {intent_verified:true}]->{1,12}(b:Conversation)
WHERE ($task='' OR EXISTS { MATCH(a)-[:ABOUT]->(:TaskIntent {id:$task}) })
RETURN a.id AS start,b.id AS end,length(p) AS hops,
       [n IN nodes(p) | n.id] AS path
ORDER BY hops DESC,start,end
LIMIT 100
