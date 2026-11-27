# Economy floor, stage 2, sample corpus

Computed from the stage-2 oracle and the discovery searches of the stage-1 floor (same mock ranking, provider nimble, sample traits). Refused and 429 calls cost 0. A refresh has the same floor as a fresh build: under B-06 every candidate must be gathered again.

## Floors

- **F (forced, conforming):** the one domain search plus the fewest further lite searches that reach every searchable page (chosen with hindsight), one research run (25, needed in every build), and one browser read of EVERY evidence page. F-k reads through kernel at 1 a page; F-n through Nimble render at 3.
- **K (candidate pages only, unattainable):** as F but reads only the pages that hold a candidate, known in advance. It gives complete candidates, citations, values and statuses. No real build knows which pages those are.
- **S (score only, unattainable and NOT conforming):** reads only enough pages that each field's selected value and status come out right, ignoring complete candidates and citations. The figure shown is reads only: add discovery and research.

| company | ep | evidence pages | candidate pages | searches | F-k | F-n | F-n fits 80? | K-k | K-n | S reads |
|---|---|---|---|---|---|---|---|---|---|---|
| ashgrove-solar | 0 | 15 | 4 | 3 | 43 | 73 | yes | 32 | 40 | 4 |
| ashgrove-solar | 1 | 15 | 4 | 3 | 43 | 73 | yes | 32 | 40 | 3 |
| brightwater-labs | 0 | 19 | 7 | 4 | 48 | 86 | **NO** | 36 | 50 | 6 |
| brightwater-labs | 1 | 20 | 8 | 4 | 49 | 89 | **NO** | 37 | 53 | 7 |
| corvid-security | 0 | 15 | 5 | 3 | 43 | 73 | yes | 33 | 43 | 5 |
| corvid-security | 1 | 15 | 5 | 3 | 43 | 73 | yes | 33 | 43 | 5 |
| ferncliff-foods | 0 | 21 | 6 | 4 | 50 | 92 | **NO** | 35 | 47 | 5 |
| ferncliff-foods | 1 | 20 | 5 | 3 | 48 | 88 | **NO** | 33 | 43 | 5 |
| halvorsen-robotics | 0 | 15 | 6 | 2 | 42 | 72 | yes | 33 | 45 | 6 |
| halvorsen-robotics | 1 | 16 | 7 | 2 | 43 | 75 | yes | 34 | 48 | 6 |
| larkspur-health | 0 | 19 | 8 | 2 | 46 | 84 | **NO** | 35 | 51 | 5 |
| larkspur-health | 1 | 20 | 8 | 3 | 48 | 88 | **NO** | 36 | 52 | 5 |
| mosaic-freight | 0 | 12 | 5 | 2 | 39 | 63 | yes | 32 | 42 | 5 |
| mosaic-freight | 1 | 12 | 5 | 2 | 39 | 63 | yes | 32 | 42 | 5 |
| ostrava-mobility | 0 | 18 | 5 | 3 | 46 | 82 | **NO** | 33 | 43 | 5 |
| ostrava-mobility | 1 | 19 | 6 | 3 | 47 | 85 | **NO** | 34 | 46 | 6 |
| pemberton-analytics | 0 | 13 | 5 | 2 | 40 | 66 | yes | 32 | 42 | 5 |
| pemberton-analytics | 1 | 13 | 5 | 2 | 40 | 66 | yes | 32 | 42 | 5 |
| quillmate | 0 | 17 | 7 | 2 | 44 | 78 | yes | 34 | 48 | 5 |
| quillmate | 1 | 18 | 8 | 2 | 45 | 81 | **NO** | 35 | 51 | 5 |
| tidemark-energy | 0 | 21 | 9 | 5 | 51 | 93 | **NO** | 39 | 57 | 6 |
| tidemark-energy | 1 | 22 | 9 | 7 | 54 | 98 | **NO** | 41 | 59 | 6 |
| windrush-bakery | 0 | 15 | 6 | 3 | 43 | 73 | yes | 34 | 46 | 6 |
| windrush-bakery | 1 | 15 | 6 | 3 | 43 | 73 | yes | 34 | 46 | 6 |

## Totals (12 companies)

A correct field here is a known or contested field with the right selected value and status. The sample has 69 per epoch; correct unknowns are not counted.

| epoch | F-k | per field | F-n (uncapped) | per field | F-n capped at 80 | K-k | K-n | per field |
|---|---|---|---|---|---|---|---|---|
| 0 | 535 | 7.75 | 935 | 13.55 | 898 | 408 | 554 | 8.03 |
| 1 | 542 | 7.86 | 952 | 13.80 | 903 | 413 | 565 | 8.19 |

## What this means

- **Nimble render alone cannot read all the evidence within 80 units** for 11 of 24 company-epochs: brightwater-labs e0 (86; at most 17 of 19 pages); brightwater-labs e1 (89; at most 17 of 20 pages); ferncliff-foods e0 (92; at most 17 of 21 pages); ferncliff-foods e1 (88; at most 17 of 20 pages); larkspur-health e0 (84; at most 17 of 19 pages); larkspur-health e1 (88; at most 17 of 20 pages); ostrava-mobility e0 (82; at most 17 of 18 pages); ostrava-mobility e1 (85; at most 17 of 19 pages); quillmate e1 (81; at most 17 of 18 pages); tidemark-energy e0 (93; at most 16 of 21 pages); tidemark-energy e1 (98; at most 16 of 22 pages). On that route a build must order its reads well and may finish with incomplete candidates (B-19).
- With kernel every sample company fits well inside 80. Kernel is optional and absent live, so the Nimble-only path must still work.
- Stage 2 costs several times the stage-1 floor. Research is needed in every build, and every evidence page needs a browser read.
- A real build can't know when it has found every page, so it also pays for searches that find nothing new. Failed reads cost nothing; lost calls cost.
- Tidemark: the query pool reaches all but one searchable page in each epoch, so its F figures leave that page's discovery uncosted (its read is counted). A real policy may never find it.
- The discovery counts come from hindsight queries. Don't copy them into product code or tune to the sample.
