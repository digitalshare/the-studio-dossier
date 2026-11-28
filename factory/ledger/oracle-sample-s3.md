# Stage-3 oracle: sample corpus

Owner: script-supervisor, with its own checker (independent of the product code). Full data is in `oracle-sample-s3.json`: for each company the two builds (fields with true_from, learned_at, status, candidates, citations, and the page versions), the history, the feed entries, and /values answers.

Method: as the stage-2 oracle (every searchable page plus research-cited pages, browser text, B-02, stage-1 Appendix A), plus executives by the ceo rule with each title's phrases. Two builds: epoch 0 at 2026-03-01T09:00:00+00:00, then a refresh in epoch 1 at 2026-05-01T09:00:00+00:00. true_from is the page's Effective date, else the UTC date of Published. It assumes G-01 and G-05, and that every evidence page is read, which Nimble render can't do within 80 units for some companies. Providers are left out.

`values_by_as_of[t]` lists, for what is known at t, the answer at each probe date where it changes (every interval edge, the day before each, 2026-03-01 and 2026-05-01). Each answer holds until the next listed date.

## Cross-check with key.json expected["3"]

expected["3"] exists for 6 of the 12 companies. **All 84 current values (6 companies x 2 epochs x 7 fields) match.** That key gives only current values. true_from, learned_at, statuses, candidates, history, feed and /values rest on this checker alone. I did not read expected key "4" or the `supports` list.

## Summary

| company | ep | known / contested / unknown (7 fields) | executives | executives candidates | pages holding them |
|---|---|---|---|---|---|
| ashgrove-solar | 0 | 6 / 0 / 1 | known | 2 | 1 |
| ashgrove-solar | 1 | 6 / 0 / 1 | known | 2 | 1 |
| brightwater-labs | 0 | 6 / 1 / 0 | known | 1 | 1 |
| brightwater-labs | 1 | 6 / 1 / 0 | known | 1 | 1 |
| corvid-security | 0 | 6 / 1 / 0 | known | 2 | 1 |
| corvid-security | 1 | 6 / 1 / 0 | known | 2 | 1 |
| ferncliff-foods | 0 | 5 / 1 / 1 | known | 4 | 2 |
| ferncliff-foods | 1 | 5 / 1 / 1 | known | 4 | 2 |
| halvorsen-robotics | 0 | 6 / 1 / 0 | known | 1 | 1 |
| halvorsen-robotics | 1 | 6 / 1 / 0 | known | 1 | 1 |
| larkspur-health | 0 | 7 / 0 / 0 | known | 3 | 2 |
| larkspur-health | 1 | 7 / 0 / 0 | known | 3 | 2 |
| mosaic-freight | 0 | 6 / 1 / 0 | known | 1 | 1 |
| mosaic-freight | 1 | 6 / 1 / 0 | known | 1 | 1 |
| ostrava-mobility | 0 | 5 / 2 / 0 | contested | 3 | 2 |
| ostrava-mobility | 1 | 4 / 3 / 0 | contested | 3 | 2 |
| pemberton-analytics | 0 | 6 / 1 / 0 | known | 3 | 1 |
| pemberton-analytics | 1 | 6 / 1 / 0 | known | 3 | 1 |
| quillmate | 0 | 6 / 0 / 1 | known | 3 | 1 |
| quillmate | 1 | 6 / 0 / 1 | known | 3 | 1 |
| tidemark-energy | 0 | 5 / 2 / 0 | contested | 4 | 3 |
| tidemark-energy | 1 | 5 / 2 / 0 | contested | 4 | 3 |
| windrush-bakery | 0 | 7 / 0 / 0 | known | 1 | 1 |
| windrush-bakery | 1 | 7 / 0 / 0 | known | 1 | 1 |

Totals: epoch 0 71 / 10 / 3; epoch 1 70 / 11 / 3.

## Feed after the refresh (11 entries)

In field order within each company. The order between companies depends on which build ends first.

| company | field | type | from | to | new true_from |
|---|---|---|---|---|---|
| ashgrove-solar | hq_city | change | — | Cork | 2026-03-14 |
| ashgrove-solar | funding_total | change | 21500000 | — | null |
| brightwater-labs | funding_total | correction | 48500000 | 42500000 | 2025-10-16 |
| brightwater-labs | executives | correction | cto: Dmitri Drummond | cto: Idris Jessop | 2022-10-03 |
| halvorsen-robotics | ceo | change | Priya Dalton | Marcus Abbott | 2026-03-17 |
| mosaic-freight | headcount_range | change | 201-500 | 11-50 | 2026-04-11 |
| ostrava-mobility | funding_total | change | 71500000 | 76500000 | 2026-03-07 |
| pemberton-analytics | hq_city | change | Galway | Leeds | 2026-04-18 |
| quillmate | executives | change | cfo: Mateo Jessop; coo: Rowan Carrick; cto: Selma Ingram | cfo: Tobias Carrick; coo: Rowan Carrick; cto: Selma Ingram | 2026-04-24 |
| tidemark-energy | founded_year | correction | 2018 | 2017 | 2025-08-02 |
| tidemark-energy | executives | change | cfo: Anika Garrow; coo: Mirela Beaumont; cto: Rowan Kerrigan | cfo: Anika Aldridge; coo: Mirela Beaumont; cto: Rowan Kerrigan | 2023-02-23 |

## What the sample does and doesn't exercise

- Between the epochs, 10 pages that both builds read change their candidates or true_from, and 1 page with candidates is gone in epoch 1 (its version keeps holding in /values).
- No page loses all its candidates while still being served, so empty versions (S3-068) need a scratch corpus.
- It doesn't cover equal build times, a null-dated later version, a failed build, or a value that disappears and returns. Those need scratch probes.
