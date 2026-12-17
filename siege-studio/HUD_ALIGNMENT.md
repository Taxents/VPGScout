# Alternate radar · motion and identity

[Open the interactive trial](validation/alternate-radar.html) · [Numeric checks](validation/alternate-radar.json) · [Research](TRACKING_RESEARCH.md)

## Why players disappear

One crop cannot describe this recording. In [WOLFREAL SPORTEC against PIRATE ESPORT](https://www.twitch.tv/videos/2955082351?t=210s), the banner shrinks and moves the radar. During the [replay and restart](https://www.twitch.tv/videos/2955082351?t=402s) the overlay disappears. In [faint play](https://www.twitch.tv/videos/2955082351?t=500s) one team's marks become particularly hard to read. In the [crowded box](https://www.twitch.tv/videos/2955082351?t=850s) some positions are visible even when the players cannot be followed individually. Each failure needs a different response.

The 6 Hz test processed 6,320 samples from VOD second 42. The camera mask included 4,572 live samples, including some actual radar outages. Source comparisons were selected crops. This is not a continuous manual review or independent annotation of all frames. The lineup is incomplete and team tags are inconsistent. No player, club, ball winner or rating is inferred.

## Method and evidence

- At 720p search a 224 × 240 area around the two known HUDs. Compare paired goal highlights over five samples. Transform the compact layout to standard coordinates. Test both sides of the goal pair to reject field stripes. These anchors need validation on other HUD settings.
- Keep 48 new samples and six context crops per full batch, about 8.3 MiB of raw crops at peak, plus normalized arrays, compact output and model memory. Restart context at camera cuts and clamp the temporal triplet at layout changes. The worker accepts decoded frames or wide strips. This trial runs separately from scheduled jobs.
- Leave unresolved frames blank unless four distinct high-confidence disc paths persist across a gap of at most one second between standard views. Compact views cannot use this fallback. Keep raw detector scores unchanged on disk. A temporary association copy admits weak triangle peaks only along unambiguous paths bracketed by strong detections with up to four weak samples.
- Keep a visible observation available when association fails if detections on both neighbouring frames support its location. Hollow observations have no track ID. Dashed joins require the same short track on both sides, a plausible displacement, no conflicting strong detection, at most two missing samples and no cut. These display estimates do not enter analytics.

## Paired streaming results

| Measure | Original detector | Faint-marker candidate |
|---|---:|---:|
| Compact live samples recognized before recovery | 199 | 199 |
| Unknown live samples recovered | 155 | 157 |
| Layout changes beyond camera cuts, initially 214 | 92 | 84 |
| At least eight tracks on each side | 971 | 1,020 |
| All 22 tracks | 31 | 27 |
| At least eight markers each including display aids | 1,006 | 1,066 |
| All 22 markers including display aids | 38 | 35 |
| Matched disc targets over eight selected frames, three-pixel radius | 88/88 | 88/88 |
| Matched readable triangles at 14:10, tracks only | 9/9 | 7/9 |
| Same triangles with unlinked observations | 9/9 | 9/9 |
| Markers in 18 checked no-radar samples | 0 | 0 |

The new model was trained on 153,600 synthetic triplets including background patches from this recording at 04:40–07:00. The fixture is a development set. The box check was selected after reviewing detector counts. Hand checks do not measure false positives across the match or prove identity. The two scans overlapped on the RTX 4070 Ti and took 51–54 seconds per pass including streaming and inference, excluding setup, offline reconstruction and review export. This does not measure full match analysis throughput.

**Decision.** Keep both candidates in the lab. Better partial coverage came with worse complete coverage. Preserve multiple association hypotheses at crossings. When the HUD fades, the next independent measurement should come from visible camera players projected onto field coordinates, with calibration error and correspondence uncertainty recorded. Evaluate that addition on a held-out broadcaster before giving it any influence on individual logs. An interpolation cannot establish contact or responsibility.

## Reproduction

From the workspace root use Python modules in order. With the existing camera control and parent weights, run `siege_ai_v2.train_fade`, then `siege_ai_v2.check_registered` with and without `--fade`. These use guarded local GPU inference and the original Twitch stream. Run `siege_ai_v2.hud_review` with the numeric caches for the offline comparison and headless Chrome checks. Run `python -X utf8 -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'` for regression tests. The lab files contain numeric positions and model artifacts. No source video was saved by these passes.

