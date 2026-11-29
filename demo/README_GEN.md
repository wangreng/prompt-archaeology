# Synthetic fixture provenance

Antigravity/Gemini (agy) authored the generator and original output in parallel for
this project. Codex copied that generator, reviewed it, and applied the repairs
below. No real conversation content was copied. Only Claude export field names
were inspected to match the input schema.

Run `python3 demo/gen.py` from the repository root. UUIDv5 identifiers and fixed UTC
timestamps make `demo/conversations.json` byte-for-byte reproducible.

The fixture contains 72 English conversations: nine recurring task families, eight
conversations each, spanning March 2024 through November 2026. It includes SQL
queries, regex construction, React refactoring, product specifications, professional
email, research summaries, service incidents, travel, and math worksheets.

Model labels are synthetic scenario metadata, including illustrative future labels.
They are not a release-history claim or model benchmark. Real exports inspected for
this project omit models. The generator adds explicit `model` properties to
conversations and assistant messages to exercise known-model behavior.

## Repairs made after validation

- Replaced personal names in greetings, signatures, and researcher citations with
  role labels, and replaced a fictional contact address with a placeholder. The original fixture's stated no-names policy was not met.
- Made the second and final SQL conversations controlled repeats of the first
  initial prompt, with the earlier conversation's corrected final answer returned
  in one turn. The second repeat is dated July 2024 with a different model label.
  The original examples changed the SQL problem substantially;
  retaining them while claiming high prompt similarity would be misleading.
- Kept all 72 stable conversation IDs and the original generator structure. The two
  repeats are explicit synthetic calibration cases, not measurements of any model.

Other task families deliberately mix prompting improvements, model changes, and
noisy iterations. The application's conservative rules may call these inconclusive;
that is expected. The generator's follow-up counts are authored corrections, whereas
`pa` labels follow-ups as correction, refinement, or new-question with the LLM;
these counts can differ.

The committed Relate store was generated with DeepSeek task extraction and local
MiniLM embeddings. The JSON can be regenerated without a key. Re-extracting with a
hosted model need not produce byte-identical task labels; the committed store fixes
the exact demo state. `--offline` provides coarse title groups without verified evolution chains.
