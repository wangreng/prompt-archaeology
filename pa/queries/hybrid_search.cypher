CALL () {
  MATCH (t:SearchTurn)
  SEARCH t IN (VECTOR INDEX user_turn_embeddings FOR $vector LIMIT $candidates) SCORE AS score
  WITH t,score ORDER BY score DESC,t.id
  WITH collect({t:t,s:score}) AS hits
  UNWIND range(0,size(hits)-1) AS i
  WITH hits[i].t AS t,hits[i].s AS raw_score,i WHERE t IS NOT NULL
  RETURN t,'vector' AS channel,i+1 AS rank,raw_score
  UNION ALL
  MATCH (t:SearchTurn)
  SEARCH t IN (FULLTEXT INDEX user_turn_text FOR $text LIMIT $candidates) SCORE AS score
  WITH t,score ORDER BY score DESC,t.id
  WITH collect({t:t,s:score}) AS hits
  UNWIND range(0,size(hits)-1) AS i
  WITH hits[i].t AS t,hits[i].s AS raw_score,i WHERE t IS NOT NULL
  RETURN t,'fulltext' AS channel,i+1 AS rank,raw_score
}
WITH t,sum(1.0/(60+rank)) AS score,
     min(CASE channel WHEN 'vector' THEN rank END) AS vector_rank,
     max(CASE channel WHEN 'vector' THEN raw_score END) AS vector_score,
     min(CASE channel WHEN 'fulltext' THEN rank END) AS fulltext_rank
MATCH(c:Conversation)-[:CONTAINS]->(t)
WITH DISTINCT c,t,score,vector_rank,vector_score,fulltext_rank
ORDER BY score DESC,t.id
WITH c,head(collect({text:substring(t.text,0,500),turn_id:t.id,score:score,vector_rank:vector_rank,vector_score:vector_score,fulltext_rank:fulltext_rank})) AS hit
ORDER BY hit.score DESC,c.id LIMIT $limit
OPTIONAL MATCH(c)-[:ABOUT]->(task:TaskIntent)
WITH c,hit,collect(DISTINCT {id:task.id,label:task.label}) AS tasks
OPTIONAL MATCH(c)-[r:RETRIED_AS|REVISITED_AS]-(other:Conversation)
RETURN c.id AS id,c.title AS title,c.created_at AS created_at,
       c.turns AS turns,c.corrections AS corrections,
       hit.text AS excerpt,hit.turn_id AS turn_id,hit.score AS score,
       hit.vector_rank AS vector_rank,hit.vector_score AS vector_score,hit.fulltext_rank AS fulltext_rank,
       tasks,collect(DISTINCT {id:other.id,relation:type(r),verified:r.intent_verified}) AS neighbors
ORDER BY score DESC,id
