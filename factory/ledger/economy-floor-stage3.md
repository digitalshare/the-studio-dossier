# Economy floor, stage 3, sample corpus

**The unit floor is the stage-2 floor** (`economy-floor-stage2.md`). Stage 3 needs the same evidence pages (200 in epoch 0, 205 in epoch 1; checked against the stage-3 oracle), the same one research run for six fields, and no new provider call for true_from, history, feed, as_of or values. The assumptions and per-company figures there still hold. What changes is the number of correct fields, because executives is a seventh field.

| epoch | correct fields (known + contested, of 84) | F-n Nimble render, uncapped | per field | F-n capped at 80 | F-k kernel (deferred, D-09) | per field |
|---|---|---|---|---|---|---|
| 0 | 81 | 935 | 11.54 | 898 | 535 | 6.60 |
| 1 | 81 | 952 | 11.75 | 903 | 542 | 6.69 |

The capped figure is a spend figure only: a company held to 80 units leaves pages unread, so it may not get every field right. I give no per-field value for it. These are hindsight floors, not targets a real build can reach. I have not measured stage-3 spending.

## What executives changes in reading order

- In each epoch, 28 executives candidates sit on 17 pages, and **all 17 of those pages hold no six-field candidate**. A reading order that signals only the six fields' phrases doesn't recognise them. On the Nimble route they then compete for the blind-read cap (B-07).
- Every one of those pages states an executive within the first 300 characters of its text, so adding the cfo, coo and cto phrases to the snippet signals recognises all of them in this sample. That says nothing about longer pages.
- executives is contested in 2 of 12 companies in each epoch. Reading one page per title is not enough: a missed rival changes the status or the person.
- On Nimble render, 17 more signalled pages compete for the same budget that already can't cover 11 of 24 company-epochs.
- Refresh: 10 previously read pages change between the epochs. G-10 asks that a previously gathered page returned again is read, so that /values and current values don't keep an old version.
