# Lineup repair and replay discovery

13 December 2026 in Brussels · [Installed baseline](R0_VALIDATION.md) · [Current fixture inventory](validation/fixture-inventory.json)

## Results on the distribution database

The [100-fixture rehearsal and migration](validation/backfill-100.json) selected due fixtures across ten leagues. VPG returned 51 complete, 43 partial and six empty lists. Of the 51 complete lists, 47 were safe to merge directly. Two required trimming club names on 22 rows. That repair required matching provider IDs across all 22 participants and a matching club slug for each changed name. Two fixtures, 1657990 and 1658073, had a 23rd local appearance. These remain unresolved. The importer stored seven stronger partial lineups and kept the existing records for the other 36.

[Post-migration readback](validation/backfill-readback.json) found 1,112 additional appearances and no removals. The 22 club-name edits were the only changes to prior appearance fields. All saved squad, contract and shortlist data passed the original checksum comparison. The restore check and a second pass ran on a disposable copy before installation.

| Lineup state | Before batch | After batch |
|---|---:|---:|
| Complete | 349 | 398 |
| No local appearances | 2,878 | 2,831 |
| One team | 245 | 244 |
| Team mismatch | 42 | 40 |
| Both teams partial | 35 | 36 |
| Extra appearances | 3 | 3 |
| Invalid or duplicated ID | 2 | 2 |

The queue and inventory still agree on 3,554 eligible matches. Among fixtures with no local appearances, 2,816 have no source health observation and 15 returned an empty list. A strict lineup proves neither video availability nor control of a particular avatar.

## How the background worker handles evidence

- The scanner and video worker share the last lineup check. A transient failure becomes eligible after 15 minutes. A partial or empty submission in the first day becomes eligible after an hour. Other checks wait a day. League turns alternate new fixtures and time-sensitive retries. A stale response cannot overwrite a newer check. A paginated fragment cannot become an authoritative lineup.
- Studio associates player streams by VPG account ID. The lookup budget is split across teams. The worker remembers a genuine empty Twitch field for a day. It can reuse gaming handles returned during the same user lookup for lobby matching. A skipped account check never establishes an EA identity.
- [Public account checks](validation/channel-playback.json) were run against a disposable database. They found one time-compatible playable archive for fixture 1657983. No playable archive was established for fixtures 1653934 and 1657318 in this limited run. The available participant set changed after the whitespace repairs. Check counts depend on the exact roster revision.
- A playable archive earns no fixture credit until the clock, team and score checks pass. The worker keeps successful and unsuccessful window evidence per fixture revision. A recently unsuccessful archive yields to other candidates before a retry. A restricted archive suppresses just that video. Network failures cannot populate the archive cache with a false empty list.
- [The existing reviewed window](validation/window-upgrade.json) reproduced ATLANTICO CF against Siege from second 4990 to 5862. The upgrade recorded the fixture revision without requeueing the match. Dispatch rechecks teams, competition, kickoff, score, tags, video ID and time range. Jobs also recheck the window evidence before committing.

## A late start on a multi-game stream

The [public archive](https://www.twitch.tv/videos/2953177328?t=0h33m57s) tested against fixture 1657983 showed why a time-compatible stream cannot establish which match is playing. [Scoreboard sampling](validation/archive-2953177328-632.json) covered seconds 632 to 2432 of the 1080p archive at five-second intervals. The probe returned 238 readings across 360 samples in 446.55 seconds. This was a CPU-only development check. No video was retained by the sampler.

- Seconds 842 to 1807 showed NOI against SG, ending 1–4. The requested fixture was WENELIZE UNITED against Siege with a submitted 0–3 result. Both the team check and score check failed.
- At second 2037 the visible clock restarted with WEN against SG. The scheduled kickoff was near second 932, a difference of 18 minutes and 25 seconds. The final sampled clock was 42:10, with the score 0–1. The second half of this encounter was outside the sampled interval.
- The [revised opening search](validation/delayed-search.json) replayed the stored observations on 18 five-second shifts of the 90-second probe grid. It selected a decode start between seconds 2010 and 2016 in every case, using 20–24 distinct probes. It requires a moving clock and consistent tags on separate readings. A shortened consonant tag can help select a search location alongside a direct match. It cannot satisfy the full verification check.
- These are correlated tests on one development source. They do not measure independent recall or live network speed. Neither window qualified for automatic binding. The queue retains its original state and no individual scouting output was assigned to this fixture.

## Verification and limits

[201 Python tests passed](validation/test-backfill.txt). The suite includes an outage, a restricted video, a reused account, cancelled ownership, a changed fixture and fresh queue binding. The simulated peak-night workload tests SQLite operations only.

[The running FC 27 process](validation/game-pause.json) prevented a real worker claim on a copy. The database checksum was unchanged and the worker created no run directory. The process guard also pauses when both Windows checks lack visibility. The paired CPU and NVDEC benchmark is implemented in `siege_ai_v2/decode_bench.py`. The game was open, so the benchmark stopped before decoding. No inference speedup is claimed.


## Searching for another broadcast

[The fixture 1658021 check](validation/alternate-view.json) used an in-memory copy of the Studio database. All eleven ATLANTICO CF account checks completed. One channel was available to search and no time-compatible public archive was found there. This does not rule out an unlinked stream. The separate search requires a verified primary window and complete distinct lineup. It excludes the primary video and channel, restricts account lookup to the requested side and omits signed URLs. A result would still need fixture verification and synchronization. This probe does not automatically merge recordings.

The production queue now checks whether each club has a candidate stream. Three channels from one side no longer prevent lookups for the other. Retried jobs rotate unresolved lookups within the existing request budget. A separate public account or club channel cannot establish which side a recorded HUD actually followed.

## Preview storage and tracking

Balanced automatic analysis with retained previews can now select the same radar route as analysis without previews, subject to the same source, lineup, layout, hardware and quality tests. The export writes 640×360 previews while the HUD pass already has the image. An unwritable image fails the staged analysis before publication.

[The CPU comparison](validation/preview-comparison.json) used 48 frames from each local ACG–DP half starting 95 seconds in, a synthetic non-live mask, four alternating trials per method and one OpenCV thread. The combined preview and sampled-pixel checksums matched between methods. Median time fell from 0.3360 to 0.2069 seconds on the first half and 0.3433 to 0.2024 on the second. Temporary previews were removed and cleanup verified. The timing excludes source decode, inference and full match processing.

Reproduce with `python -m siege_ai_v2.check_previews` and `python -m siege_ai_v2.alternate_view`. The latter requires public network access and reflects archive availability at the time of the check.
