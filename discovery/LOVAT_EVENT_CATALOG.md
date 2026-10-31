# Verified Lovat event catalog

Verified 2026-10-30 using read-only requests. No setting changes or OpenAI calls.

Source: https://dashboard.lovat.app/main.dart.js
SHA256: `76182aa1af8ff3ce6c5008abf2e7903f4023dbdae1a96a8ad70fc0f822d997e0`

The frontend’s `wY` builds `filter` with the empty string and calls
`a.hw(0,"/v1/manager/tournaments",l)`. Its `hw` GET transport builds the URL query;
`d_` delegates to `hw`. The response parser reads `tournaments` and `count`.
Its `aur` item parser reads `key`, `name`, and `date`.

Executed exact request: `GET https://api.lovat.app/v1/manager/tournaments?filter=`.
Returned 1,038 objects; declared count 1,038. All returned identities passed local
validation. Response also supplies `seasonYear`, `startDate`, `endDate`, `timezone`,
`location`, and other fields. The cache allowlists only identity/calendar metadata.
359 entries supplied valid full date ranges; 679 did not supply full ranges.
The latter are never represented as complete ranges or inferred end dates.

Known entries confirmed by this response:

| Key | Name | Supplied calendar dates |
| --- | --- | --- |
| 2026cabl | Beach Blitz presented by the Gene Haas Foundation | Oct 30 – Nov 1, 2026 |
| 2026caoec | CA District Orange County Event | Apr 2–4, 2026 |
| 2026casgv | CA District San Gabriel Valley Event | Mar 27–29, 2026 |
| 2026casan1 | Stay Classy Classic | Oct 24–25, 2026 |
| 2025cabl | Beach Blitz presented by the Gene Haas Foundation | Listed date Oct 31, 2025; range absent |

No pagination or undocumented filters were invented. If a future response reports
more rows than it returns, or rows are omitted for invalid identity, the UI labels
the catalog incomplete. Empty/malformed responses do not erase the last-good cache.
No claim is made about events not returned or live schedule/scouting availability.

`isParticipant` is not used to infer Ronin participation. Catalog refresh does not
call the source-selection endpoint or alter which tournaments feed scouting.
Public frontend bundle and response samples remain outside tracked source files.
