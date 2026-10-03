# Phase 6C: compact current-event evidence

Phase 6C is a pure, deterministic transformation of a saved Phase 6B object.
It does not fetch data, change source settings, call OpenAI, blend historical
metrics, choose scouts, average performances, or assign recency weights.
Phase 5 and Phase 6B source files are unchanged.

## Run offline

```bash
.venv/bin/python prepare_current_event.py output/current_event/2026caoec-team-7447.json --scouting-team 7447
.venv/bin/python -m unittest discover -v
```

The team flag identifies the team supplying scouting, not necessarily the robot
being analyzed. Omit it to leave all own/external classifications unknown.
The CLI reads `.env` only for existing credential-output checks; no API client is
instantiated and no credentials are needed for a normal offline transformation.

Outputs, all ignored by Git:

- `output/current_event/<event>-team-<team>-strategy.json`: indented compact view.
- `output/current_event/audit/<sha256>.json`: complete canonical Phase 6B snapshot.

The original input file is not rewritten. The digest is SHA-256 over UTF-8 JSON
with sorted object keys, compact separators, Unicode preserved and non-finite
numbers rejected. Array order and source numeric values are preserved. This is a
hash of the parsed data's canonical representation, not its original whitespace.
Audit creation is atomic and never overwrites an existing file; an existing file
must match exactly. Compact output is then replaced atomically. These two writes
are not one transaction: a compact-save failure may leave an unused audit file.
A manually altered audit file is rejected on subsequent preparation.

The CLI returns 0 for successful preparation even if the source was partial,
with an explicit partial-source message; 1 indicates preparation/save failure.
It never turns successful preparation into a claim of complete scouting coverage.

## Files

- `current_event_strategy.py`: pure builder, metric classes, coverage and
  comparison functions, conservative timeline summarizer, canonical hashing.
- `prepare_current_event.py`: file-only CLI, audit publication and compact save.
- `test_current_event_strategy.py`: synthetic offline regression cases.

## Schema 6C.1

```text
schemaVersion, teamNumber, tournamentKey
metricClasses
  performance, subjectiveRatings, categoricalCodes, ambiguousTimings
 audit
  sourceSha256
compaction
  rulesVersion, auditOnlySections, omittedPaths
coverage
  sourceComplete, errors, notesRequested, scoutingTeamNumber
  derivedCounts
    scheduleEntriesRetained, uniqueIdentifiedMatches, unresolvedMatchEntries
    matchesWithReports, entriesWithConfirmedEmptyReports, entriesWithUnknownReportCount
    retainedReportObjects, uniqueReportUuids
    duplicateMatchIdentities, duplicateReportUuids
    reportsWithMetricsObjects, reportsWithTimelineArrays
    sourceReportObjects: ownTeam, externalSource, unknownSource
matches[]
  sourceIndex, matchIdentity, matchNumber, matchType, position, alliance
  finished, scouted, externalReports
  coverage: reportedReportCount, retainedObservationCount
  errors, matchNotes[]
  observations[]
    sourceIndex, reportUuid, sourceTeamNumber, sourceClassification
    timestamps: headerStartTime, metricsTimeStamp (when present)
    source
      metrics                         complete metric fields, including autoPath
      headerNotes                     if supplied, unchanged
      headerBreakDescription          if supplied, unchanged
    fieldStatus: missing[], null[], invalid[] (nonempty lists only)
    errors, referenceEligible
    derived.timelineSummary
      available, rowCount, eventCounts, locationsUsed
      quantityEvents[], climbRows[]
      scoringWindows[], feedingWindows[], defendingWindows[], campingWindows[]
      warnings[]
  derived.metricComparisons.<field>
    status, observationIndices[], unavailableCounts
    min, max                          only available performance values
 derivedEventSummary.<field>
  matchesWithValue, matchesWithDisagreement
warnings[]
```

Top-level audit/derivedEventSummary are not nested under metricClasses/matches;
indentation above is only for readability. Malformed match entries retain an
indexed placeholder and errors rather than disappearing.

## Source fidelity and the four amendments

1. Scouter UUIDs, scouter names and canModify values remain in the audit only.
   The report UUID, source team, match identity and distinct source timestamps
   remain in the compact view. Identity fields in notes/metric objects are also
   removed with explicit omission paths. Free text is preserved, not rewritten.
2. Codes 5/6 produce **defendingWindows**, never contact-defense windows. Codes
   3/4 produce campingWindows. No additional physical meaning is inferred.
3. All known metric fields are retained. New metric fields also remain intact
   unless they are the identity/permission metadata described above. The metric
   class lists control comparison rules, not a metric retention allowlist.
4. autoPath is copied with its original numeric codes and positions. Its event
   and location integers are not decoded using timeline enums. Its source match,
   tournament name, zero quantities and other supplied fields are retained.

Missing source fields remain absent; explicit null and zero remain distinct.
Invalid metric values stay in source.metrics and are excluded from comparisons
with fieldStatus warnings. Numeric strings and booleans are not coerced into
performance numbers. The builder does not apply Phase 4's historical climb-zero
normalization: current-event zero timings stay zero and remain ambiguous.

Header notes/break descriptions remain separate from metrics.note and
metrics.robotBrokeDescription, even when they disagree. Match notes retain their
match-level provenance; no report UUID association is invented. Break text is an
observation of that match, never a permanent reliability/capability label.

The omitted full schedule, schedule team metadata, duplicate header arrays and
raw/expanded timelines stay in the hashed snapshot. Unknown root/match/report/
header metadata omitted from the compact schema is listed in omittedPaths.
Nothing is truncated by latest report, source team, favorable value or hidden cap.

## Comparisons and counts

- Match reportCount is copied as reportedReportCount; retained observations are
  counted separately. Mismatches generate warnings. externalReports is copied
  without contributing to any derived report/sample count.
- Matches are counted by unique nonempty matchIdentity; unresolved entries are
  counted separately and retain their original null identities and errors.
- Returned report objects and unique UUIDs are separate counts. Duplicate IDs
  remain visible, generate warnings and disable ambiguous future references.
  Source classifications count report objects, so duplicates are not silently
  removed. Malformed report entries remain as errored observation placeholders.
- Per-field event coverage counts each identified match at most once. It does
  not count two scouts as two robot performances. Unknown-identity entries do
  not inflate unique-match coverage.
- Each report retains its own value. Within-match comparisons yield
  noComparableValues, singleObservation, agreementAmongAvailable or disagreement.
  The comparison points to observation indices rather than duplicating values.
  Unavailable counts distinguish missing, null and invalid values.
- Equality does not round or coerce values; equal numeric int/float values agree.
  Categorical arrays are compared in their original order. An array-order
  difference is a representation disagreement, not proof of different behavior.
- Only performance fields receive min/max ranges. Subjective ratings (including
  accuracy), categorical codes and ambiguous climb timings never get numeric
  performance ranges or averages. No comparison crosses metric scales.
- Derived event output contains coverage/disagreement counts only. No event-wide
  performance statistics, report voting, probabilities or current-over-historical
  preference is calculated. Agreement is not ground truth.

## Timeline derivation

All timeline row references are zero-based indices into that report's timelineRaw
in the audit snapshot. Raw rows are not copied into the compact view.

Verified starts/stops are paired independently for scoring (0/1), feeding (12/13),
defending (5/6) and camping (3/4), in original row order. A valid window stores
start/end times, their row indices, and derived duration=end-start. Locations
are observed numeric codes; their presence is not a route/capability conclusion.

Repeated starts make the pending pair ambiguous until the next stop; unmatched
stops and unclosed starts get warnings. Malformed rows, unknown event codes and
new match-start events invalidate open windows. Invalid/negative/decreasing times
withhold all windows for that report; the input is never reordered or repaired.

Event counts count observed rows, not matches or future probabilities. climbRows
retain climb-event indices. quantityEvents retains every present quantity with
its row index, including zero or null. Missing quantity has no quantityEvents
entry. Quantities are not summed into points/fuel; no undocumented semantics are
assumed. Extra columns and unknown codes remain in audit with warnings.

Empty timeline arrays are available arrays with zero observed rows; failed/missing
or malformed timelines remain unavailable. Neither establishes lack of capability.
The source autoPath remains the auto sequence; no autonomous clock cutoff is
invented. Schedule order and both source timestamp strings are retained without
recency weighting or claiming that timestamps prove actual performance order.

## Future evidence resolution (not integrated)

A future Phase 6D resolver can select team → matchIdentity → reportUuid → a scalar
path such as `source.metrics.totalPoints` from the exact submitted compact object.
The enclosing match/observation sourceIndex values locate the same entry in the
hash-verified raw snapshot. Derived windows reference timeline row indices;
metric ranges reference observation indices. Derived facts require a distinct
reference namespace rather than pretending to be raw Lovat values.

referenceEligible checks identifier presence/uniqueness and UUID consistency;
it does not verify individual metrics, report truth, tactical inference or API
freshness. Phase 5's existing evidence schema and verifier are unchanged. Missing
values, arrays and ambiguous IDs would still require explicit handling in Phase
6D; no new evidence resolver or LLM integration is introduced here.

## Saved 7447 / 2026caoec sample: offline measurements

Both versions were serialized using the same minified canonical UTF-8 encoding:

| Representation | Bytes |
| --- | ---: |
| Phase 6B raw object | 215,570 |
| Phase 6C compact object | 85,928 |
| Reduction | 60.1% |

The existing indented Phase 6B file is 489,997 bytes; the indented compact file is
191,343 bytes. Minified sizes are the appropriate like-for-like payload comparison.
All 19 raw metric objects compare equal to the compact metric objects. All 14
entries are retained: 12 identified qualification matches and 2 unresolved playoff
entries; the unknown mapping and partial state are unchanged. The explicit scouting
team 7447 classifies 4 report objects as own-team and 15 as external-source.

The compact object includes about 17,183 bytes of metrics, 19,296 bytes of timeline
summaries and 29,010 bytes of match metric comparisons. Six comparable compact
objects would be 515,568 bytes before historical data and instructions. These are
byte measurements, not tokenizer estimates or a promise that a model request fits.
Phase 6D must measure its actual serialized/tokenized six-team payload and reserve
room for output. If needed, another explicitly approved representation change
could target repeated comparison structure before removing any observations.

No network or OpenAI calls were made for these measurements. The snapshot hash
was checked against the saved audit file. Existing Phase 5/6B code stayed unchanged.
