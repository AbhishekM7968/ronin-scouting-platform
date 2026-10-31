# Phase 9 responsive interface

One Python web interface serves phones, tablets and computers. Scout Hub is the
member entry; the existing Strategy Center remains the desktop-first workspace.
There is no separate mobile application or separate strategy implementation.

## Adaptation implemented

- Scout Hub keeps pit and match collection actions prominent. Two desktop columns
  become one on phones, with readable labels and 48px-or-larger primary controls.
- Lead support tools use two columns on tablets and one on phones. Long source
  descriptions and role navigation wrap rather than widen the page.
- Hardware lookup uses bounded `minmax(0,1fr)` tracks, with its action on a separate
  row when needed. The profile editor follows the facts on narrower screens.
  Photos and video frames fit their container; long source strings wrap.
- Preparation, match preview and preflight stack below 1000px where needed. The
  payment/approval panel stays intact and visible after coverage; no approval or
  cost disclosure is hidden. Six coverage panels remain grouped by alliance.
- The desktop matchup, primary-scorer gold, large robot controls and results
  hierarchy are retained. On phones, alliances stack and team controls remain
  touch-sized. The narrow-screen context header scrolls normally instead of
  covering the plan; each alliance keeps its three team buttons on one row.
  Robot assignments put metrics on their own row; comparison SVGs
  scale within their bounded columns. No values or tactical statements change.
- Existing native match selection remains the narrow-screen fallback. Desktop
  schedule and event-library windows retain bounded internal scrolling.
- Existing reduced-motion behavior is preserved. Actions do not depend on hover.

## Validation scope

Focused offline presentation regression tests were run by this implementation.
They check rendered content and protected strategy/report contracts, not physical
phone gestures. Full browser checks at 390px, 768px, 1366px and 1920px are recorded
in the Phase 9 report; do not infer iOS/Android installation, physical touch or
cross-browser compatibility from viewport screenshots.
