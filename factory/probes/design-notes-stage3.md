# Stage-3 screen review (editor), 8e7eedf

Executives on the dossier and evidence screens at 375x812 and 1440x900. `screens_exec.py`
takes 16 shots of the states (in `editor-scratch/shots-8e7eedf-exec/`; I looked at the 375 px
ones for most-candidates, researching, failed first build and none found (dossier and
evidence), and at both widths for the most-candidates dossier and evidence). No overflow, no
executives test id, no page error. `screens_review.py`: 66 shots, 0 automatic failures (I
looked at the list and contested screens from that set).

Good: the card follows the stage-2 design (chip, quoted source, link, badges, date), spans both
columns, groups by title, and researching, failed, nothing-found, known and contested differ.
/contested keeps to the six fields.

## Open, none blocking

- X1: on the evidence screen of a failed first build the six fields say "No source supports a
  value for this field." and executives "No source names one.", though no source was reached.
  Same kind of statement as stage-2 note N1, which was fixed on the dossier screen only; the
  six-field text is carried over from stage 2, where I missed it.
  Shot `8e7eedf-phone-05-evidence-failed-first.png`.
- X2: a contested executives card says "on at least one title" and does not mark which one on
  the dossier screen (evidence shows both names). Shot `8e7eedf-phone-01-dossier-most.png`.
- X3: with a completed build, an empty title says "Not found yet" while the six fields say
  "Not found in the sources read". Shot `8e7eedf-phone-06-dossier-none-found.png`.
- X4: no space between the "Executives" row and the first title heading.
  Shot `8e7eedf-phone-08-dossier-researching.png`.
- N5 (stage 2) is still open.
