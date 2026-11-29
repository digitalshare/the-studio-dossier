# Stage-4 screens: design notes (editor)

Revision reviewed: 86091d03acdd0e160bdaa4fd4a7506e4d4acd0b6 (WI-4.4). Widths 375x812 and
1440x900. Data: a crafted corpus (`screens_s4.py gen`) and the sample corpus. Examples are in
`shots-stage4/`.

## Must fix (coherence and clear states)

- **D1. Evidence screen, Executives: the sources line is missing.** Every other card and
  evidence section with origins says "N independent source(s): ...", and the Executives card
  on the dossier does too. The Executives evidence section does not. `executivesEvidence` in
  `views/evidence.js` never calls `independence(field)`. Seen on lantern-works.test, where
  the API sends `executives.origins = ["lantern-works.test"]`.
- **D2. Unknown investors with single-source names contradicts itself.** The dossier card says
  "Not found in the sources read" and, directly below, "Named by a single source, so not
  listed: Solitary Signal Partners, Lone Meadow Capital." Names were found; none qualifies.
  When candidates exist and no name is a member, say that no name meets the rule yet, and
  keep "Not found in the sources read" for the case with no candidates.
  (`shots-stage4/phone-2a-dossier-solo-only.png`.)
- **D3. The field-level sources line on Investors (and Executives) reads as if it counted for
  each name.** Lantern Works shows "3 independent sources: ..." over 13 investors, 12 of
  which have one source, lantern-works.test. The three are the union over all members. Word
  it as such for these two fields (for example "Sources across all listed names: ..."), or
  give the count per name. The same applies to both screens.

## Should fix (polish, not blocking on their own)

- D4. The badge "source <host>" is lower-case next to "Company site" and "via Nimble", and
  "source" is easy to read as the link's host. "Origin: <host>" says what it is.
- D5. Contested six-field cards put the sources line between the value and "Sources
  disagree". In stage 3 the disagreement note came right under the value; keep it there.
- D6. In the Executives card the sources line sits tight against the first title heading.
  Give it the same space as the title rows.
- D7. Investors evidence mixes members and unlisted names (rank order of first appearance).
  Listing members first would match the dossier card.
- D8. 13 investors make a 6,179 px phone page, mostly the same three badges repeated. It
  stays readable and does not scroll sideways. A more compact member row would present
  better.
- D9. "Named by a single source" / "Named by one source" also covers a name on several
  pages that share one origin. "one independent source" is exact.

## Checked and fine

- No horizontal scroll, console error, request to another origin, unnamed control or
  unlabelled input, and no AA contrast failure, on the crafted states (24 shots) and on
  `screens_review.py` (66 shots, automated only; not looked at one by one this time).
- Keyboard: Tab reaches all 27 controls of the longest dossier in document order, each with
  a focus ring, at both widths.
- Test ids: on list, contested, and dossier and evidence of three sample companies, the sets
  in a stage-3 service (8e7eedf) and in this revision are identical at both widths. No test
  id names investors, executives or origins.
- Contested lists a six-field contest only (the crafted company also has contested
  executives).
- Building says "Researching…", a failed first build says "No source could be reached yet",
  including the Investors card.
- Long origin hosts and a long investor name wrap; the long-host badge becomes two lines at
  both widths.
- Against stage 3, the only web changes are X1-X4 (reviewed at df65494; unchanged through
  fde764d) and the additive WI-4.4 diff. Answer differences between the two services on the
  sample corpus come from stage-4 rules (for example the lookalike
  ostrava-mobility-group.test is no longer "Company site").
- There are no history or feed screens in the app (routes: sign in, sign up, list, dossier,
  evidence, contested), so none were reviewed.

## Reproduce

    python screens_s4.py gen NEW_CORPUS                      # then serve it with the mock
    python screens_s4.py shoot NEW_OUT --service S --mock M
    python screens_s4.py compare NEW_OUT2 --service S4 --old S3 --mock M   # sample corpus

`shoot` fails today on D1 only ("4 independence lines for 5 fields" on lantern-works
evidence, both widths).

## Re-review at 737e8b0 (clean clone; crafted states and sample comparison, 375 and 1440)

D1-D9 all fixed as asked: D1 Executives evidence has its sources line; D2 "No name meets the rule yet." with
the unlisted names below, and "Not found" only with no candidates; D3 "N independent sources across all
listed names: ..." on both screens, and per-name lines for members; D4 "Origin: <host>"; D5 "Sources disagree"
directly under the value; D6 space under the Executives line; D7 members before unlisted names on the evidence
screen; D8 compact investor rows, phone page for 13 investors 5,016 px (was 6,179), 3,314 px on desktop;
D9 "Named by one independent source, so not listed".
Automated: shoot 0 failures (24 shots), test-id sets identical to stage 3, no scroll, console error, outside
request, contrast failure; Tab reaches 27/27 controls with focus rings; UI note probes 0 failed;
screens_review 66 shots 0 automated failures. I viewed the lantern dossier (desktop) and evidence (desktop)
and solo-only (phone); the other shots I did not view.
Open nits (not blocking): a member's compact row has no quoted excerpt on the dossier any more.
