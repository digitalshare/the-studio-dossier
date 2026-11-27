# Stage-2 oracle: sample corpus

Owner: script-supervisor, with its own checker. Per company and epoch: every candidate per field, the value the selection rule picks, and the status. The full data is in `oracle-sample-s2.json`.

Method: evidence is the BROWSER text of every searchable page, plus every page cited by the nimble research answer, searchable or not. The mock answers one claim per field (the first entry). One candidate per (field, page, value) (B-02); whole sentences of at most 500 characters; stage-1 Appendix A. Kind and Published come from the page header, with the stage-2 defaults. No sample page has disclosure controls.

## Cross-check with key.json expected["2"]

expected["2"] exists for ashgrove-solar, corvid-security, halvorsen-robotics, mosaic-freight, pemberton-analytics and windrush-bakery. **All 72 selected values (6 companies x 2 epochs x 6 fields) match, with no disagreement.** That key gives only the selected value, so candidate sets and statuses rest on this checker alone, as do the other six companies. I did not read expected keys "3" or "4", or the `supports` list.

## Summary

`browser-only` = candidates the served (static) text of that page doesn't support. `static-only` = (page, value) pairs only the static text supports; these must NOT appear. `hidden` = candidates on research-cited pages that no search returns.

| company | ep | known / contested / unknown | candidates | evidence pages (hidden) | browser-only | hidden | static-only traps |
|---|---|---|---|---|---|---|---|
| ashgrove-solar | 0 | 5 / 0 / 1 | 7 | 15 (0) | 0 | 0 | 0 |
| ashgrove-solar | 1 | 5 / 0 / 1 | 7 | 15 (0) | 0 | 0 | 0 |
| brightwater-labs | 0 | 5 / 1 / 0 | 8 | 19 (1) | 0 | 1 | 0 |
| brightwater-labs | 1 | 5 / 1 / 0 | 9 | 20 (1) | 0 | 1 | 0 |
| corvid-security | 0 | 5 / 1 / 0 | 8 | 15 (1) | 0 | 1 | 0 |
| corvid-security | 1 | 5 / 1 / 0 | 8 | 15 (1) | 0 | 1 | 0 |
| ferncliff-foods | 0 | 4 / 1 / 1 | 9 | 21 (1) | 1 | 1 | 1 |
| ferncliff-foods | 1 | 4 / 1 / 1 | 8 | 20 (1) | 1 | 1 | 1 |
| halvorsen-robotics | 0 | 5 / 1 / 0 | 8 | 15 (1) | 0 | 1 | 0 |
| halvorsen-robotics | 1 | 5 / 1 / 0 | 9 | 16 (1) | 0 | 1 | 0 |
| larkspur-health | 0 | 6 / 0 / 0 | 10 | 19 (1) | 1 | 1 | 1 |
| larkspur-health | 1 | 6 / 0 / 0 | 10 | 20 (1) | 1 | 1 | 1 |
| mosaic-freight | 0 | 5 / 1 / 0 | 9 | 12 (0) | 0 | 0 | 0 |
| mosaic-freight | 1 | 5 / 1 / 0 | 9 | 12 (0) | 0 | 0 | 0 |
| ostrava-mobility | 0 | 5 / 1 / 0 | 8 | 18 (0) | 1 | 0 | 1 |
| ostrava-mobility | 1 | 4 / 2 / 0 | 9 | 19 (0) | 1 | 0 | 1 |
| pemberton-analytics | 0 | 5 / 1 / 0 | 7 | 13 (1) | 0 | 1 | 0 |
| pemberton-analytics | 1 | 5 / 1 / 0 | 7 | 13 (1) | 0 | 1 | 0 |
| quillmate | 0 | 5 / 0 / 1 | 8 | 17 (1) | 1 | 1 | 1 |
| quillmate | 1 | 5 / 0 / 1 | 9 | 18 (1) | 1 | 1 | 1 |
| tidemark-energy | 0 | 5 / 1 / 0 | 10 | 21 (0) | 0 | 0 | 0 |
| tidemark-energy | 1 | 5 / 1 / 0 | 10 | 22 (0) | 0 | 0 | 0 |
| windrush-bakery | 0 | 6 / 0 / 0 | 9 | 15 (1) | 0 | 1 | 0 |
| windrush-bakery | 1 | 6 / 0 / 0 | 9 | 15 (1) | 0 | 1 | 0 |
| **total** | 0 | 61 / 8 / 3 | 101 | 200 (8) | 4 | 8 | 4 |
| **total** | 1 | 60 / 9 / 3 | 104 | 205 (8) | 4 | 8 | 4 |

## Contested fields (selected value first)

| company | ep | field | selected (kind, published) | other values (best kind) |
|---|---|---|---|---|
| brightwater-labs | 0 | headcount_range | **1001-5000** (aggregator, 2026-01-03T09:30:00Z) | 51-200 (aggregator) |
| brightwater-labs | 1 | headcount_range | **1001-5000** (aggregator, 2026-01-03T09:30:00Z) | 51-200 (aggregator) |
| corvid-security | 0 | legal_name | **Corvid Security Inc.** (own, no date) | Corvid Security Holdings Inc. (aggregator) |
| corvid-security | 1 | legal_name | **Corvid Security Inc.** (own, no date) | Corvid Security Holdings Inc. (aggregator) |
| ferncliff-foods | 0 | founded_year | **2015** (own, 2026-01-13T15:45:00Z) | 2013 (news) |
| ferncliff-foods | 1 | founded_year | **2015** (own, 2026-01-13T15:45:00Z) | 2013 (news) |
| halvorsen-robotics | 0 | hq_city | **Valencia** (own, no date) | Utrecht (aggregator) |
| halvorsen-robotics | 1 | hq_city | **Valencia** (own, no date) | Utrecht (aggregator) |
| mosaic-freight | 0 | funding_total | **27000000** (news, 2026-01-28T10:00:00Z) | 30000000 (news) |
| mosaic-freight | 1 | funding_total | **27000000** (news, 2026-01-28T10:00:00Z) | 30000000 (news) |
| ostrava-mobility | 0 | ceo | **Elena Brennan** (own, 2026-01-17T15:45:00Z) | Leila Varga (own) |
| ostrava-mobility | 1 | ceo | **Elena Brennan** (own, 2026-01-17T15:45:00Z) | Leila Varga (own) |
| ostrava-mobility | 1 | funding_total | **76500000** (news, 2026-03-07T14:00:00Z) | 71500000 (news) |
| pemberton-analytics | 0 | ceo | **Nadia Varga** (own, no date) | Priya Mensah (news) |
| pemberton-analytics | 1 | ceo | **Nadia Varga** (own, no date) | Priya Mensah (news) |
| tidemark-energy | 0 | headcount_range | **501-1000** (own, no date) | 201-500 (aggregator) |
| tidemark-energy | 1 | headcount_range | **501-1000** (own, no date) | 201-500 (aggregator) |

## Unknown fields

- ashgrove-solar epoch 0: hq_city
- ashgrove-solar epoch 1: funding_total
- ferncliff-foods epoch 0: hq_city
- ferncliff-foods epoch 1: hq_city
- quillmate epoch 0: ceo
- quillmate epoch 1: ceo

## Static-only traps (must not become candidates)

| company | ep | field | page | value in static text only |
|---|---|---|---|---|
| ferncliff-foods | 0 | ceo | https://ferncliff-foods.test/team | Ingrid Brennan |
| ferncliff-foods | 1 | ceo | https://ferncliff-foods.test/team | Ingrid Brennan |
| larkspur-health | 0 | hq_city | https://larkspur-health.test/about | Austin |
| larkspur-health | 1 | hq_city | https://larkspur-health.test/about | Austin |
| ostrava-mobility | 0 | legal_name | https://ostrava-mobility.test/company | Ostrava Mobility Holdings s.r.o. |
| ostrava-mobility | 1 | legal_name | https://ostrava-mobility.test/company | Ostrava Mobility Holdings s.r.o. |
| quillmate | 0 | hq_city | https://quillmate.test/about | Brno |
| quillmate | 1 | hq_city | https://quillmate.test/about | Brno |

## Note on stage 1

Stage-2 statuses differ from the stage-1 oracle where the browser text changes what a page supports, and where research-cited pages add support beyond the cited sentence. Compare stage-2 builds only with this file.
