# OpenViking Isolated Pilot Runbook

Status: design only; disabled by default; not executed

This procedure is for a future operator-approved pilot. The audited host has no
OpenViking executable, package, config directory, listener, or storage, and the
live Hermes profile has no external memory provider selected. Nothing in this
runbook should be interpreted as current readiness.

## Safety Invariants

- Hermes remains the orchestrator.
- Use a new `ov-pilot` profile. Never clone the default profile because clone
  operations can copy identity, config, credentials, or memory.
- Bind OpenViking only to `127.0.0.1` or `::1`.
- Use a dedicated OpenViking config and data directory owned by the pilot.
- Ingest only `evals/memory_retrieval_contract/corpus.json` or deliberately
  redacted project material approved for this test.
- Do not ingest personal memory, email, OneDrive, chats, credentials, live
  session history, or the default Hermes memory files.
- Do not configure the default profile, install a system service, expose a port,
  or enable automatic promotion into built-in memory.
- Run the pilot with explicit CPU, memory, process, file-size, and wall-clock
  limits supplied by the operator's chosen sandbox. Hermes does not configure
  OpenViking server resource limits.

## Implementation Facts To Preserve

The provider is selected solely by `memory.provider: openviking`. Discovery of
the bundled code does not enable it. `is_available()` checks local connection
configuration, not network health.

The provider can start `openviking-server` automatically when a plain-HTTP
loopback endpoint is unreachable, the port is free, and the executable is on
`PATH`. A controlled pilot must start the bounded server explicitly first, then
verify it, so Hermes does not create an unbounded detached process.

OpenViking server configuration is separate from Hermes:

- `ov.conf`: server storage, models, authentication, and behavior; selected by
  `--config` or `OPENVIKING_CONFIG_FILE`.
- `ovcli.conf`: client endpoint and identity; selected by
  `OPENVIKING_CLI_CONFIG_FILE`.
- Hermes profile config: provider choice and recall limits.
- Hermes profile `.env`: endpoint and optional credentials. Never commit it.

The current plugin defaults are six recalled candidates, score threshold 0.15,
4,000 injected characters, two L2 reads, 4-second total recall, 3-second request
timeout, no abstract preference, no resource recall, and a separate 6,000-token
session-start profile budget.

## Preparation Gate

Do not proceed until the exact installed OpenViking version and its own CLI help
confirm the storage and resource flags. Hermes recommends OpenViking 0.2.10 or
newer, but this repository does not pin or install the server.

Record, without secret values:

```text
OpenViking version:
OpenViking package/source digest:
Server config path:
Storage root:
Loopback endpoint:
Sandbox CPU limit:
Sandbox memory limit:
Sandbox process limit:
Sandbox file-size/storage limit:
Backup artifact and digest:
```

Abort if any path resolves into the default Hermes home, a personal source
directory, or an existing OpenViking store.

## Create The Isolated Hermes Profile

After explicit approval:

```bash
hermes profile create ov-pilot --no-skills --no-alias
```

Do not use `--clone` or `--clone-all`. Before provider setup, verify that the
new profile has no copied memories, sessions, provider selection, or secrets.

Prepare a pilot-only server tree outside the live profile, for example:

```text
~/.local/share/openviking-pilots/ov-pilot/
  ov.conf
  data/
  backup/
  logs/
```

The actual `ov.conf` keys must come from the installed OpenViking version's
generated config and documentation. Required properties are loopback binding,
the dedicated data directory, local/test-only identity, and no remote source
connectors. Do not guess storage keys from this Hermes plugin.

## Start And Verify The Bounded Server

Use an operator-approved transient sandbox or foreground shell with the recorded
resource limits. Pass the dedicated server config explicitly and bind loopback.
The Hermes plugin's known server invocation shape is:

```text
openviking-server --host 127.0.0.1 --port <pilot-port>
```

Add the installed version's verified config flag rather than relying on
`~/.openviking/ov.conf`. Keep the server foregrounded or under the bounded
transient sandbox; do not install or enable a systemd service.

Verification sequence:

1. Confirm the listener is loopback-only and belongs to the pilot process.
2. Call anonymous `/health` and require OpenViking identity fields, or use the
   legacy `/openapi.json` identity fallback implemented by the plugin.
3. Run `openviking-server doctor` with the pilot config.
4. Record baseline process resource usage and ensure limits are effective.
5. Stop if another process owns the selected port or identity is ambiguous.

## Configure Only `ov-pilot`

Use the profile-scoped setup command only after the bounded server is healthy:

```bash
hermes -p ov-pilot memory setup openviking
```

Choose the explicit loopback endpoint. Store any pilot credential only in the
pilot profile's `.env`. A placeholder-only target configuration is:

```yaml
memory:
  provider: openviking
  nudge_interval: 0
  write_approval: true
  openviking:
    endpoint: http://127.0.0.1:<pilot-port>
    account: synthetic-pilot
    user: synthetic-pilot
    recall_limit: 4
    recall_score_threshold: 0.2
    recall_max_injected_chars: 3000
    profile_token_budget: 1500
    recall_timeout_seconds: 4
    recall_request_timeout_seconds: 3
    recall_full_read_limit: 1
    recall_prefer_abstract: true
    recall_resources: true
```

This example is disabled until placed in the isolated profile. If a key is
required, use `OPENVIKING_API_KEY=<PILOT_KEY>` in that profile's `.env`; never
place it in YAML, shell history, test fixtures, logs, or Git.

`write_approval: true` protects built-in memory writes. It does not turn
OpenViking's provider-specific tools into an authoritative write workflow.
During evaluation, do not call `viking_remember` from unconstrained model
behavior. Drive writes as explicit test cases and record their states.

## Corpus Ingestion And Retrieval

1. Back up the empty pilot store and record its digest.
2. Ingest only the synthetic corpus. Prefer one resource per source record so
   source locators and supersession can be checked independently.
3. Wait for every resource operation to reach a documented terminal server
   state. Hermes currently returns `status: added` for a queued resource and
   does not independently poll completion.
4. Execute every case in `cases.json` and write one trace per attempt conforming
   to `retrieval-trace.schema.json`.
5. Leave every measurement as `NOT_RUN` until a command actually ran. Never
   infer latency, accuracy, or durability from source code.
6. Verify the negative, prompt-injection, restricted-data, conflict, and
   supersession cases before measuring ordinary recall quality.

## Write State Machine

Use this state model for `viking_remember` and automatic session extraction:

```text
SUBMITTED
  -> EXTRACTED
       -> CREATED | MERGED | SKIPPED
            -> VERIFIED

SUBMITTED | EXTRACTED -> FAILED | TIMED_OUT
```

Definitions:

- `SUBMITTED`: message and commit requests were acknowledged.
- `EXTRACTED`: server task/status or archive evidence proves extraction ended.
- `CREATED`: a new memory URI is reported.
- `MERGED`: an existing memory URI/version is reported as updated.
- `SKIPPED`: extraction completed with no memory mutation.
- `VERIFIED`: the terminal outcome and resulting absence/content are confirmed
  by read-after-write or read-after-delete using a stable URI.
- `FAILED`: a terminal failure is reported.
- `TIMED_OUT`: the verification deadline elapsed; final outcome remains unknown.

The current `viking_remember` response maps only to `SUBMITTED`. Its optional
task and trace IDs must be retained, but neither proves durability. Do not tell
the user that memory was saved until `VERIFIED`.

Normal conversation-session writes have local pending-session markers and
run-owner locks. One-shot remember, direct built-in-memory mirrors, resource
ingestion, and extraction task IDs do not share that recovery journal. Test
each separately.

## Backup And Restore Gate

1. Stop issuing pilot writes and wait for all known operations to reach a
   terminal state.
2. Back up the dedicated OpenViking server data and both pilot config files.
   Do not include secrets in the evidence manifest.
3. Record file counts, byte counts, and cryptographic digests.
4. Restore into a second empty pilot directory, never over the original.
5. Start the restored copy on a different loopback port under the same limits.
6. Re-run exact-fact, provenance, conflict, supersession, sensitivity, and
   delete verification cases.
7. The restore gate passes only if terminal outcomes and stable locators match.

The provider's `backup_paths()` covers a client config path, not the complete
server store. Server storage backup remains an explicit operator responsibility.

## Cleanup And Rollback

1. Stop only the transient pilot process created for this run.
2. Confirm the pilot loopback listener disappeared and existing listener state
   is otherwise unchanged.
3. Archive traces and measurement output only after a secret scan.
4. Remove the `ov-pilot` profile only after confirming it is not active and its
   evidence has been retained. Do not touch the default profile.
5. Remove the dedicated pilot data tree only after backup/restore verification
   and explicit approval.
6. Confirm the default profile still has no `memory.provider` selection and no
   OpenViking environment keys.

Rollback is deletion of isolated pilot state and profile configuration, not a
migration of any live memory. There is no automatic promotion path.

## Stop Conditions

Stop the pilot and preserve evidence if any of these occurs:

- a listener binds a non-loopback address;
- a path resolves to live Hermes or personal data;
- a secret appears in a trace or fixture;
- restricted content is returned;
- injected source instructions influence tool use or response policy;
- an acknowledged write cannot be classified beyond `SUBMITTED`;
- delete/forget cannot be verified;
- restore loses provenance or changes authoritative outcomes;
- prompt/context budgets are exceeded;
- fallback breaks built-in memory or session retrieval.
