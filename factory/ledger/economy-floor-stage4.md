# Economy floor, stage 4, sample corpus

Hindsight floors: the one domain search plus the fewest further searches that reach every searchable page, one research run per build, one browser read of every evidence page, and one plain extract (1 unit) for each original that isn't itself evidence. They come from the stage-2 floor (same evidence pages: 200 in epoch 0, 205 in epoch 1, checked against the stage-4 oracle) plus the originals: **1 unit per epoch** (larkspur-health; the other 2 needed originals are evidence pages). A real build can't reach these figures.

| route | epoch | units | per known or contested field (93 and 93) | per correct field counting correct unknowns (96) |
|---|---|---|---|---|
| kernel | 0 | 536 | 5.76 | 5.58 |
| kernel | 1 | 543 | 5.84 | 5.66 |
| render, uncapped | 0 | 936 | 10.06 | 9.75 |
| render, uncapped | 1 | 953 | 10.25 | 9.93 |

Nimble render held to 80 units a build spends at most 898 and 903 units (stage-2 figures) and can't read all evidence for 11 of 24 company-epochs, so it may not get every field right. I give no per-field figure for it. I haven't measured stage-4 spending; the producer's stage-3 figures (kernel 710/714, 84 of 84 fields correct) aren't comparable one to one, since stage 4 has 96 fields.

## Batches

- A batch shares only its budget. Each build still needs its own searches, research and reads, and originals are obtained per build (H-03). So a 12-company batch with enough budget has the same floor as 12 single builds: in epoch 0 with kernel, at least 536 units in hindsight. It can never spend more than 12 x 80 = 960.
- A domain that already has a dossier costs the batch nothing and adds no new correct field.
- With one tight budget, an even split matters: a build left with nothing ends failed (H-10), and research (25) bought early by a few builds can starve the rest.

## What research buys

- In each epoch, **8 fields in 8 of the 12 companies are unknown without the research-cited pages** (brightwater hq_city, corvid headcount_range, ferncliff legal_name, halvorsen founded_year, larkspur ceo, pemberton funding_total, quillmate headcount_range, windrush founded_year). They need pages that only research cites.
- Research costs 25 a build, 300 of an epoch's units, more than half the kernel floor, and a build can't know in advance whether it will pay off. Skipping it in a normal build would make those fields wrong, so it isn't a conforming saving. It is only a choice under a batch budget that can't also pay for reading the cited pages (H-09), and it loses fields there.
- Investors add no research (the six fields only). Their pages need the investor phrases in snippet signals and queries, or they count as blind reads.
