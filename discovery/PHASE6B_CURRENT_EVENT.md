# Phase 6B — independent current-event observations

The Phase 1–5 pipeline remains unchanged. This layer never changes Lovat source
settings, averages scout reports, infers capabilities, or calls OpenAI. It uses
only the five GET endpoints supplied as verified for this phase. Existing
historical aggregates remain a separate input; fetching this event layer does
not establish the source coverage of those historical aggregates.

## Interface and files

- `current_event_client.py`: extends `LovatClient` with the five read endpoints,
  inheriting the existing environment token, authentication, timeout, redirect
  handling and credential-safe transport errors. No duplicated HTTP code.
- `current_event_data.py`: selects scheduled team slots, constructs verified
  identities, retrieves individual reports, and decodes timeline labels. Unknown
  match types are retained with an error rather than sent to a guessed route.
- `fetch_current_event.py`: standalone CLI with `.env` loaded beside the script.
  Saves atomically under ignored `output/current_event/`; refuses credential-like
  output rather than silently editing raw data. It does not import the AI workflow.
- `test_current_event.py`: synthetic offline endpoint, mapping, preservation,
  error, CLI and separation tests. Fixtures contain no real report/scouter UUIDs.

```bash
.venv/bin/python fetch_current_event.py --tournament 2026caoec --team 7447 --include-notes
.venv/bin/python -m unittest discover -v
```

The first command makes real Lovat GET requests and saves
`output/current_event/2026caoec-team-7447.json`. Other team/event inputs work without
code changes, subject to the documented match-type mapping limitation. Omit
`--include-notes` to skip the cross-tournament notes endpoint. A full run fetches
all reports for each supported scheduled match, without filtering on scouted,
finished, scouter flags or externalReports. It performs one metrics GET and one
timeline GET per returned report entry; no retries or paid model calls.

Exit codes: 0 = retrieval complete for the supplied schedule; 2 = saved partial
result with errors; 1 = invalid input, missing authentication, or output failure.
Complete does not prove freshness or complete coverage of all real-world scouts.
Empty schedule/matches/reports are valid, not evidence of zero robot capability.

## Structure

```text
currentEvent
  tournamentKey, teamNumber, complete, errors, notesRequested
  scheduleRaw                         complete schedule response, untouched
  matches[]
    matchIdentity                     null if identity mapping is unverified
    matchNumber, matchType, position, alliance
    finished, scouted, externalReports
    teamScheduleRaw                   full selected team slot including scouters
    reportCount                       len(returned report objects), or null on failure
    reportHeadersRaw                  entire returned header array, untouched
    errors
    notes[]                           only exact event+match+position matches
    reports[]                         independent observations, never averaged
      uuid
      headerRaw                       all fields including scouterUuid, scouter,
                                      sourceTeamNumber, startTime, notes,
                                      robotBrokeDescription, canModify
      metrics                         complete raw metrics including autoPath/timeStamp
      timelineRaw                     complete raw response
      timelineDecoded[]
        raw, time, eventCode, event, locationCode, location
        quantity, quantityPresent, warnings
      errors
```

Missing header fields remain missing in headerRaw, explicit nulls remain null,
and unknown fields are preserved. Metrics are neither interpreted nor normalized:
zero climb timing, ratings, disagreements, break descriptions, positions and all
timestamps survive unchanged. Decoded labels are added only to the timeline view;
raw numeric codes and rows remain intact. Missing quantity is null with
quantityPresent=false; an explicit zero remains zero. Unknown codes, extra columns
and malformed rows retain their raw data and warnings. An unexpected whole timeline
shape is retained with a report error. Failed metrics/timeline calls do not discard
successful sibling results or stop other reports/matches.

`separate_team_evidence(historical, current_event)` optionally returns:

```text
{
  teamNumber: ...,
  historical: <deep copy of the existing Phase 4 team object>,
  currentEvent: <deep copy of the structure above>
}
```

It checks team numbers, performs no blending and is not used by main.py or the
Phase 5 payload builder. The standalone CLI does not fetch historical aggregates.

Notes are attached only when `note.match` equals the constructed full identity.
Tournament-name similarity, match number alone, and missing match fields are not
sufficient. Nonmatching notes from other tournaments/positions are not attached.
A notes-request failure is explicit; report-header and metrics notes survive.
Notes count and externalReports are never substituted for exact reportCount.

## Verified evidence and remaining boundaries

| Feature | Status | Evidence / limitation |
| --- | --- | --- |
| Event schedule | VERIFIED | GET `/v1/manager/matches/{tournamentKey}`; live Orange County array with team1–team6 slots. |
| Qualification identity | VERIFIED | Live QM6 has matchType 0, matchNumber 6, 7447 in team2; verified supplied identity is `2026caoec_qm6_1`. Mapping uses positions 0–5 for red1–blue3. |
| Other numeric match types | NOT VERIFIED | Type 1 exists in the live schedule, but its identity prefix/format was not supplied or observed in the available notes. No guessed requests sent. These matches have null identity/count plus errors. |
| Individual scout reports / UUIDs | VERIFIED | GET `/v1/analysis/scoutreports/match/{matchIdentity}`; each report UUID used directly for detail requests. |
| Exact team-match report count | VERIFIED | Number of returned report objects; QM6 returned 2 in the live validation. Does not count inaccessible or not-yet-submitted observations. |
| Scouter identity/source team/startTime | VERIFIED | Preserved in headerRaw; live QM6 source teams 7447 and 5137 remained separate. |
| Metrics and autoPath | VERIFIED | GET `/v1/analysis/metrics/scoutreport/{reportUuid}`; live QM6 metrics contain autoPath and timeStamp. Raw values retained. |
| Timeline endpoint | VERIFIED | GET `/v1/analysis/timeline/scoutreport/{reportUuid}`; both live QM6 reports returned 11 rows. |
| Event/location enums | VERIFIED | Frontend meanings explicitly supplied as verified in the Phase 6B request; offline tests cover all 14 events and 9 locations. Not independently reverse-engineered in this phase. |
| Relevant notes | VERIFIED | GET `/v1/analysis/notes/team/{teamNumber}`; live note.match is a full identity string; exact-match filtering tested. |
| Exact freshness/update delay | NOT VERIFIED | No timed submission experiment performed. |
| Broader externalReports semantics | NOT VERIFIED | Raw field only; never total reports. |
| Category/breakdown sample denominators | NOT VERIFIED | No inference from percentages. |
| Tournament-source setting scope | NOT VERIFIED | No setting changes or scope experiment in Phase 6B. |
| Historical/current-event weighting | NOT VERIFIED | Deferred to Phase 6C; no strategy integration. |

## Live validation — 2026-10-03

Authorized GET-only validation for tournament `2026caoec`, team 7447 succeeded
for all 12 qualification matches: 19 report headers and their metrics/timelines
were retrieved. The event schedule contained 89 total entries and 14 team matches.
The other two team entries have unverified matchType 1 identities and remain
explicitly unresolved. CLI exit code 2 correctly reports this partial coverage.

QM6 `2026caoec_qm6_1`: 2 reports, both metrics requests successful, both timelines
11 rows, both auto paths and metric timestamps present. No endpoint request errors
occurred in the supported matches. This is live proof of the qualification path,
not full playoff coverage or proof of ingestion freshness.

Private live samples are only under ignored `output/current_event/`, including
the final combined event file and preliminary validation responses. They contain
scouting notes/identifiers; do not commit or share them without review.

Next needed evidence: frontend matchType-to-identity mapping or a captured type-1
scoutreports identity tied to its schedule slot. Do not assume a playoff prefix.

## Collection update — 2026-10-29: elimination identities verified

This supersedes the earlier unverified type-1 limitation for **new retrievals**.
Read-only inspection of the deployed `https://dashboard.lovat.app/main.dart.js`
confirmed `B.hM=[B.Bk,B.bP4]`, with `B.Bk=new A.lt(0,"qualifier")` and
`B.bP4=new A.lt(1,"elimination")`. `j8` returns `qm` for 0 and `em` for 1.
The schedule renderer `A.aZA` constructs all six identities as
`tournament + "_" + j8(type) + matchNumber + "_" + position`, positions 0–5.
The downloaded public script SHA-256 was
`76182aa1af8ff3ce6c5008abf2e7903f4023dbdae1a96a8ad70fc0f822d997e0`.

Verified read-only report requests for `2026casan1_em4_3` (1538) and
`2026caoec_em1_1` returned empty arrays. This proves the requests work, not that
playoff scouting exists for these slots. A separate live schedule read timed out;
it was not treated as an empty schedule. No source settings were changed.

The collector now requests qualification and elimination reports equally, even
when schedule flags or external-report counts are zero. Unknown future match types
still produce an explicit limitation. Empty returned reports, failed requests,
and unknown identities remain distinct. No averages, weights, report selection,
or automatic preference for playoff performance were added. Existing saved runs
are unchanged and can still contain the older unresolved entries.
