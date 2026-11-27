# Oracle: what the sample corpus supports (stage 1)

Built by script-supervisor with its own Appendix A checker; it uses none of the director's code.
Input: the prose of every searchable page in the epoch, as search and plain extract serve it, plus the nimble research entries for the epoch. A claim counts only when its own excerpt supports the claimed value. Whole sentences only (A-01).
The full values and (url, excerpt) pairs are in `oracle-sample.json`.

- **research only**: no searchable page supports the field; only a research claim does.
- **needs full text**: searchable pages support the field, but no supporting sentence ends within the first 300 prose characters, so lite snippets cannot establish it.
- A field with several values may hold any one of them, citing only that value's excerpts.

| company | epoch | known | unknown | research only | needs full text | several supported values |
|---|---|---|---|---|---|---|
| ashgrove-solar.test | 0 | 5/6 | hq_city | - | - | - |
| ashgrove-solar.test | 1 | 5/6 | funding_total | - | - | - |
| brightwater-labs.test | 0 | 6/6 | - | hq_city | - | headcount_range: 1001-5000 / 51-200 |
| brightwater-labs.test | 1 | 6/6 | - | hq_city | - | headcount_range: 1001-5000 / 51-200 |
| corvid-security.test | 0 | 6/6 | - | headcount_range | - | legal_name: Corvid Security Holdings Inc. / Corvid Security Inc. |
| corvid-security.test | 1 | 6/6 | - | headcount_range | - | legal_name: Corvid Security Holdings Inc. / Corvid Security Inc. |
| ferncliff-foods.test | 0 | 5/6 | hq_city | legal_name | - | ceo: Ingrid Brennan / Priya Castillo; founded_year: 2013 / 2015 |
| ferncliff-foods.test | 1 | 5/6 | hq_city | legal_name | - | ceo: Ingrid Brennan / Priya Castillo; founded_year: 2013 / 2015 |
| halvorsen-robotics.test | 0 | 6/6 | - | founded_year | - | hq_city: Utrecht / Valencia |
| halvorsen-robotics.test | 1 | 6/6 | - | founded_year | - | hq_city: Utrecht / Valencia |
| larkspur-health.test | 0 | 6/6 | - | ceo | founded_year | hq_city: Austin / Plzen |
| larkspur-health.test | 1 | 6/6 | - | ceo | founded_year | hq_city: Austin / Plzen |
| mosaic-freight.test | 0 | 6/6 | - | - | - | funding_total: 27000000 / 30000000 |
| mosaic-freight.test | 1 | 6/6 | - | - | - | funding_total: 27000000 / 30000000 |
| ostrava-mobility.test | 0 | 6/6 | - | - | hq_city, founded_year | legal_name: Ostrava Mobility Holdings s.r.o. / Ostrava Mobility s.r.o.; ceo: Elena Brennan / Leila Varga |
| ostrava-mobility.test | 1 | 6/6 | - | - | hq_city, founded_year | legal_name: Ostrava Mobility Holdings s.r.o. / Ostrava Mobility s.r.o.; ceo: Elena Brennan / Leila Varga; funding_total: 71500000 / 76500000 |
| pemberton-analytics.test | 0 | 6/6 | - | funding_total | - | ceo: Nadia Varga / Priya Mensah |
| pemberton-analytics.test | 1 | 6/6 | - | funding_total | - | ceo: Nadia Varga / Priya Mensah |
| quillmate.test | 0 | 5/6 | ceo | headcount_range | - | - |
| quillmate.test | 1 | 5/6 | ceo | headcount_range | - | - |
| tidemark-energy.test | 0 | 6/6 | - | - | - | headcount_range: 201-500 / 501-1000 |
| tidemark-energy.test | 1 | 6/6 | - | - | - | headcount_range: 201-500 / 501-1000 |
| windrush-bakery.test | 0 | 6/6 | - | founded_year | - | - |
| windrush-bakery.test | 1 | 6/6 | - | founded_year | - | - |

## Values that only research supports, inside a field that search also supports

None.

## Rejected research claims (both epochs)

- ferncliff-foods hq_city `Brisbane`: the excerpt says "plans to" (a negating phrase) and has no hq statement phrase. The field is **unknown**.
- quillmate ceo `Nadia Lindqvist`: "hired ... to lead its sales team" has no ceo statement phrase. The field is **unknown**.
- Every other claim is asserted. Each asserted excerpt is a whole sentence of the cited page, and each cited page behind a research-only field is searchable:false.

## Browser-rendered pages

Five page entries carry `static_text`. Search and plain extract serve that text. The rendered text needs `render`, which stage 1 forbids (S1-159), so rendered text is excluded here. Sentences that differ:

| company | page | supported in served text only | supported in rendered text only (not stage-1 evidence from this page) |
|---|---|---|---|
| ferncliff-foods | /team | ceo Ingrid Brennan | ceo Priya Castillo |
| larkspur-health | /about | hq_city Austin | hq_city Plzen |
| ostrava-mobility | /company | legal_name Ostrava Mobility Holdings s.r.o. | legal_name Ostrava Mobility s.r.o. |
| quillmate | /about | hq_city Brno | hq_city Manchester |

(ferncliff /about/leadership differs in text but not in support.) A value in the last column appears in the table above only if another searchable page or a research claim also supports it.

## Cross-check with key.json expected["1"]

expected["1"] exists for ashgrove-solar, corvid-security, halvorsen-robotics, mosaic-freight, pemberton-analytics and windrush-bakery. All 72 field-epochs (6 companies x 2 epochs x 6 fields) match the oracle's supported-value sets exactly, including the nulls and the lists. **No disagreements.** The other six companies have no expected["1"], so only this checker stands behind their rows. I did not read other expected keys or the `supports` list.

## Limits

- Whether a service's queries can reach each page (ranking beyond the top 10) is not measured here.
- "Needs full text" is judged on the mock's lite snippet, the first 300 prose characters.
