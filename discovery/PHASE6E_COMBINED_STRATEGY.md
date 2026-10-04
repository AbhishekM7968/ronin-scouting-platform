# Phase 6E: optional combined strategy mode

Phase 6E connects the frozen Phase 6D builder/verifier to a separate combined
strategy workflow. The default historical-only workflow still runs unchanged.
No real OpenAI or Lovat calls were made during implementation. The first paid
request remains pending human review/approval. Published model limits are documented below; live acceptance remains untested.

## Commands

Historical-only, unchanged (this existing command fetches Lovat data when run):

```bash
.venv/bin/python main.py
```

Combined mode reads an existing Phase 5 `llm_payload.json` and prepared Phase 6C
event snapshots. It never fetches Lovat or changes tournament/source settings.
The saved historical file defines the six teams and their alliance membership.
It is not a raw category response or Phase 4 `strategy_match_data.json`.

Offline dry-run with the saved Orange County sample:

```bash
.venv/bin/python main.py --mode combined \
  --historical-input output/llm_payload.json \
  --current-event 7447=output/current_event/2026caoec-team-7447-strategy.json \
  --tournament 2026caoec \
  --event-name "Offline Orange County sample" \
  --dry-run
```

Dry-run is also the default when neither `--dry-run` nor `--generate` is present.
Repeat `--current-event TEAM=FILE` for each team with a prepared Phase 6C file.
Absent teams are `notRequested`; `TEAM=unavailable` records an explicit unavailable
input. Duplicate team arguments fail instead of overwriting. A file for another
team fails. Another tournament becomes an explicit `eventMismatch` state without
its observations entering the request. This CLI intentionally accepts Phase 6C
inputs through the frozen Phase 6D builder, not arbitrary hand-edited request views.

`--event-name` is a user-supplied display label; without it, the tournament key is
used. The old historical file's event name is not reused. `eventHasOccurred` becomes
unknown (`null`), because these files do not establish that fact for the target.
Orange County data is not presented as current Beach Blitz evidence.

Optional `--encoding o200k_base` counts tokens only if tiktoken is installed and
its vocabulary is cached in the environment. Normal execution does not require
tiktoken, and no dependency was added. Missing tokenizer/cache means tokens are
reported unavailable; no vocabulary downloads occur. Token counts are APPROXIMATE
for the configured model. In the temporary measurement environment used during
development, PYTHONPATH and TIKTOKEN_CACHE_DIR pointed to the previously approved
temporary installation/cache; they are not project dependencies.

## Saved preflight artifacts

All generated files are under ignored `output/combined/`:

- `combined_payload.json`: exact Phase 6D model payload.
- `combined_audit_manifest.json`: separate source/payload hashes, not model input.
- `combined_instructions.txt`: exact versioned combined instructions.
- `combined_schema.json`: exact structured-format envelope including strict schema.
- `combined_request.json`: deterministic serialized request body, without credentials.
- `combined_preflight.json`: authoritative package containing all request components,
  measurements, request hash, configured budgets, blockers and limitations.

Serialization uses minified sorted UTF-8 JSON. The SDK may use different HTTP JSON
whitespace; an offline real-SDK MockTransport test checks parsed body equality with
the exact preflight request. This is not proof of server acceptance or model quality.

The request has the existing configured model, reasoning and verbosity settings,
Standard service tier, no tools, no storage, no SDK retries, and the existing
8,000-output-token ceiling. The developer message contains the combined prompt;
the user message contains the serialized Phase 6D payload. `text.format` contains
the combined strict schema. Audit metadata is not silently added to model input.

## Future paid execution gate

No paid request is needed to review or measure these files. Before the first paid
run, review the exact preflight and the documented model limits below, and
choose a budget with framing/output/reasoning headroom.

A future run requires all of:

1. Explicit `--generate` instead of dry-run.
2. A locally available tokenizer selected with `--encoding`.
3. A deliberate positive `--max-input-tokens` budget.
4. No preflight blockers.
5. A separate terminal `y` confirmation for the displayed request hash.
6. A privately configured OPENAI_API_KEY.

`--generate` alone does not authorize a call. Empty input, `n`, `yes`, EOF or
interruption do not authorize it; only `y` (case-insensitive, whitespace trimmed)
does. The already-prepared in-memory request is sent once, without rebuilding it
after consent. Payload/request hash mismatches fail before client construction.
Failed/refused/incomplete/invalid responses are not retried automatically.

Optional `--max-request-bytes` bounds the serialized request bytes. An exceeded
budget or unavailable token measurement for a token budget produces a saved blocked
preflight and exit status 2, never truncated data. No Variant 5 fallback exists.
Successful dry-run or declined generation returns 0; input/execution errors return 1.
No default/guessed context capacity is encoded. Meeting a user budget does not prove
the request fits the model's actual context window.

## Prompt and evidence rules

Prompt version is `6E.prompt.1`. Historical aggregates are a broader baseline with
unknown contributing-event coverage. They may include the current event. These
sources are not independent corroboration, and no numerical weighting is invented.

Current-event hierarchy remains alliance -> team -> match -> observations. A match
is one performance even with multiple reports. Reports can disagree; there is no
voting, averaging, preferred scout, or silent resolution. Break/disconnect notes
remain attributed observations rather than permanent reliability judgments.

Availability states are all explicit. Missing/partial/event-mismatched observations
do not penalize capability; historical evidence remains usable. Unknown categorical
and autoPath codes remain undecoded. Historical and report-level units are not
assumed equivalent; defense activity is distinct from effectiveness. Missing climb
evidence does not establish inability, and autonomous coordination requires manual
confirmation even when uninterpreted raw path data exists.

The output keeps the Phase 5 sections: alliance summary, three friendly assignments,
autonomous, teleop, threats, defense, endgame, risks and quick plan. New subclasses
replace only evidence types with the frozen Phase 6D strict union:

- HistoricalEvidence: historical dot-path scalar, no event identifiers.
- CurrentEventReportEvidence: required team/tournament/match/report UUID and source
  JSON Pointer scalar.
- CurrentEventMatchDerivedEvidence: required team/tournament/match and permitted
  derived scalar; reportUuid forbidden, including null.

No event-derived variant was added. Local validation remains discriminated and
extra-field strict. The wire schema exports the mutually exclusive source-literal
branches as `anyOf`, removing Pydantic discriminator metadata. Required identifiers
and strictness remain unchanged. This representation is checked offline, not live.

Range endpoints are separate scalar references; objects/lists are never scalar
evidence. Match-derived evidence is restricted to the existing comparison fields.
No combined scout timeline derivations or audit-only source facts are citable.

## Preflight and verification

The frozen six-team builder validates three red/three blue unique teams and event
attachment. Additional preflight checks reject duplicate match/report identifiers,
ineligible observations, inconsistent field-status metadata and unsupported view
versions. Sparse comparisons are recomputed with the frozen rules. Null-identity
playoff placeholders with no reports remain visibly partial, not remapped or dropped.
An ambiguous observation blocks the request rather than silently selecting reports.

After a future response, strict schema and alliance assignments validate first.
The frozen combined verifier then resolves the exact submitted payload. Failures
remain section-scoped. The combined renderer preserves the existing quick-plan
dependency pattern: endgame failures suppress finalPhase, not early/mid-match plans.
Failed sections retain their unverified drafts only in the structured output.

Historical evidence retains historical labels/units. Current-event evidence renders
as tournament key, readable match number, observation number, source team, source
timestamps and raw source value. Full UUIDs are retained in JSON, not repeated in
normal evidence prose. Derived facts are labeled Python-derived with observation
counts, never raw scout measurements. Model risks/prose remain model interpretation;
verification establishes lookup/derivation, not tactical correctness or capability.

Future output filenames are `combined_strategy.json`, `combined_strategy_report.txt`
and `combined_usage.json`. They are separate from Phase 5 outputs. Previous strategy
files remain unchanged on a dry-run, decline or model failure and may be stale;
request hashes distinguish the runs.

## Measured final request components

Saved six-team historical payload plus the one available 7447/2026caoec sample:
7447 is partial (unresolved playoffs); the other five teams are notRequested.
The display label is "Offline Orange County sample". Cached tiktoken 0.14.0 /
o200k_base was used without downloading or making any service call.

| Component | Bytes | APPROXIMATE tokens |
| --- | ---: | ---: |
| Combined payload | 73,104 | 23,002 |
| Combined instructions | 8,234 | 1,564 |
| Combined structured-format envelope | 7,416 | 1,823 |
| Input component sum | 88,754 | 26,389 |
| Entire serialized HTTP request JSON | 97,105 | 27,982 |

The component sum is the input estimate; tokenizing escaped HTTP JSON is a different
diagnostic, not server input-token accounting. Neither includes unknown server
framing. Both exclude output/reasoning usage. Published context capacity is documented below.

For comparison only, the previous six-identical-current-event-copy sizing envelope
with the new prompt/schema measures 399,982 component bytes and approximately
124,133 input tokens. This is NOT six actual teams' event data, a valid match request,
or an upper bound; it is an in-memory sizing envelope and was not sent or persisted
as real scouting. More/larger reports can exceed it. No observations were truncated.

## Tests and remaining work

Run all offline tests with `.venv/bin/python -m unittest discover -v`.
Tests cover existing Phase 5 behavior, strict union/wire schema, source-scoped
rendering, quick-plan suppression, request fidelity through MockTransport,
consent/EOF behavior, safe failures without retries, optional tokenizer absence,
budgets, metadata eligibility and saved-file CLI dispatch without Lovat access.

Still unresolved: exact tokenizer mapping, server acceptance
of the final request/schema, actual model strategy quality, and playoff identity
mapping. These require separate future verification/authorization. No paid model
validation, new Lovat discovery/fetching, compression policy, dependency change or
commit is part of this implementation.

## Published model limits verified on 2026-10-04

The [official GPT-5.6 Terra model documentation](https://developers.openai.com/api/docs/models/gpt-5.6-terra) confirms:

- Context window: 1,050,000 tokens.
- Maximum output: 128,000 tokens.
- Long-context pricing applies above 272,000 input tokens.

The measured 26,389-token dry-run and 124,133-token six-copy scenario are below
the published context capacity and long-context pricing threshold. Adding this
application's unchanged 8,000-token output allowance also stays below the context
capacity. Input counts are approximate; the output ceiling is a separate limit.
This documentation check does not verify live request/schema acceptance or model
quality. No API call was made. Runtime context-fit labels remain conservative and
unchanged by this documentation-only update.
