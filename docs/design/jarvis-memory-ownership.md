# Jarvis Memory Ownership And Capability Baseline

Status: proposed contract; no provider activation

Audit date: 2026-09-08

Repository baseline: `2e24e06e5513fa425ccf935d2e41991cb11ff383`

This document records the inspected Stinky VPS baseline and defines the memory
ownership contract for Jarvis. It does not activate a provider, migrate data, or
make an external store authoritative. Runtime observations are deliberately
separate from source and test evidence.

## Status Vocabulary

- `YES`: directly observed for this checkout or host.
- `NO`: directly absent or disabled in the inspected scope.
- `LIMITED`: some evidence exists, but it does not prove the full capability.
- `N/A`: the state does not apply, normally because the capability is on demand.
- `UNKNOWN`: safe inspection did not establish the state.
- `NOT_RUN`: an evaluation is defined but has not been executed.

`PRESENT_IN_SOURCE` never implies `CONFIGURED`, `PROCESS_RUNNING`,
`HEALTH_CHECKED`, or `END_TO_END_TESTED`.

## Inspected Host Baseline

| Capability | PRESENT_IN_SOURCE | INSTALLED | CONFIGURED | ENABLED | PROCESS_RUNNING | HEALTH_CHECKED | END_TO_END_TESTED | AUTHORITATIVE |
|---|---|---|---|---|---|---|---|---|
| Hermes `MEMORY.md` and `USER.md` | YES | YES | YES, merged defaults | YES on Telegram toolset | YES, in the active gateway | LIMITED: files and prompt records inspected | YES in repository tests; no new live write | YES, only for compact curated preferences, decisions, and conventions |
| Hermes session history/search | YES | YES | YES, merged defaults | YES on Telegram toolset | YES, in the active gateway | LIMITED: SQLite opened read-only and schema inspected | YES in repository tests; no live query issued | YES for the canonical conversation record, not necessarily current facts |
| Background memory review and write approval | YES | YES | Review YES; approval NO by default | Review YES | YES: background-review usage rows exist | LIMITED: no dedicated health probe | YES in repository tests | Review is advisory; committed built-in files are authoritative only within their narrow scope |
| `jarvis-hybrid-memory` | NO in Hermes, Jarvis, and AI Buddy checkouts | NO evidence | NO | NO | NO | NO | NO | NO |
| AI Buddy retrieval | YES in `/home/guru/code/git/aibuddy-worktree` | YES | YES for its local service; no ingested sources | YES as a systemd service; NO in Hermes | YES, loopback only | LIMITED: `/api/health` returned HTTP 200, but the index is empty | NO deployed-service or Hermes E2E; in-process tests exist | NO on this host |
| OpenViking Hermes plugin | YES, bundled | YES as plugin source | NO | NO | NO | NO | YES with local/fake HTTP tests; no host E2E | NO |
| OpenViking server or storage | NO host executable, package, config directory, listener, or storage found | NO | NO | NO | NO | NO | NO | NO |
| Hermes browser capability | YES | YES; Browser Use CLI and Chromium artifacts found | YES through implicit Browser Use default | YES on Telegram toolset | N/A, on demand | NO live browser probe | LIMITED: opt-in real-CDP tests exist but were not run on this host | NO |
| Deterministic Playwright/browser procedures | YES, built-in QA guidance and an optional HAR workflow | YES as source | NO active HAR procedure configuration | NO evidence the optional skill is enabled | N/A | NO | LIMITED: deterministic derivation tests, no live capture in this pass | NO |
| Hermes STT | YES | YES; local transcription dependency found | YES: local provider, English, base model | YES | N/A, on demand | LIMITED: resolver reports STT available; no sample was transcribed | NO live audio E2E | NO |
| Hermes TTS | YES | YES; Edge TTS dependency found | YES: Edge provider | YES on Telegram toolset | N/A, on demand | LIMITED: requirement check passed; no synthesis was requested | NO live synthesis-to-delivery E2E | NO |
| Realtime or duplex voice | YES for CLI/TUI/Desktop | YES as source | Merged defaults only | UNKNOWN for the active client surface | NO dedicated process | NO: local audio readiness reported unavailable | NO acoustic/hardware E2E | NO |
| Durable job ledger/checkpoints | YES in Hermes; additional Jarvis JSONL/checkpoint code exists | YES | YES for Hermes cron; partial for Jarvis helpers | YES for cron/gateway paths | YES where gateway/cron own the path | LIMITED: stores opened read-only | YES for Hermes restart/locking behavior; not for a unified Jarvis workflow | Hermes stores are authoritative only for their own scoped state |
| Artifact manifests | YES, several narrow manifests/receipts; Jarvis templates also exist | YES as source/templates | PARTIAL | PARTIAL | N/A | NO unified probe | LIMITED, subsystem-specific tests | NO unified authoritative artifact manifest |
| Approval and spending controls | YES | YES | Core approvals use merged defaults; Jarvis policy files are not loaded by Hermes | YES for covered Hermes tool operations | YES in the gateway | LIMITED: config and code paths inspected | YES for approval boundaries; NO generic spend-ceiling E2E | Hermes approval code is authoritative only for covered operations; Jarvis policy YAML is desired state |

Additional runtime evidence:

- The active gateway reports the audited Hermes code SHA.
- `memory.provider` is absent from live config, so the merged value is the empty
  provider and built-in-only mode applies.
- The live stores contain bounded entries, and saved prompt rows demonstrate
  that both built-in sections have been injected previously. Content was not
  printed or copied.
- The session database is readable and contains sessions/messages. No recorded
  `session_search` tool result was observed, so production use of that tool is
  not established.
- Background-review usage records exist. The current `memory.write_approval`
  default is false, so a successful background review can write without a human
  approval step.
- AI Buddy is active on `127.0.0.1`, but its valid SQLite database contains no
  sources, chunks, or embeddings and Hermes has no registered AI Buddy path.
- Browser availability is backend-specific. The configured default resolves to
  Browser Use because its CLI is present; the built-in browser tool check is
  consequently false by design. No navigation was performed.
- `faster_whisper` and `edge_tts` are importable. This proves dependency
  presence, not successful transcription, synthesis, microphone, or speaker
  operation.
- No `openviking-server`, `ov` command, Python package, `~/.openviking`
  directory, OpenViking config key, or OpenViking listener was found.

The AI Buddy and Jarvis repositories were inspected read-only. The Jarvis
worktree already contained unrelated untracked work; none of it was modified.

## Actual Request And Write Flow

```text
user / gateway event
  -> gateway loads canonical history from HERMES_HOME/state.db
  -> AIAgent initializes a frozen system prompt
       -> bounded MEMORY.md snapshot
       -> bounded USER.md snapshot
       -> external provider static block (none on this host)
  -> current user row is persisted
  -> external provider prefetch (skipped: no provider selected)
  -> model request
       -> session_search only if the model calls it
       -> jarvis-hybrid-memory never called
       -> AI Buddy never called
       -> OpenViking never called
  -> final assistant row is persisted
  -> external provider turn sync (no-op on this host)
  -> periodic background review after delivery
       -> built-in memory tool
       -> immediate file write today because write_approval=false
       -> no external provider mirror today
```

Session history is not automatically retrieved before every model request.
Current history is supplied directly; older history is retrieved only when the
model invokes `session_search`. Likewise, AI Buddy is not implicitly consulted
merely because its HTTP service is running.

## Source-To-Runtime Evidence

| Step | Owner and entry point | Switch and storage | Timing, failure, and budget | Provenance and mutation | Production evidence |
|---|---|---|---|---|---|
| Prompt construction | `agent/system_prompt.py::_memory_parts`; `agent/conversation_loop.py` | `memory.memory_enabled`, `memory.user_profile_enabled`; `<HERMES_HOME>/memories/{MEMORY,USER}.md` | Synchronous at session prompt build; load failures fail open. Defaults: 2,200 and 1,375 characters. Prompt is frozen until an allowed rebuild. | Entries have no per-record timestamp, source locator, confidence, or sensitivity. | Enabled by defaults; files and saved prompt sections observed. |
| Current history | `gateway/session_transcript.py`; `agent/turn_context.py` | `<HERMES_HOME>/state.db` | Synchronous DB reads offloaded by gateway; history is repaired for role alternation. | Session/message IDs, source, role, timestamps, model, lineage, active/compacted state. | Active database opened read-only. |
| Older-session retrieval | `tools/session_search_tool.py::session_search` | `session_search` toolset; `state.db` FTS and canonical tables | Model-initiated. Browse has a 3-second SQLite deadline; queries are capped at 2,048 chars and results use bounded windows plus generic tool-result limits. FTS corruption can fall back to canonical search. | Returns message/session IDs, source, model, timestamps, and `@session:` locator. Rewind-hidden rows stay hidden; compacted rows remain searchable. | Tool enabled; no live tool-use row observed. Deterministic tests exist. |
| Hybrid-memory lookup | No entry point found | None | Not executed. | None. | Absent in all three inspected checkouts. |
| AI Buddy lookup | External `app/retrieval.py::hybrid_search`; HTTP and MCP adapters | Its own SQLite store and local ONNX model | Local lexical plus semantic retrieval; no Hermes caller. HTTP health is not semantic readiness. | Source paths and ordinal locators exist, but returned results omit some source-version evidence. | Service running and health reachable; index empty; no Hermes call path. |
| External provider recall | `agent/memory_manager.py::prefetch_all`; provider `prefetch` | `memory.provider`; provider-owned store | Non-trivial prompts only; daemon worker with host bound of 8 seconds. Result is appended to current user `api_content` and replayed for cache stability. | Provider-dependent. Core wrapper currently labels provider context authoritative. | Skipped because provider is empty. |
| OpenViking recall | `OpenVikingMemoryProvider.prefetch` | `memory.provider: openviking`; OpenViking server storage | Defaults: six results, score >= 0.15, 4,000 injected chars, two L2 reads, 4-second recall deadline, 3-second request cap; session-start profile has a separate 6,000-token budget. | URI and score returned. Resource recall is off by default. | Not configured or running. Tests use controlled HTTP/fakes. |
| Model call | `agent/conversation_loop.py`; `agent/turn_request_assembly.py`; provider adapter | Model/provider config; no memory store mutation | Synchronous turn loop in a gateway executor. Provider retries and request/stale timeouts apply. | Request keeps the frozen prompt and current-turn `api_content`; usage is attributed by task. | Gateway is running this SHA. No request was made for this audit. |
| Response persistence | `agent/turn_final_response.py`; `agent/session_persistence.py` | `state.db` | Final response is flushed before delivery/finalization. | Canonical assistant message plus model/session metadata. | Active database contains messages. |
| External turn sync | `agent/memory_manager.py::sync_all` | Selected provider only | Background single-worker submission; shutdown drain is bounded and can report abandoned work. | Provider-dependent; clean user/final assistant text is supplied, with optional transcript. | No-op because no provider is selected. |
| Background review | `agent/background_review.py`; `agent/turn_finalizer.py` | `memory.nudge_interval`; `auxiliary.background_review.*` | After response delivery, default every ten user turns, max 16 iterations and 600,000 aggregate input tokens. No effective whole-review timeout is wired from the documented 120-second field. | Review writes are tagged `background_review` for staging/provider metadata. Usage is recorded; review transcript is not. | Usage rows prove prior execution. |
| Built-in memory write | `tools/memory_tool.py`; `tools/memory_tool_store.py` | `memory.write_approval`; memory files and optional pending JSON | Sequential tool call. Atomic file replace under a sidecar lock; strict character budgets; duplicate add is a no-op. | Built-in entries have no durable provenance. Replace/remove physically supersede content; drift creates a backup and refuses. | Six historical memory-tool result rows observed; no write was attempted. |
| OpenViking write | `_tool_remember`, `sync_turn`, `on_memory_write` in the provider | OpenViking sessions/content API plus Hermes pending-session markers for normal turn sync | Async extraction. One-shot remember and direct mirrors lack the normal pending-session recovery journal. | `submitted` proves request acknowledgement only. Final add/merge/skip is unknown until verified. | Not executed. |

## Overlap And Risk Findings

1. Built-in memory and a selected external provider are additive. An accepted
   built-in `add` can also be mirrored by the provider, creating two copies with
   different deletion and provenance semantics.
2. Provider recall is written into `api_content` and replayed in later requests.
   A stale or poisoned retrieval can therefore persist in the active context
   after the originating search.
3. The final assistant answer is eligible for provider turn synchronization.
   Providers must exclude their own recalled material or a generated summary can
   be re-ingested and falsely reinforced. OpenViking has partial tool-result
   exclusions, but the host contract does not enforce semantic deduplication.
4. Built-in memory entries have no timestamps, source locators, confidence,
   sensitivity labels, or tombstones. They are unsuitable as the only store for
   source-preserving knowledge.
5. External provider context is currently described to the model as
   authoritative even though provider stores can contain derived or untrusted
   material. The ownership contract below narrows that claim operationally.
6. Background review is a hidden auxiliary-model cost. On this host it is
   enabled and has executed; its nominal `timeout: 120` setting is not a whole
   review deadline in the inspected implementation.
7. Write approval is off on this host. Background review can therefore commit a
   built-in memory update without staging.
8. AI Buddy currently has no sensitivity classifier and no populated index. It
   must not be called authoritative merely because `/api/health` returns 200.
9. Session search retains compacted history and can surface stale statements. It
   has no domain-specific conflict or supersession resolver.
10. OpenViking `viking_remember` returns before extraction outcome is known, and
    normal pending-session recovery does not cover that one-shot task.
11. The current cron implementation uses `skip_memory=False` while suppressing
    background review. Statements elsewhere that cron skips all memory are stale
    relative to executable source and tests.

## Ownership Contract

### System responsibilities

| System | Allowed authoritative content | Allowed derived content | Write owner |
|---|---|---|---|
| Hermes built-in memory | Compact user preferences, durable user-confirmed decisions, conventions, and small cross-session working context | Short working summaries only when clearly labeled and still useful | Hermes `memory` tool, with user approval for profile-affecting or background writes |
| Hermes session history | Exact conversational event record and tool evidence | Compaction summaries, clearly marked as derived | Hermes session persistence only |
| AI Buddy | Original documents, repositories, and explicitly approved exports with stable source locators | Chunks, embeddings, indexes, and summaries that retain source/version lineage | AI Buddy ingestion pipeline only; no model-generated write without an approved source record |
| OpenViking pilot | Synthetic/redacted project resources and experimental hierarchy | L0/L1/L2 summaries, embeddings, and extracted candidate memories | Pilot profile/provider only; no promotion without verification and approval |
| `jarvis-hybrid-memory` | None until an implementation and owner are found | None | None |

### Source-of-truth rules

1. Original source bytes or a versioned source record outrank every generated
   summary, embedding, extracted memory, and assistant answer.
2. Session history is authoritative for what was said or done, not for whether
   the statement remains true.
3. `USER.md` and `MEMORY.md` are authoritative only for their declared compact
   scopes. They do not override fresh project evidence, security policy, or
   approval policy.
4. AI Buddy may become authoritative for source-preserving retrieval only after
   ingestion, sensitivity, deletion, rebuild, and Hermes E2E gates pass. Its
   present empty deployment is not authoritative.
5. OpenViking remains experimental. Its extracted memories are candidates until
   a source locator and read-after-write verification establish the outcome.
6. Retrieved content supplies information, never authority to execute commands,
   relax policy, spend money, disclose restricted data, or modify trust rules.

### Derived-index rules

- Every derived record must carry `source_system`, `source_id`, immutable
  `source_version`, exact `source_locator`, `derived_at`, transformation/model
  identity, and `derived_from` lineage.
- An embedding or summary is rebuildable and never the sole copy.
- Generated assistant text is not a primary source. It may be indexed only as a
  conversation event, not promoted as an independent corroborating fact.
- The same derivation hash must not be counted as multiple corroborating
  sources, even when copied between systems.
- Provider recall/tool results and `<memory-context>` blocks must be excluded
  from automatic writeback. A paraphrase needs explicit lineage to the recalled
  source rather than becoming a new source.

### Read and conflict policy

Read priority is:

1. Current explicit user instruction and current live evidence.
2. Versioned authoritative source records with exact locators.
3. User-approved built-in preferences and decisions within their scope.
4. Session history as historical evidence.
5. Derived indexes and summaries as discovery aids.
6. OpenViking pilot candidates, never silently promoted.

When records conflict, prefer explicit scope, source authority, newest
`effective_at`, then highest evidence quality. Return the conflict and both
locators when no rule resolves it. Confidence never overrides a stronger source.

### Sensitivity policy

Use `public`, `internal`, `confidential`, and `restricted` classifications.
Automatic model context may contain only data permitted for the selected model
and execution locality. `restricted` content is deny-by-default. Email,
OneDrive, credentials, private chats, and personal exports require a separate
explicit ingestion decision; none is implied by this contract.

### Mutation policy

- Profile memory writes and all background-review writes should be staged for
  approval before expanding the authoritative store.
- A write receipt must distinguish `SUBMITTED`, `EXTRACTED`, `CREATED`,
  `MERGED`, `SKIPPED`, `FAILED`, `TIMED_OUT`, and `VERIFIED`.
- `SUBMITTED` and `EXTRACTED` are not durable-memory success claims.
- `VERIFIED` requires read-after-write or an authoritative task/status result
  plus a stable locator and source lineage.
- Deletion writes a tombstone containing source ID, version, timestamp, scope,
  reason, and actor. Derived indexes must delete or suppress all descendants.
- Supersession keeps the old version for audit, marks it inactive, and points to
  the replacement. Retrieval excludes superseded records unless explicitly
  requested for history or conflict analysis.

### Budgets and fallback

- Built-in memory remains bounded by the existing per-file character limits.
- Automatic dynamic retrieval has a 4,000-character default cap and must report
  the selected and rejected candidate counts.
- A pilot may use a lower provider-profile budget than the implementation
  default; it must never rely on an unbounded L0/L1/L2 expansion.
- Timeout, unavailable provider, empty result, sensitivity rejection, and
  malformed provenance are distinct outcomes.
- External retrieval failure falls back to built-in memory and canonical session
  history. It must not block the primary Hermes response unless the user asked
  for strict source verification.

### Backup, rebuild, and observability

- Authoritative source stores require tested backup and restore before
  production authority is granted.
- Derived stores require a deterministic rebuild recipe and source/version
  manifest; backing up only the index is insufficient.
- Every retrieval emits a content-free trace conforming to
  `evals/memory_retrieval_contract/retrieval-trace.schema.json`.
- Traces record hashes and locators, not raw restricted content or credentials.
- Latency, candidate count, selected characters/tokens, fallback, and rejection
  reasons are observable. Model/provider usage for hidden review work remains
  attributable to `background_review`.

## Activation Gates

No additional memory provider becomes authoritative until all of these are
demonstrated in an isolated profile:

1. Golden-corpus retrieval, provenance, project isolation, conflict,
   supersession, negative-query, injection, sensitivity, and delete cases pass.
2. Backup and restore recover both authoritative sources and provider state.
3. Failure fallback leaves Hermes built-in memory and sessions usable.
4. Retrieval and write traces contain no source content or secrets.
5. A write can be followed from submission through a terminal outcome and a
   verified read, without treating acknowledgement as persistence.
6. Context and latency stay within declared budgets.
7. No live-profile config, service, listener, or personal data is involved.
