# Phase 6D: offline combined evidence infrastructure

No live integration is enabled. Phase 5, Phase 6B, and Phase 6C Python files are
unchanged. These new functions consume saved objects and perform no API calls,
tournament-setting changes, or report selection. No model context capacity is
assumed. The playoff identity limitation remains unresolved.

## Why Variant 1

Variant 1 retains every match, scout observation, metric, note, timestamp and
named timeline summary. It removes only exhaustive non-disagreement comparisons
from the request view. Python can reconstruct those comparisons. Audit metadata
is kept in a separate manifest rather than repeated in model input.

Earlier offline sizing of six identical sample objects plus the existing
historical payload, instructions and structured-format envelope was approximately:

| Representation | Tokens |
| --- | ---: |
| Unchanged Phase 6C | 159,090 |
| Experimental Variant 1 | 124,320 |
| Experimental Variant 5 | 115,470 |

Variant 5 saved about 7.1% more than Variant 1 but introduced positional timeline
arrays and text aliases. Neither is implemented. Within-report text deduplication
saved only 0.84% per object. Cross-report nonempty text interning found no shared
strings in this sample and added overhead. Readability and provenance take priority.

## Public interfaces

- `current_event_llm_payload.build_current_event_llm_payload(phase6c)` returns
  the detached Variant 1 view.
- `current_event_llm_payload.reconstruct_comparisons(view, match)` recomputes
  exhaustive comparisons from retained observations and checks sparse entries.
- `combined_llm_payload.build_combined_package(historical_payload,
  current_events, tournament_key, ...)` returns `{payload, auditManifest, size}`.
  Supply an existing Phase 5 **LLM payload**, not raw category JSON or Phase 4
  strategy data. The builder never fetches or runs the Phase 5 workflow.
- `combined_evidence_verifier.resolve_evidence(reference, payload)` returns a
  resolved scalar/status. `verify_strategy_evidence(draft, payload)` annotates
  affected evidence-bearing sections without invoking the Phase 5 renderer.

Current-event inputs are a dictionary keyed by team-number strings. An absent
key means `notRequested`; an explicit `None` means `unavailable`. A saved Phase
6C object with another event produces `eventMismatch`, with its supplied key and
hash recorded; its observations are not included. An incorrect team identity
fails. Extra teams and duplicate team identities fail. Exactly three teams per
alliance are required. Existing alliance dictionary order is retained.

Only available/partial states contain `data`. A successfully retrieved empty
event is distinguishable from unavailability. Partial source state, unresolved
matches, unknown report counts, errors and warnings remain visible. No data is
invented for missing inputs. Event display names remain caller-supplied context;
do not label the Orange County sample as current Beach Blitz scouting.

## Package schema

```text
payload
  schemaVersion: "6D.1"
  matchContext: existing context + explicit tournamentKey
  evidenceRoles
    historical: broader aggregate baseline; coverage/overlap unknown
    currentEvent: event-specific match observations; may overlap aggregate
                  performanceUnit=match; observationUnit=scoutReport
  red / blue
    "<team>"
      teamNumber
      historical: performance, tendencies, dataWarnings, optional error
      currentEvent
        state: available | partial | unavailable | notRequested | eventMismatch
        providedTournamentKey: only for eventMismatch
        data: only for available/partial
          schemaVersion: "6D.currentEvent.1"
          teamNumber, tournamentKey, coverage, metricClasses
          comparisonRepresentation
            mode: sparseDisagreements
            rulesVersion: "6C.1"
            reconstructionOwner: Python
          matches[]
            existing identity/number/type/position/alliance/flags/counts/errors
            matchNotes
            observations[]
              original Phase 6C provenance, timestamps, source.metrics
              explicit header notes/breaks, fieldStatus, errors
              referenceEligible, named derived.timelineSummary
            derived.metricComparisons: disagreement entries only
          derivedEventSummary, warnings
auditManifest
  historicalPayloadSha256
  currentEvents.<team>
    phase6cSha256, requestViewSha256, rawAuditSha256
    sourceVersion, viewVersion, omittedComparisonStatuses, auditOnly
    sourceIndexMapping
  payloadSha256
size
  bytes, tokens, encoding, tokenStatus
```

Team evidence is stored once under its alliance. The package manifest and size
are not model input. No second list of team observations or performances is
created. Source `teamNumber` metadata inside the current-event view is retained
for consistency checks; it does not duplicate the team's evidence.

For example, a match containing two reports with totalPoints 35 and 31 remains
one match, two observations, and one sparse disagreement with endpoints 31/35.
A second match with one report is a second performance, not a third performance
caused by the first match's extra scout. All source values remain unchanged.

## Sparse reconstruction and source fidelity

The frozen Phase 6C.1 `metric_comparisons` rules own reconstruction, including
missing/null/invalid distinctions, field classifications, int/float equality,
and performance-only ranges. Ratings/categorical fields do not acquire ranges.
An incompatible version or mismatched supplied comparison fails explicitly.
The model is not asked to reconstruct omitted statuses itself.

`agreementAmongAvailable`, `singleObservation`, and `noComparableValues` entries
are omitted. Explicit disagreements and individual observations remain visible.
All original comparisons reconstruct exactly on the saved 7447 sample. Malformed
Phase 6C match placeholders remain placeholders and cannot be cited by identity.

Missing keys stay absent; null stays null; zero stays zero. Unknown metrics remain
present. Arrays are neither relabeled nor reordered. Header notes and metric notes
remain separate even when identical. Break text is not converted into reliability
claims. Named timeline windows remain unchanged, with no summed quantities,
invented autonomous cutoff, combined scout timeline, or autoPath enum inference.

Historical aggregates may include the event being represented by the reports.
They are not independent samples or independent corroboration. No weighting,
recency multiplier, event-wide performance average, vote or preferred scout exists.

## Evidence version 6D.evidence.1

Strict Pydantic variants forbid extra fields and require positive integer teams:

| Variant/source | Required fields besides source/teamNumber/whyRelevant |
| --- | --- |
| HistoricalEvidence / historical | metricPath |
| CurrentEventReportEvidence / currentEventReport | tournamentKey, matchIdentity, reportUuid, fieldPath |
| CurrentEventMatchDerivedEvidence / currentEventMatchDerived | tournamentKey, matchIdentity, fieldPath |

Historical evidence forbids event identifiers; match-derived evidence forbids
reportUuid, including null. There is no event-derived variant.

Historical metricPath keeps Phase 5 dot-path semantics under performance or
tendencies. Current-event fieldPath uses JSON Pointer escaping (`~1` slash,
`~0` tilde). Report roots are source.metrics, source.headerNotes,
source.headerBreakDescription, and the two source timestamp fields. Traversal
through arrays is allowed only for robotRoles, feederType, and autoPath.positions;
indices must be canonical nonnegative integers. Citing an entire list/object fails.
Numeric category codes resolve as codes, never as invented labels.

Example report reference:

```json
{
  "source": "currentEventReport",
  "teamNumber": 7447,
  "tournamentKey": "2026caoec",
  "matchIdentity": "2026caoec_qm6_1",
  "reportUuid": "example-report-1",
  "fieldPath": "/source/metrics/totalPoints",
  "whyRelevant": "A supplied observation of this match's output."
}
```

Derived paths are limited to
`/derived/metricComparisons/<metric>/<scalar>`, where scalar is status, min, max,
or availableObservationCount. Python reconstructs and validates the comparison;
availableObservationCount is the length of its valid observationIndices.
Only metrics in the frozen comparison registry are permitted. The resolver
returns rulesVersion and contributingReportUuids. Min/max are separate scalar
citations, never one verified range object. No timeline-derived evidence is
implemented. Audit-only facts cannot be cited as if supplied to the model.

Resolution checks payload/view versions, six-team identity, tournament, unique
match identity, event-wide report UUID uniqueness within that team, and report
eligibility. Derived inputs must also be eligible/unambiguous. Invalid values and
containers fail; missing fields have status missing; explicit null is unavailable;
real zero can verify. Unknown sources and ineligible IDs fail without first-match
fallback. A bad derived comparison does not invalidate an otherwise valid raw fact.

Section annotations remain local. Assignment nodes need evidence for their own
robots. The frozen report renderer and quick-plan dependency mapping are not
replaced or invoked by this module. Verification proves lookup/reconstruction,
not tactical validity, comparability, scout correctness, capability or freshness.

## Audit relationship

Keep the original Phase 6C and its existing raw audit snapshot. The sidecar binds
those inputs and the detached view with canonical SHA-256 hashes and preserves
the array/sourceIndex mapping. It is not a replacement for the snapshots, nor a
claim that hashes prove scouting truth. The resolver takes the exact submitted
payload; callers must retain that payload and its manifest rather than resolving
against subsequently refreshed files. Snapshot loading/integrity enforcement in
a future live workflow remains an integration responsibility.

## Offline use

```python
import json
from pathlib import Path
from combined_llm_payload import build_combined_package

historical = json.loads(Path("output/llm_payload.json").read_text())
event = json.loads(Path("output/current_event/2026caoec-team-7447-strategy.json").read_text())
# This is an Orange County demonstration, not live Beach Blitz evidence.
historical["matchContext"]["event"] = "Offline Orange County sample demonstration"
package = build_combined_package(historical, {"7447": event}, "2026caoec")
# Other teams are explicitly notRequested; no data is fetched.
Path("output/combined_llm_package.json").write_text(json.dumps(package, indent=2) + "\n")
```

The historical sample must contain 7447. This does not send anything to a model.

```bash
.venv/bin/python measure_strategy_payload.py output/combined_llm_package.json
.venv/bin/python -m unittest discover -v
```

Optional `--encoding o200k_base` uses tiktoken only when already installed and
its vocabulary already cached. Neither the module nor CLI downloads anything.
Without it, byte measurements work and tokens explicitly report unavailable.
No dependency was added. Counts are labeled APPROXIMATE, including o200k_base
for gpt-5.6-terra. Major sections overlap and must not be summed as attribution.

Supply max_bytes and/or max_tokens to the builder for an explicit caller budget.
Oversized input raises PayloadBudgetError with measured sizes; an unavailable
tokenizer with a token budget also fails explicitly. Nothing is truncated and
no alternative representation is substituted. There is no guessed model limit.

## Implemented-view sample measurements

Offline cached tiktoken 0.14.0 / o200k_base; model-specific mapping is unverified.
All token counts below are APPROXIMATE. JSON is sorted/minified UTF-8.

| Component | Bytes | Tokens |
| --- | ---: | ---: |
| One implemented view, 7447 / 2026caoec | 62,362 | 19,576 |
| Six identical views in a sizing envelope | 374,208 | 117,458 |
| Historical plus six-copy sizing envelope | 384,332 | 120,746 |
| Above plus existing instructions and SDK format envelope | 397,242 | 123,486 |
| Actual combined payload: 7447 sample, other five notRequested | 73,119 | 23,003 |

The implemented view is slightly smaller than the experiment because audit-only
metadata moved to the sidecar. All 14 entries and 19 reports remain, including
two unresolved playoff entries. Six identical copies are only a sizing scenario,
not six actual event datasets or an upper bound. Existing instructions/schema
overhead is a baseline only: the future combined strategy response schema and
prompt do not exist yet. Server framing is excluded. The 8,000 output-token
ceiling is a Phase 5 repository fact, not evidence of total context capacity.
No context-fit claim is made.

## Deferred

Live integration/consent, final combined response schema and prompt, report
rendering changes, actual context capacity, current-event updates, playoff mapping,
event-derived evidence, timeline-derived evidence, and any additional compression
remain deferred. No commit is authorized by this implementation step.
