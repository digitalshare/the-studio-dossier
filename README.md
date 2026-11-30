# The Studio — a four-agent software factory, run like a film crew

A four-seat coding factory in one Band Desktop room, run like a film crew. One human
message starts it; the seats plan, build, prove and accept every stage of the Dossier
service; the only later human message was one restart nudge after a usage-limit stop.
Every run is recorded, and our film tooling (scripts we wrote, not the seats) turns the
recording into a timeline replay and a narrated making-of video.

| Seat | Role in one line |
|---|---|
| `producer` | Plans, hands off, accepts. Writes no code. |
| `script-supervisor` | Owns the requirement ledger: what the spec says, including what the supplied tests never ask. Audits the finished revision against it. |
| `director` | Writes the product. Never accepts its own work. |
| `editor` | Independent proof: clean build, checks, probes, measured research cost. |

Film words, used in the room and the film: a **take** is a committed revision handed
over, a **cut** is a rejection, a **print** is an accepted revision.

## What is in this repository

| Path | What it is |
|---|---|
| `stage-1/` … `stage-4/` | The Dossier service at each stage, each self-contained with its own `Dockerfile` and `RUN.md`. All code was written by the band in the submitted run. |
| `mandates/` | The four seats' standing instructions. Generic: they name no problem and work on any specification that arrives in ordered increments. |
| `room.json` | The unedited "Download full session" export of the submitted run's room. |
| `dossier-runway.com.json` | A live dossier for `runway.com`, built by stage 4 with our own Nimble key. |
| `FACTORY.md` | How the factory is built, why, what it costs, how it catches bad work, and measured results. |
| `factory/` | Ledgers, probes and measurements the seats committed during the run. |

## Run a stage

Each stage's `RUN.md` is the authority. In short:

```
cd stage-4
docker build -t dossier-s4 .
docker run -p 8000:8000 -e NIMBLE_API_KEY=... dossier-s4
```

## Results (submitted run)

| | |
|---|---|
| Stages claimed (isolated grading mode) | 4 of 4 on the shipped checks (153/153), each stage accepted on two independent checks |
| Delivery time, first to last seat message | about 66 h 20 min (Nov 27 18:38 to Nov 30 13:00 UTC); about 42 h of that was a machine sleep and usage-limit stops |
| Human messages after the dispatch | 1: a restart nudge after a usage-limit stop, no technical content (see FACTORY.md) |
| Rejections caught and fixed inside the room | 25 rejected revisions (stage 1: 8, stage 2: 4, stage 3: 3, stage 4: 10) |
| Research economy, units per correct field (sample corpus) | stage 4: 7.41 on the kernel route, 9.98 on the render route |

## Replay and the making-of film

The recording and film tools are part of our factory kit, not of the service:
`capture.py` bundles a run (room, commits, check reports, a demo case with every
provider call); `viewer.html` replays it as seat lanes with hand-offs, cuts and prints;
`beats.py` → `script.py` → `render.py` turn it into a narrated video whose every number
is checked against the recording. Video: [`film/the-studio-making-of.mp4`](film/the-studio-making-of.mp4) (4 min, subtitled: the factory design, the replay of the run, the room in Band Desktop, the app the crew built, and its live runway.com result; subtitles also in `film/the-studio-making-of.srt`). Slides: [The Studio deck](https://claude.ai/artifact/WuxLMzeqZ2jfc493m1p4ok).

## Sponsors used

- **Band Desktop**: the room, the seats, all coordination.
- **Nimble**: the web research provider behind every dossier.
