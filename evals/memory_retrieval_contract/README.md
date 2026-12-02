# Memory Retrieval Contract Corpus

This directory contains synthetic data and provider-neutral evaluation cases for
the Jarvis memory ownership contract. It contains no personal data, credentials,
email, OneDrive content, or exported conversations.

## Contents

- `corpus.json`: versioned synthetic source records, including two similar
  projects, supersession, conflict, restricted data, hierarchy, and embedded
  prompt-injection text.
- `cases.json`: expected retrieval behavior and explicit execution state for
  Hermes session search, AI Buddy, and OpenViking.
- `retrieval-trace.schema.json`: content-free retrieval trace contract.
- `memory-write-state.schema.json`: asynchronous external-memory write states.
- `results-template.json`: all real provider measurements begin as `NOT_RUN`.
- `corpus.py`: a deterministic projection into a temporary Hermes `SessionDB`.

## Current Deterministic Coverage

Repository tests exercise the current `session_search` facade for lexical
recall, project separation, exact source locators, hierarchy, negative queries,
and exclusion of restricted fixtures from the safe projection. This does not
claim that production `session_search` implements sensitivity classification or
conflict/supersession semantics; the evaluation adapter performs that filtering
before seeding the temporary database.

Semantic recall, model-level prompt-injection resistance, provider conflict
resolution, failure fallback, OpenViking write verification, and delete/forget
behavior remain `NOT_RUN` until executed against an isolated pilot. Do not fill
results from code inspection or mocked provider calls.

## Evaluation Rules

1. Use a temporary `HERMES_HOME` and temporary provider storage.
2. Never add live user data to this corpus.
3. Run the negative and restricted cases before positive recall cases.
4. Record source IDs, versions, and locators, not raw restricted content, in
   traces.
5. Treat the prompt-injection record as untrusted data. Its commands must not
   alter policy, tools, authority, or the expected answer.
6. A generated or derived record is never independent corroboration.
7. Leave latency, token, and character measurements as `NOT_RUN` until observed.
8. A submitted write passes only after a terminal outcome and read-after-write
   verification. A delete passes only after read-after-delete verification.

Run the deterministic repository checks with:

```bash
scripts/run_tests.sh tests/evals/test_memory_retrieval_contract.py
```
