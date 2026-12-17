# Possession investigations

Open [ATLANTICO–Siege](validation/player-log.html) or [ACG PCS–DP ESPORT](validation/camera-travel.html) and choose Possession investigations. Choose a camera proposal, additional boundary, overlapping evidence or an approach. Replay the buildup, inspect possible contacts, then inspect the observations near 2, 5 and 10 seconds after the new team's first sustained control sample. Missing observations stay blank. A team seen again could have lost and regained possession in between.

## What the two searches found

| Fixture | Camera proposals | Adjacent opposing spells in one view | Matched to camera | Wider overlapping intervals | Separate leads | Separate leads up to three seconds |
|---|---:|---:|---:|---:|---:|---:|
| 1658021 ATLANTICO–Siege | 24 | 36 | 14 | 7 | 15 | 6 |
| 1653934 ACG PCS–DP ESPORT | 19 | 40 | 8 | 8 | 24 | 4 |

The two searches use shared inputs. Both can miss a loss and both can respond to the same error. A long gap may contain multiple changes. None of these counts measure recoveries, precision or recall. The panel cannot publish actions or assign fault. Existing control keys stayed unchanged in the browser checks.

### A release under pressure

In ACG–DP, select the additional boundary at combined time 13:30.67, about 05:30.67 into the second file. Consecutive native frames 9916–9949 show blue releasing with white alongside. A different white player collects. Approximate interaction windows are 9921–9924 and 9934–9938. The 6 Hz analysis sees the previous blue contact at 9920, ball travel to a possible white contact at 9935 and the beginning of a sustained white spell at 9945. This example was missed by the camera change list. Whether the pressure forced the release or the ball was misdirected remains open. The app detects proximity and travel. Distinguishing the two white players here required visual inspection.

### Did the presser collect?

The Siege replay has 20 signals across 177 control spells. Seven show an opponent stepping towards the ball, one shows the ball moving towards an opponent, and twelve show sustained proximity. Six have tentative lineup links. The screen compares projected movement along the initial separation line with the actual change in distance. The ball can move laterally. The two projections need not sum to the change in distance.

At [01:33:38 in the Siege broadcast](https://www.twitch.tv/videos/2954983023?t=1h33m38s), two opponents appear near the prior control. This is a reconstruction from saved observations. Track 1307 closes and stays at least 9.7 m from the next observed controller across samples 3899 and 3900. Track 1295 ends at 3889. Camera track 2201 begins 0.47 m away at 3890 and continues into both collection samples. The panel offers a possible continuation only when the switch is consecutive, unique in both directions and physically plausible. The tracks remain separate in storage. No identity, tackle or cause is inferred. Distances are pitch estimates subject to calibration error.

### Ball replay

On the camera-only screen, a weak isolated detection more than 42 px from the midpoint of two trusted neighbours can be replaced for display. Four reliable flanking observations, plausible speeds and local direction checks are required. A contact, interruption or missing point suppresses repair. Dashed circles and the coordinate readout expose the substitution. Uncheck smoothing to inspect raw coordinates. In the two ACG–DP halves the four proposals were inspected against consecutive original frames around 7530 and 12330 in period one and 1445 and 13585 in period two. All fell within the recorded approximate visual tolerances of 9–14 px. These were selected during development. A held-out evaluation must also measure missed jumps and harm from smoothing genuine deflections.

## Reproduce

From the research root run `python -m siege_ai_v2.check_exchange_review` for the two control audits and hashed local video checks, `python -m siege_ai_v2.check_camera_timeline` for the camera browser and `python -m siege_ai_v2.check_match_log` for the radar browser. [Diagnostic output](validation/exchange-audit.json) records the source hashes, approximate labels and raw values. Those labels are human observations, not a fresh video inference run. The review requires the existing validation assets.

## Brief opposing contacts and selected checks

Two spells for the same team can hide a short exchange. Within an uninterrupted three-second gap, show any observed opposing contact with the ball. Eight intervals in Siege and four in ACG–DP qualify. In the [Siege sequence near 01:34:02](https://www.twitch.tv/videos/2954983023?t=1h34m02s), the earlier sampled review described grey bringing down a delivery and white regaining. The new view links white's prior control at 4027, a possible dark touch at 4033 and white control at 4040. This could also be a deflection. The short contact does not create two recoveries.

The diagnostic compares the ending sample of each short proposal, intervening touches and brief contact or return samples with earlier development labels within half a second either way. It excludes long intervals. It checks which teams occur within the window, without choosing the closest correct answer. Of 34 selected positive labels, 30 had only the expected side, 2 had both teams and 2 had neither. The misses were Siege samples 934 (sparse control before the challenge) and 1178 (the prior observation was over three seconds earlier). Two negative labels stayed clear. The third, sample 3075, had an unresolved camera proposal. Five uncertain labels were kept separate. These checks cover selected passages, reuse the development matches and do not estimate match-wide recall or precision.

### Masked camera check

Across five interleaved folds of ACG–DP, substitute a false weak peak for each of 1,950 detections over 0.90 confidence, keeping all four original flanks. Only 193 substitutions passed the display criteria. Among those, median difference from the withheld point was 2.83 px, p95 5.10 px and maximum 16.76 px. This is conditional agreement with the detector. It excludes the 1,757 abstentions. Native crops around the two largest differences (period one frames 12336–12354 and period two 2706–2724) show the ball descending and rising. Interpolation can flatten a bounce. No measurement of ball height is implied.
