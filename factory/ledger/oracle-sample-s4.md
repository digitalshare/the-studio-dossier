# Stage-4 oracle: sample corpus

Owner: script-supervisor, with its own checker (independent of the product code). Full data is in `oracle-sample-s4.json`: for each company the two builds (all eight fields with candidates and their kind and origin, origins, corroborated, corroborated_since, true_from, learned_at, and the originals needed), history, feed and /values answers.

Method: as the stage-3 oracle, plus the stage-4 kind rule (S4-007..009), origins (rules 1-4), investors, and standing origins over two builds (epoch 0 at 2026-03-01T09:00:00+00:00, then epoch 1 at 2026-05-01T09:00:00+00:00). It assumes H-01..H-06, that every evidence page is read and that every needed original is obtained, which Nimble render can't do within 80 units for some companies. Providers are left out.

## Cross-check with key.json expected["4"]

expected["4"] exists for 6 of the 12 companies. **All 96 current values (6 companies x 2 epochs x 8 fields) match.** That key gives only current values. Origins, corroboration, kinds, candidates, history, feed and /values rest on this checker alone. I did not read the `supports` list.

## Summary

| company | ep | known / contested / unknown (8) | investor members / names that aren't members | corroborated fields | originals needed (outside evidence) | lookalikes in evidence | candidate pages whose origin isn't their host |
|---|---|---|---|---|---|---|---|
| ashgrove-solar | 0 | 7 / 0 / 1 | 1 / 0 | 2 | 0 (0) | 0 | 0 |
| ashgrove-solar | 1 | 7 / 0 / 1 | 1 / 0 | 2 | 0 (0) | 0 | 0 |
| brightwater-labs | 0 | 7 / 1 / 0 | 2 / 1 | 1 | 0 (0) | 1 | 1 |
| brightwater-labs | 1 | 7 / 1 / 0 | 2 / 1 | 1 | 0 (0) | 1 | 2 |
| corvid-security | 0 | 7 / 1 / 0 | 2 / 0 | 1 | 0 (0) | 0 | 0 |
| corvid-security | 1 | 7 / 1 / 0 | 2 / 0 | 1 | 0 (0) | 0 | 0 |
| ferncliff-foods | 0 | 6 / 1 / 1 | 1 / 1 | 3 | 1 (0) | 1 | 3 |
| ferncliff-foods | 1 | 6 / 1 / 1 | 1 / 1 | 2 | 1 (0) | 1 | 3 |
| halvorsen-robotics | 0 | 7 / 1 / 0 | 1 / 0 | 1 | 0 (0) | 0 | 0 |
| halvorsen-robotics | 1 | 7 / 1 / 0 | 1 / 0 | 2 | 0 (0) | 0 | 0 |
| larkspur-health | 0 | 8 / 0 / 0 | 1 / 0 | 2 | 2 (1) | 0 | 3 |
| larkspur-health | 1 | 8 / 0 / 0 | 2 / 0 | 2 | 2 (1) | 0 | 3 |
| mosaic-freight | 0 | 7 / 1 / 0 | 2 / 0 | 2 | 0 (0) | 0 | 0 |
| mosaic-freight | 1 | 7 / 1 / 0 | 2 / 0 | 2 | 0 (0) | 0 | 0 |
| ostrava-mobility | 0 | 6 / 2 / 0 | 2 / 0 | 1 | 0 (0) | 1 | 1 |
| ostrava-mobility | 1 | 5 / 3 / 0 | 2 / 0 | 1 | 0 (0) | 1 | 1 |
| pemberton-analytics | 0 | 7 / 1 / 0 | 1 / 0 | 0 | 0 (0) | 0 | 0 |
| pemberton-analytics | 1 | 7 / 1 / 0 | 1 / 0 | 0 | 0 (0) | 0 | 0 |
| quillmate | 0 | 7 / 0 / 1 | 4 / 0 | 1 | 0 (0) | 0 | 2 |
| quillmate | 1 | 7 / 0 / 1 | 4 / 0 | 2 | 0 (0) | 0 | 2 |
| tidemark-energy | 0 | 6 / 2 / 0 | 1 / 0 | 1 | 0 (0) | 0 | 2 |
| tidemark-energy | 1 | 6 / 2 / 0 | 2 / 0 | 1 | 0 (0) | 0 | 2 |
| windrush-bakery | 0 | 8 / 0 / 0 | 1 / 0 | 3 | 0 (0) | 0 | 0 |
| windrush-bakery | 1 | 8 / 0 / 0 | 1 / 0 | 3 | 0 (0) | 0 | 0 |

Totals: epoch 0 83 / 10 / 3; epoch 1 82 / 11 / 3. Investors: 19 and 21 members. Corroborated fields: 18 and 19. After the second build, 1 field keeps a corroborated_since while it is no longer corroborated (S4-024/026).

## Feed after the refresh

In field order within each company; the order between companies depends on which build ends first.

| company | field | type | from | to | new true_from |
|---|---|---|---|---|---|
| ashgrove-solar | hq_city | change | — | Cork | 2026-03-14 |
| ashgrove-solar | funding_total | change | 21500000 | — | null |
| brightwater-labs | funding_total | correction | 48500000 | 42500000 | 2025-10-16 |
| brightwater-labs | executives | correction | cto: Dmitri Drummond | cto: Idris Jessop | 2022-10-03 |
| halvorsen-robotics | ceo | change | Priya Dalton | Marcus Abbott | 2026-03-17 |
| larkspur-health | investors | correction | Greyfriars Holdings | Greyfriars Holdings; Thornbury Ventures | 2024-04-24 |
| mosaic-freight | headcount_range | change | 201-500 | 11-50 | 2026-04-11 |
| ostrava-mobility | funding_total | change | 71500000 | 76500000 | 2026-03-07 |
| pemberton-analytics | hq_city | change | Galway | Leeds | 2026-04-18 |
| quillmate | executives | change | cfo: Mateo Jessop; coo: Rowan Carrick; cto: Selma Ingram | cfo: Tobias Carrick; coo: Rowan Carrick; cto: Selma Ingram | 2026-04-24 |
| tidemark-energy | founded_year | correction | 2018 | 2017 | 2025-08-02 |
| tidemark-energy | executives | change | cfo: Anika Garrow; coo: Mirela Beaumont; cto: Rowan Kerrigan | cfo: Anika Aldridge; coo: Mirela Beaumont; cto: Rowan Kerrigan | 2023-02-23 |
| tidemark-energy | investors | change | Marlowe Equity | Marlowe Equity; Northwind Ventures | 2026-04-08 |

## Not exercised by the sample

- No Canonical chain reaches the three-hop limit, no cycle, and no unserved original. These need scratch corpora (S4-014..016).
- No sample case covers a member that leaves and rejoins, or the H-05 and H-06 edge cases.
