CREATE VECTOR INDEX `conversation_embeddings` FOR (n:`Conversation`) ON (n.`embedding`) OPTIONS {indexConfig: {`vector.default_search_expansion_factor`: 3.0,`vector.dimensions`: 384,`vector.hnsw.ef_construction`: 100,`vector.hnsw.m`: 16,`vector.quantization.type`: 'BINARY',`vector.similarity_function`: 'COSINE'}};
CREATE RANGE INDEX `conversation_id` FOR (n:`Conversation`) ON (n.`id`);
CREATE RANGE INDEX `model_id` FOR (n:`Model`) ON (n.`id`);
CREATE RANGE INDEX `pattern_id` FOR (n:`Pattern`) ON (n.`id`);
CREATE RANGE INDEX `taskintent_id` FOR (n:`TaskIntent`) ON (n.`id`);
CREATE VECTOR INDEX `turn_embeddings` FOR (n:`Turn`) ON (n.`embedding`) OPTIONS {indexConfig: {`vector.default_search_expansion_factor`: 3.0,`vector.dimensions`: 384,`vector.hnsw.ef_construction`: 100,`vector.hnsw.m`: 16,`vector.quantization.type`: 'BINARY',`vector.similarity_function`: 'COSINE'}};
CREATE RANGE INDEX `turn_id` FOR (n:`Turn`) ON (n.`id`);
