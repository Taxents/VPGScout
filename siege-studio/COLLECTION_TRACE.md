# Following the ball through a change of control

Open the [local match review](validation/collection-trace-review.html) and choose **Tracked contacts** in the exchange review. The anonymous track numbers apply only within this reconstruction. Use the movement and collection buttons to compare the times. The recorded controls remain unchanged.

## A case where the distinction matters

In [Atlântico CF versus Siege at 1h33m38s](https://www.twitch.tv/videos/2954983023?t=5618s), selected source frames show black in possession and white moving away with the ball. That visual check covers a short sequence. It establishes neither the cause of the loss nor the identity of the tackler.

* The last established away contact occurred at sample 3889. Two opponents had been near the controlled ball. At collection, one of those tracks was 9.7 nominal metres from the collector. The other ended 0.47 m from the next camera observation across a one-sample handoff. This supports a possible continuation. The IDs remain separate.
* From 3890 through 3898 the projected feet of home track 1926 moved 7.42 m alongside the radar ball. The largest observed separation was 2.04 m. Camera proposal 18 ends at 3895. The ledger establishes home control from contacts at 3899 and 3900. The viewer links both records in both directions. Neither establishes the instant of the decisive intervention.
* In the separate sequence at sample 5320 the method identifies tracks on both sides of the change, with insufficient intervening evidence for the movement overlay.

## Evidence rules

The [reader](../siege_ai_v2/collection_trace.py) requires a unique controller on the first two or final two contacts on each side independently. Each pair is at most 0.36 s apart. The transition must stay inside one live view within three seconds. A name requires a unique matching lineup member and backed identity throughout the contact interval. Anonymous camera tracks stay anonymous.

Work backwards from collection using contiguous camera feet and raw radar ball positions. Stop at a missing observation, a flight check, an opposing contact, competing close player or implausible step. Require at least three observations spanning 0.33 s, 1.5 m net movement each, direction cosine at least 0.8, separation at most 2.25 m and a 0.75 m lead over every observed alternative. Reject excessive backtracking. These provisional cutoffs measure consistency in calibrated pitch coordinates. Hidden competitors and projection errors remain possible. No estimated viewer locations enter this calculation.

## Verification

The [isolated worker](validation/collection-worker.json) processed 900 seconds of Twitch archive 2954983023 from 4970 s in 158.98 seconds with 1,148 MiB peak PyTorch reserved memory. The [trace check](validation/collection-trace.json) found 13 of 52 review records with at least one supported endpoint, 10 with a collecting track, four with both and one with sustained pre-collection movement. These 52 records include overlapping proposals. They are neither distinct confirmed losses nor a denominator for accuracy. The match stayed in review with zero profile writes.

Against the prior run, camera control, lineup control and lineup player files were byte identical. Only exchange review changed in the match evidence. The exported match differed in timings, with the corresponding checksum change in playback. Chrome checked 13 records, 18 seeks, one movement replay and both links. Reproduce with `python -m siege_ai_v2.check_collection_trace collection` then the same command with `--browser`. The [Python suite](validation/test-collection-all.txt) passed 539 tests. A second independently labelled match is still needed to estimate error rates.

