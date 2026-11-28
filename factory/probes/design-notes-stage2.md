# Stage-2 screen review (editor)

## Status at fda5df3 (accepted)

- **N1 fixed:** "Researching..." during a first build, "Not researched yet" after a failed first
  build, "Not found in the sources read" once a build has completed (also while refreshing and
  after a failed refresh). `probe_ui_notes.py`; shots `fda5df3-phone-27-dossier-building.png`,
  `fda5df3-desktop-22-dossier-failed.png`.
- **N2 fixed:** 12 px between the evidence header and its paragraph. `fda5df3-phone-30-evidence.png`.
- **N3 fixed:** the selected pill has a check mark, border and colour. `fda5df3-phone-40-contested.png`.
- **N4 fixed:** dossier citations use the evidence screen's order and words.
- **N5 open**, optional, accepted by the producer as a known minor gap.

The sections below are the review as first written, against 547192f.

Revision 547192f, 375x812 and 1440x900, 66 full-page screenshots (`screens_review.py`) against
`factory/ledger/stage-2-screens-checklist.md`. All screenshots are in
`band-work/editor-scratch/shots-547192f-b/`; the ones the notes name are copied to `shots-stage2/`.

Automatic checks (scroll, console errors, other origins, labels, focus, contrast): 0 failures.
`probe_ui.py` 11/11 (including the B-21 browser upgrade), `probe_ui_edges.py` 32/32 (231
dossiers on list and contested, hostile and long web text, failed reads with retry, 401).

Seen and good: one header, type scale and control style on every route; value and status lead
each field; known, unknown, contested, building, failed, refused and uncertain differ by word,
symbol and colour; quoted citations sit under their values; two columns on desktop, one on
phone; loading, empty and not-found states are deliberate; people-first values.

Re-checked on 4aae3e4 (the stage-2 head): the same probes pass (`probe_ui.py` 11/11,
edges 32/32, `probe_ui_late.py` 8/8, 66 new screenshots with 0 automatic failures in
`editor-scratch/shots-4aae3e4/`). N1 and N2 are still present.

## To fix

- **N1 (S2-053, S2-054, R2.8/R2.17). A false statement while building and after a failed first
  build.** All six fields say "Not found in the sources read". During a first build nothing has
  finished being read; after a failed first build no source was reached, and the header on the
  same screen says so ("could not reach any source, so nothing is known yet").
  Reproduce: research a domain with delayed providers; research one with every provider faulted.
  Shots: `547192f-phone-27-dossier-building.png`, `547192f-phone-22-dossier-failed.png`
  (same on desktop). Expected: wording that fits the state when `researched_at` is null, for
  example "Researching..." while building and "Not researched yet" when failed. Keep
  `data-status="unknown"`. "Not found in the sources read" stays right after a ready build.
  Cause: `views/dossier.js` `fieldCard` picks the text from the value alone.
- **N2 (G2, spacing). Evidence header at 375 px:** the "Back to the dossier" button touches the
  paragraph under it (no gap). Shot: `547192f-phone-30-evidence.png`.

## Optional (not required for acceptance)

- N3 (R4.4): on `/contested` every value pill looks the same; only the grey "Selected:" line
  says which one is selected, and it is quieter than the pills. Shot:
  `547192f-phone-40-contested.png`.
- N4: dossier citations order the badges provider then kind and say nothing when there is no
  publication date; evidence orders them kind then provider and says "no publication date".
- N5: `/login` opened with a revoked token still in the browser shows "Signed in as ..." above
  the sign-in form. Signing in works.
