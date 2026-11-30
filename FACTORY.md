# FACTORY — The Studio

A four-seat software factory in one Band Desktop room, run like a film crew. Every run
is recorded, and our film tooling (scripts we wrote, run after the run; not a seat) turns
the recording into a timeline replay and a narrated making-of video.

The producer plans and accepts. The script supervisor owns what the requirements say.
The director writes the product. The editor proves it. In the room's shorthand, a
**take** is a committed revision handed over for review, a **cut** is a rejection, and a
**print** is an accepted revision. Nothing in `mandates/` names a problem: point the
factory at any specification that arrives in ordered increments.

## Seats

| Seat | Harness / model | Owns | Never does |
|---|---|---|---|
| `producer` | Claude Code / claude-opus-5-5 | Plan, handoffs, increment order, rulings, the accept decision, the final report | Write or fix product code |
| `script-supervisor` | Claude Code / claude-sonnet-5-5 | The requirement ledger; the whole-ledger audit of a verified revision | Write product code; read a later specification |
| `director` | Claude Code / claude-opus-5-5 | Every product file and commit | Accept its own work |
| `editor` | Claude Code / claude-sonnet-5-5 | Clean build, supplied checks, probes for every requirement the checks do not cover, measured research cost, screen review at desktop and phone width | Fix product code |

## Stand it up

1. In Band Desktop create four local agents named exactly `producer`,
   `script-supervisor`, `director` and `editor`, with the harness and model in each
   mandate's header and the mandate as the agent's standing instructions.
2. Give the result repository a pre-commit hook that refuses any author who is not one
   of the four seats (ours is in the kit). Seats commit with
   `git -c user.name=<seat> -c user.email=<seat>@studio.test commit …`.
3. Keep the workspace clean: only the kickoff checkout, an empty result repository and
   the kit. No earlier runs, notes or agent memories where a seat could find them.
4. Keep the machine awake for the whole run, longer than you expect it to take.
5. Create one room with the four seats and send the producer one message: the task, the
   absolute repository path, where each increment's specification is, the check
   commands, and the cost goal. Send nothing else.

## How an increment flows

```
human ──dispatch──▶ producer ──spec──▶ script-supervisor ──ledger (one id per rule)──▶ producer
                       │
                       ├──work items + ledger ids──▶ director ──take: revision + evidence──▶ editor
                       │                              ▲                                      │
                       │                              └──── cut: ledger ids + repro ◀────────┤
                       │                                                                      │
                       ◀──────────────────────────── ACCEPT: build, checks, probes, cost ◀────┘
                       ├──verified revision──▶ script-supervisor ──whole-ledger audit──▶ producer
                       └──"STAGE N ACCEPTED" + full revision──▶ room   (folder frozen; next spec opens)
```

A fix is always a new commit; nothing is amended, rebased or squashed. The same item
rejected three times goes back to the script supervisor and producer to restate or
split.

## Design choices and what they cost

| Choice | Why | Cost |
|---|---|---|
| A seat whose only job is the requirement ledger | The supplied checks are a sample (about 57%, 6%, 4% and 8% of the graded checks). Every held-back check is written in the specification, so one seat must own "what was never asked". | One pass over each spec before code starts, and an audit at the end |
| Two independent reviewers, both must accept | The editor proves behaviour; the script supervisor reads the code against the ledger. They catch different faults (examples below). | Longer stages: most of each stage's time is review |
| Reviewers on a different model from the director | A second instance of the same model tends to agree with the first. We first ran them on another vendor's harness; its account hit a usage limit 13 minutes into the first rehearsal and both seats died mid-stage, so they moved to a second model on the same harness. | Less independence than a different vendor would give |
| Evidence block on every handoff | Seats see only messages addressed to them, so a handoff that needs the room history is not a handoff. It also makes the room log auditable. | Longer messages |
| Fence between increments | Requirements arrive over time on real work; designing increment 1 around increment 3 hides whether the factory can extend what it built. | No look-ahead; one stage-1 export later lacked data stage 2 wanted |
| Cost treated as a requirement and measured before acceptance | Research economy is scored. Each stage reports units, correct fields and units per correct field for the shipped strategy and the rejected ones. | One measured workload per stage |
| Loop breaker | Six rejections in a row of one stage-2 item in rehearsal ended when the script supervisor wrote the complete list of rules it had to satisfy and the director fixed them in one commit. | One restatement round |

## How it catches and recovers from bad work

- **Unbuildable work**: the editor's first step is a clean container build from the
  written run instructions only.
- **Right on the sample, wrong on the requirement**: the editor probes every ledger
  entry the supplied checks do not cover; the script supervisor reads the code for
  special cases.
- **Regressions**: every stage re-proves the earlier ones, and the final check runs in
  the isolated grading mode (no network, 2 vCPU, 3 GiB).
- **A requirement that cannot be met inside a frozen folder**: recorded as a known gap
  with evidence in that stage's RUN.md; the run continues.

**One bad result caught in the submitted run.** At 20:44 UTC on Nov 29 the producer
named `c2a07ff` as the final stage-4 candidate. Both checkers rejected it, independently
and for the same root cause:

- The **editor's** budget probe ran a 50-unit batch on the kernel route and was billed
  53, and a 60-unit batch billed 61. A batch must never spend over its budget, and the
  over-budget export was then refused on import with 422. The supplied checks and the
  director's own batch probe (6/6) both passed.
- The **script supervisor's** whole-engine fuzz found the cause: a booked unit was
  settled twice (`engine.py:415-426`, finding F1). It also found two places where the
  service fetched an original page only for its header and then never read it as
  evidence (F2, F3). F3 was older than the change under review, and the supervisor wrote
  "I MISSED IT" about its own earlier audit.

The director fixed F1 and F2 in `028deaa` ("one booking, exactly one settle"), then F3 to
F6 and a cancel leak in later rounds. The editor's final probe for the shared-original
case fails at `028deaa` and passes at `133893c`. In the same stretch a flaky test the
director wanted to loosen turned out to be a real ordering bug (an evicted read lost its
render turn) and was fixed in `133893c`.

## The submitted run

| | |
|---|---|
| Dispatch | 18:37:38 UTC, Nov 27, 2026 — the first of two human messages in the room |
| Stage 1 accepted | 22:40 UTC, revision `0315574` |
| Stage 2 accepted | 01:46 UTC Nov 28, revision `fda5df3` |
| Stage 3 accepted | 23:31 UTC Nov 28, revision `8e7eedf` |
| Stage 4 accepted | 12:59 UTC Nov 30, revision `133893c`, after 10 rejected revisions |
| Commits | 141, every one under a seat name (director 57, script supervisor 50, editor 34; the producer commits nothing) |
| Research economy, stage 4, sample corpus | 7.41 units per correct field on the kernel route (711 units for 12 builds, 192/192 fields); 9.98 on the render route |
| Model spend | $452 for the judged room, as Band Desktop reports it (four seats, all stages) |
| Final checks at `133893c` | harness 153/153 on the host and in isolated mode; stage-4 suite 297 passed, 0 failed in 16 runs, 15 of them under CPU load |

### Known gaps at the end of the run

The producer's final report lists what is not met, with evidence. The main ones:

- **Blind reads on the kernel route (S2-022, not met).** A cap of three blind reads
  leaves some searchable pages unread; on one test company 2 of 7 candidates are missed.
  Lifting the cap cost 914 units instead of 711 for the same 192 correct fields, so the
  crew kept the cap and recorded the gap.
- **Render route at its 80-unit cap.** One field for one sample company is lost on an
  epoch-switch refresh in 8 of 9 runs.
- **Load beyond the ledger's points.** 200 builds at 0.95 s run over 10 s, and one
  12-at-once refresh took 8.76 s against an 8.5 s warning line.
- **Live web, `runway.com`.** Our live dossier (`dossier-runway.com.json`, 64 units)
  has the CEO and headquarters right, but its `funding_total` cites Runway Growth
  Capital, a different company. The sample corpus does not test this kind of name
  clash.

### Operator actions during the run

Only the last was a message in the room, and none changed code, mandates or
instructions. We list them because the run was meant to be unattended.

1. **22:38 UTC, Nov 27 — reconnected the producer.** At 21:34 the producer ran Band's
   command-line tool under its own seat identity from its shell, which superseded its
   own room connection. It stopped receiving messages, and the editor's stage-1 accept
   (22:25) sat undelivered. We ran `band reclaim` for the producer; it received the
   waiting message and posted stage 1 accepted at 22:40. About 14 minutes were lost.
2. **About 23:15–23:45 UTC, Nov 27 — freed Docker disk.** The Docker VM disk filled
   (59 of 59 GB) and one clean build failed. We removed images and containers from
   earlier runs and other projects. Free space went from 0 to 28.8 GB. The seats had
   already begun removing their own images.
3. **About 03:00–21:57 UTC, Nov 28 — the machine slept.** Our keep-awake process had a
   24-hour limit and expired mid-run. The crew resumed by itself when the machine woke,
   with no message from us. About 19 hours of wall time are idle in the room log.
4. **04:52 UTC, Nov 29, and again about 22:00 UTC — usage limit.** The account's
   five-hour usage limit, shared by all four seats, stopped the crew twice. After the
   first reset Band Desktop was no longer running; we reopened it at 06:21 and the seats
   resumed with their queued messages.
5. **About 19:45 UTC, Nov 29 — restarted seats.** After an auto-update the crew sat idle.
   We restarted the producer's runtime and the Band app; the seats picked up their
   queued work.
6. **08:54 UTC, Nov 30 — one message to the producer.** After the second limit stop
   nothing was queued, and a seat only starts a turn when a message arrives, so restarts
   could not wake it. We sent the second and last human message of the run, tagged to
   the producer: "The run stopped when the account hit its usage limit; the limit has
   reset and the seats are restarted. Continue from where you stopped." It carried no
   technical content. Two minutes later the producer froze stage 4 at `133893c` and sent
   the director, script supervisor and editor their last checks.

### Edits after the run

`harness check` flagged two "credential" shapes, both one made-up test URL with a
user name and password in its host part (on a reserved `.test` domain), used to test that the service strips logins
from URLs. We split that string literal in `stage-4/tests/test_restart.py` into two
adjacent literals (Python joins them, so the test's value is unchanged), and replaced its
three already-redacted copies in `room.json` with `[REDACTED]@…`, as the participant guide
says. No product code changed; this is the only edit to `room.json` and to a stage folder.

## What we tried that failed

- **Another vendor's harness for the reviewers**: a usage limit stopped both seats 13
  minutes into the first rehearsal, and nobody in the room noticed. Fix: one harness,
  two models, and a producer rule for a seat that goes quiet.
- **Amended and rebased commits in a shared checkout**: early seats rewrote history and
  raced each other. Fix: no amend, rebase, squash or force; commit only your own named
  paths in one step.
- **"Do not lose correct fields" as a cost rule**: it tripled the cost per correct field
  in a development run. Withdrawn.
- **Budget treated as a target**: rehearsal 1 shipped every field correct at 9.92 units
  per correct field because every build spent nearly its whole budget. Fix in the
  dispatch: a budget is a ceiling; stop as soon as further calls cannot change a field's
  value or status; use the cheapest read that gives the evidence.
- **Rehearsal 1 also found**: a command that needed a permission approval froze a seat
  for 21 minutes; a seat listed an earlier run's repository; one commit fell back to the
  machine's own git identity. Fixes: mandate rules (stay inside named paths, never run a
  command that needs approval), a clean workspace before each run, and the author hook.

## Replay

Each run is recorded (room export, commits, check reports, a demo case with every
provider call) and can be watched as a timeline or re-run against the mock web.
Tooling: `tools/record/capture.py`, `tools/record/democase.py`, `tools/replay/viewer.html`.

## The making-of film

The seats do not make the video, and the Dossier service has no video feature. After the
run, our film tooling works from the recording: `tools/film/beats.py` extracts what
happened (dispatch, first take, each cut and its fix, each accepted stage, closing
numbers); `tools/film/script.py` writes the narration from those facts (a model rewrite
is optional and kept only if every number appears in the facts; for the submitted film we
used the template lines); `tools/film/render.py` plays the replay scene by scene, adds
voiceover and splices in our screen recording of the real room. `appreel.py` adds the
app screens and `finalcut.py` adds a voiced slide intro, the live runway.com result and
burned-in subtitles.
