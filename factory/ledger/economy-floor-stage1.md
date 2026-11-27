# Economy floor, stage 1, sample corpus

Owner: script-supervisor. Target for the editor's measured units. Computed from the sample corpus, the oracle (`oracle-sample.json`) and the mock's own ranking function, with provider nimble and the sample `traits.json` noise. Refused calls (weather 429) cost 0. Tavily never helps the floor.

## Three floors

- **A, foresight bound.** The build somehow knows where every supporting sentence is and makes only the calls that deliver it: research only when a known field is research only. No real build can count on reaching it. For ashgrove it also skips the research that an unknown field requires, so there it is not conforming.
- **B, forced floor (conservative).** The build knows only what it has fetched but guesses perfectly which call to make next. Research is forced when a field is research only or unknown. For a company with an unknown field, it must also read every searchable page, as a lite search to find it plus one extract each. It infers nothing about whether a snippet is complete.
- **Bm, forced floor (mock rule).** As B, but it uses the mock README's rules: a lite snippet shorter than 300 characters is the whole prose, and a fast body shorter than 1500 characters is the whole served text. Those pages need no extract. This does not hold for the live provider, whose snippet length proves nothing.

## Per company and epoch

`pages` = searchable pages. `support outside top 10` = pages carrying support that the domain search misses.

| company | ep | known | pages | support outside top 10 | A | B | Bm | forced spend | research only / unknown |
|---|---|---|---|---|---|---|---|---|---|
| ashgrove-solar | 0 | 5 | 15 | 3 | 2 | 43 | 29 | research 25 + read every page | - / hq_city |
| ashgrove-solar | 1 | 5 | 15 | 3 | 2 | 43 | 29 | research 25 + read every page | - / funding_total |
| brightwater-labs | 0 | 6 | 18 | 5 | 28 | 28 | 28 | research 25 | hq_city / - |
| brightwater-labs | 1 | 6 | 19 | 6 | 27 | 27 | 27 | research 25 | hq_city / - |
| corvid-security | 0 | 6 | 14 | 2 | 27 | 27 | 27 | research 25 | headcount_range / - |
| corvid-security | 1 | 6 | 14 | 2 | 27 | 27 | 27 | research 25 | headcount_range / - |
| ferncliff-foods | 0 | 5 | 20 | 4 | 27 | 49 | 31 | research 25 + read every page | legal_name / hq_city |
| ferncliff-foods | 1 | 5 | 19 | 3 | 27 | 47 | 30 | research 25 + read every page | legal_name / hq_city |
| halvorsen-robotics | 0 | 6 | 14 | 3 | 27 | 27 | 27 | research 25 | founded_year / - |
| halvorsen-robotics | 1 | 6 | 15 | 4 | 27 | 27 | 27 | research 25 | founded_year / - |
| larkspur-health | 0 | 6 | 18 | 7 | 28 | 28 | 28 | research 25 | ceo / - |
| larkspur-health | 1 | 6 | 19 | 7 | 28 | 28 | 28 | research 25 | ceo / - |
| mosaic-freight | 0 | 6 | 12 | 2 | 2 | 2 | 2 | none beyond the reads | - / - |
| mosaic-freight | 1 | 6 | 12 | 2 | 2 | 2 | 2 | none beyond the reads | - / - |
| ostrava-mobility | 0 | 6 | 18 | 4 | 3 | 3 | 3 | none beyond the reads | - / - |
| ostrava-mobility | 1 | 6 | 19 | 5 | 3 | 3 | 3 | none beyond the reads | - / - |
| pemberton-analytics | 0 | 6 | 12 | 2 | 27 | 27 | 27 | research 25 | funding_total / - |
| pemberton-analytics | 1 | 6 | 12 | 2 | 27 | 27 | 27 | research 25 | funding_total / - |
| quillmate | 0 | 5 | 16 | 4 | 27 | 43 | 30 | research 25 + read every page | headcount_range / ceo |
| quillmate | 1 | 5 | 17 | 5 | 27 | 44 | 30 | research 25 + read every page | headcount_range / ceo |
| tidemark-energy | 0 | 6 | 21 | 6 | 2 | 2 | 2 | none beyond the reads | - / - |
| tidemark-energy | 1 | 6 | 22 | 7 | 2 | 2 | 2 | none beyond the reads | - / - |
| windrush-bakery | 0 | 6 | 14 | 3 | 27 | 27 | 27 | research 25 | founded_year / - |
| windrush-bakery | 1 | 6 | 14 | 3 | 27 | 27 | 27 | research 25 | founded_year / - |

## Totals (12 companies)

| epoch | known fields | A | A per known field | B | B per known field | Bm | Bm per known field |
|---|---|---|---|---|---|---|---|
| 0 | 69 | 227 | 3.29 | 306 | 4.43 | 261 | 3.78 |
| 1 | 69 | 226 | 3.28 | 304 | 4.41 | 259 | 3.75 |

Research is forced for 9 of 12 companies in each epoch (225 units): 8 have a research-only field, and ashgrove has only an unknown one. Mosaic, ostrava and tidemark can finish without it. Every build stays well under 80.

## How the A plans work

A starts with the domain search (1) and adds, where needed, lite searches (1 each), extracts (1 each) and research (25). It never pays for a fast or deep search. Apart from research, no plan costs more than 3 units. Any plan with three extra searches costs at least 4, so trying up to two proves each plan minimal within the query pool.

| company | ep | domain depth | other searches in one optimal plan | extracts | research |
|---|---|---|---|---|---|
| ashgrove-solar | 0 | lite | Ashgrove Solar legal name (lite) | 0 | no |
| ashgrove-solar | 1 | lite | Ashgrove Solar legal name (lite) | 0 | no |
| brightwater-labs | 0 | lite | Brightwater Labs founded (lite); Brightwater Labs raised (lite) | 0 | yes |
| brightwater-labs | 1 | lite | Brightwater Labs registered company (lite) | 0 | yes |
| corvid-security | 0 | lite | Corvid Security legal name (lite) | 0 | yes |
| corvid-security | 1 | lite | Corvid Security legal name (lite) | 0 | yes |
| ferncliff-foods | 0 | lite | Ferncliff Foods legal name (lite) | 0 | yes |
| ferncliff-foods | 1 | lite | Ferncliff Foods legal name (lite) | 0 | yes |
| halvorsen-robotics | 0 | lite | Halvorsen Robotics legal name (lite) | 0 | yes |
| halvorsen-robotics | 1 | lite | Halvorsen Robotics legal name (lite) | 0 | yes |
| larkspur-health | 0 | lite | Larkspur Health legal name (lite) | 1 | yes |
| larkspur-health | 1 | lite | Larkspur Health legal name (lite) | 1 | yes |
| mosaic-freight | 0 | lite | Mosaic Freight legal name (lite) | 0 | no |
| mosaic-freight | 1 | lite | Mosaic Freight legal name (lite) | 0 | no |
| ostrava-mobility | 0 | lite | Ostrava Mobility legal name (lite) | 1 | no |
| ostrava-mobility | 1 | lite | Ostrava Mobility legal name (lite) | 1 | no |
| pemberton-analytics | 0 | lite | Pemberton Analytics legal name (lite) | 0 | yes |
| pemberton-analytics | 1 | lite | Pemberton Analytics legal name (lite) | 0 | yes |
| quillmate | 0 | lite | Quillmate legal name (lite) | 0 | yes |
| quillmate | 1 | lite | Quillmate legal name (lite) | 0 | yes |
| tidemark-energy | 0 | lite | Tidemark Energy headquartered in (lite) | 0 | no |
| tidemark-energy | 1 | lite | Tidemark Energy What is new at Tidemark Energy (lite) | 0 | no |
| windrush-bakery | 0 | lite | Windrush Bakery legal name (lite) | 0 | yes |
| windrush-bakery | 1 | lite | Windrush Bakery legal name (lite) | 0 | yes |

These queries are examples found with hindsight. They are **not** a recommended policy and must not be copied into product code.

## Domain search top 10

**For no company, in either epoch, does the domain search's top 10 contain every page that carries support.** The table lists, per company, the known fields that have no support at all in that top 10.

| company | ep | known fields with support only outside the top 10 | fields citable from top-10 lite snippets |
|---|---|---|---|
| ashgrove-solar | 0 | legal_name, founded_year, headcount_range, funding_total | ceo |
| ashgrove-solar | 1 | legal_name, hq_city, founded_year, headcount_range | ceo |
| brightwater-labs | 0 | legal_name, founded_year, headcount_range, funding_total | ceo |
| brightwater-labs | 1 | legal_name, founded_year, headcount_range, funding_total | ceo |
| corvid-security | 0 | funding_total | ceo, hq_city, legal_name |
| corvid-security | 1 | funding_total | ceo, hq_city, legal_name |
| ferncliff-foods | 0 | founded_year, headcount_range, funding_total | ceo |
| ferncliff-foods | 1 | founded_year, headcount_range, funding_total | ceo |
| halvorsen-robotics | 0 | headcount_range, funding_total | ceo, hq_city, legal_name |
| halvorsen-robotics | 1 | headcount_range, funding_total | ceo, hq_city, legal_name |
| larkspur-health | 0 | legal_name, hq_city, founded_year, headcount_range, funding_total | - |
| larkspur-health | 1 | legal_name, hq_city, founded_year, headcount_range, funding_total | - |
| mosaic-freight | 0 | headcount_range | ceo, founded_year, funding_total, hq_city, legal_name |
| mosaic-freight | 1 | headcount_range | ceo, founded_year, funding_total, hq_city, legal_name |
| ostrava-mobility | 0 | legal_name, hq_city, founded_year, headcount_range, funding_total | ceo |
| ostrava-mobility | 1 | legal_name, hq_city, founded_year, headcount_range, funding_total | ceo |
| pemberton-analytics | 0 | founded_year, headcount_range | ceo, hq_city, legal_name |
| pemberton-analytics | 1 | founded_year, headcount_range | ceo, hq_city, legal_name |
| quillmate | 0 | founded_year | funding_total, hq_city, legal_name |
| quillmate | 1 | founded_year | funding_total, hq_city, legal_name |
| tidemark-energy | 0 | founded_year, funding_total | ceo, headcount_range, hq_city, legal_name |
| tidemark-energy | 1 | legal_name, hq_city, founded_year, funding_total | ceo, headcount_range |
| windrush-bakery | 0 | headcount_range, funding_total | ceo, hq_city, legal_name |
| windrush-bakery | 1 | headcount_range, funding_total | ceo, hq_city, legal_name |

## Snippets and full text

- Most sample pages are short: the prose is under 300 characters on all but a few pages per company, so the lite snippet is the whole page. In both epochs every searchable page's served text is under 1500 characters, so in the sample a fast search (5) returns up to 10 complete pages.
- The only fields that no lite snippet can establish are larkspur founded_year and ostrava hq_city and founded_year. In both companies one extract covers it.
- The sealed corpus may have longer pages and has its own ranking noise. Compare policies against these floors, but do not tune queries or page-length assumptions to the sample.

| company | ep | pages | prose < 300 | served < 1500 | searches used to reach every page (B) | pages reached |
|---|---|---|---|---|---|---|
| ashgrove-solar | 0 | 15 | 14 | 15 | 3 | 15 |
| ashgrove-solar | 1 | 15 | 14 | 15 | 3 | 15 |
| brightwater-labs | 0 | 18 | 17 | 18 | 4 | 18 |
| brightwater-labs | 1 | 19 | 17 | 19 | 4 | 19 |
| corvid-security | 0 | 14 | 12 | 14 | 3 | 14 |
| corvid-security | 1 | 14 | 12 | 14 | 3 | 14 |
| ferncliff-foods | 0 | 20 | 18 | 20 | 4 | 20 |
| ferncliff-foods | 1 | 19 | 17 | 19 | 3 | 19 |
| halvorsen-robotics | 0 | 14 | 9 | 14 | 2 | 14 |
| halvorsen-robotics | 1 | 15 | 10 | 15 | 2 | 15 |
| larkspur-health | 0 | 18 | 17 | 18 | 2 | 18 |
| larkspur-health | 1 | 19 | 18 | 19 | 3 | 19 |
| mosaic-freight | 0 | 12 | 11 | 12 | 2 | 12 |
| mosaic-freight | 1 | 12 | 11 | 12 | 2 | 12 |
| ostrava-mobility | 0 | 18 | 17 | 18 | 3 | 18 |
| ostrava-mobility | 1 | 19 | 18 | 19 | 3 | 19 |
| pemberton-analytics | 0 | 12 | 9 | 12 | 2 | 12 |
| pemberton-analytics | 1 | 12 | 9 | 12 | 2 | 12 |
| quillmate | 0 | 16 | 13 | 16 | 2 | 16 |
| quillmate | 1 | 17 | 14 | 17 | 2 | 17 |
| tidemark-energy | 0 | 21 | 20 | 21 | 5 | 20 |
| tidemark-energy | 1 | 22 | 21 | 22 | 7 | 21 |
| windrush-bakery | 0 | 14 | 13 | 14 | 3 | 14 |
| windrush-bakery | 1 | 14 | 13 | 14 | 3 | 14 |

## Which spend is unavoidable for an unknown field

For ashgrove, ferncliff and quillmate one field ends unknown in each epoch. "Known exactly when the evidence supports a value" (S1-056..S1-062) means the build may call it unknown only after:

1. the one domain search;
2. further company-naming searches until it has found every searchable page it can reach, then the full text of each (B: one extract a page);
3. the six-field research run (25), because a claim may cite a page that no search returns. The run is required even though here it yields nothing for the field (ferncliff and quillmate claims fail Appendix A; ashgrove has no claim).

A blind build cannot prove it has seen every page, since search never states a total. B and Bm therefore assume the fewest possible discovery searches, chosen with hindsight, and no confirming searches that return nothing new. A real stop rule pays at least some extra searches (1 unit each) on top. For these companies research also runs because of their research-only fields (ferncliff legal_name, quillmate headcount_range).

## Method and limits

- Query pool: company name or domain plus each Appendix A statement phrase, name plus 14 generic words, and name plus each page title. A better query could lower a discovery count.
- A sentence counts from a snippet or fast body only when it is complete there (A-02).
- Citations are whole sentences of served prose, with no render. Values come only from search-returned pages, their extracts and supported research claims (A-01, A-03).
- Correct unknown fields are not counted in the per-field figures. The denominator is known fields (69 per epoch).

## Refresh floor under R-02: epoch-0 build, then an epoch-1 refresh

The figures cover the refresh only. The epoch-0 build is costed above. R-02 fixes the opening spend: domain lite search (1) plus one extract for each URL the epoch-0 build cited. The floor assumes the epoch-0 build cited one sentence per known field and picked, with hindsight, the URL set that makes the refresh cheapest. Every extra cited URL adds 1.

A, B and Bm mean what they mean above. For a company with a field unknown in epoch 1, B and Bm force research plus reading every searchable page; the cited URLs count among those reads. Bm cannot skip the R-02 extracts of cited URLs.

| company | cited URLs (minimum) | A | B | Bm | fresh epoch-1 build, B / Bm | research on refresh (B) |
|---|---|---|---|---|---|---|
| ashgrove-solar | 3 | 4 | 43 | 31 | 43 / 29 | yes, unknown: funding_total |
| brightwater-labs | 5 | 6 | 6 | 6 | 27 / 27 | no |
| corvid-security | 4 | 5 | 5 | 5 | 27 / 27 | no |
| ferncliff-foods | 3 | 4 | 48 | 32 | 47 / 30 | yes, unknown: hq_city |
| halvorsen-robotics | 5 | 6 | 6 | 6 | 27 / 27 | no |
| larkspur-health | 4 | 5 | 5 | 5 | 28 / 28 | no |
| mosaic-freight | 4 | 5 | 5 | 5 | 2 / 2 | no |
| ostrava-mobility | 4 | 5 | 5 | 5 | 3 / 3 | no |
| pemberton-analytics | 4 | 5 | 5 | 5 | 27 / 27 | no |
| quillmate | 4 | 5 | 45 | 32 | 44 / 30 | yes, unknown: ceo |
| tidemark-energy | 5 | 6 | 6 | 6 | 2 / 2 | no |
| windrush-bakery | 4 | 5 | 5 | 5 | 27 / 27 | no |
| **total** (69 known fields) |  | **61** (0.88) | **184** (2.67) | **143** (2.07) | 304 / 259 | |

- With the best URL choice, the re-read alone recovers every field the epoch-1 oracle says is known, in all 12 companies. This includes fields that were unknown in epoch 0. A build that cites other URLs may need further searches.
- For the nine companies with all six fields known in epoch 1, the floor is 1 + the number of cited URLs (5 or 6) and no research. This is where R-02 saves most: an epoch-0 research citation costs 1 to re-read instead of 25.
- Mosaic and tidemark cost more on refresh (5 and 6) than a lucky fresh build (2), and ostrava more too (5 against 3), because R-02 makes the extracts mandatory.
- For ashgrove, ferncliff and quillmate an unknown field still forces research and the exhaustive read, so R-02 saves little or nothing in B.
- **Compliance check on the sample:** for every URL an epoch-0 build could have cited, nothing in its epoch-1 extract supports a (field, value) outside the epoch-1 oracle. So R-02 cannot produce a wrong value here. That is partly because the sample's research claims are the same in both epochs. A corpus that drops a research claim but still serves its page by extract would expose the risk noted under R-02 in `stage-1.md`.
