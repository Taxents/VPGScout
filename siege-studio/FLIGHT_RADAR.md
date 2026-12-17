# Ball flight, contact and replay

## What broke in a real match

In [Atlântico CF vs Siege, about 1:24:26](https://www.twitch.tv/videos/2954983023?t=1h24m26s), the ball travels on a long diagonal. The camera image briefly places the ball next to a player's boots. The radar and the passing sequence disagree with that apparent touch. The older worker created a short home possession at samples 583–585. The revised worker withholds those contacts. In [the touchline sequence around 1:24:34](https://www.twitch.tv/videos/2954983023?t=1h24m34s), a stray radar peak at sample 624 is about 45 nominal metres away from the adjacent path. The replacement follows the dribble.

These examples were inspected in short annotated frame sequences. The automated test covered a 900-second section at six camera samples per second. It was not a human review of every frame. Pitch distances use the app's 105 by 68 coordinate convention.

## Which ideas transfer to Clubs

[Ren and colleagues](https://strathprints.strath.ac.uk/29273/) model different ball motion phases. [Ponglertnapakorn and colleagues](https://openaccess.thecvf.com/content/CVPR2025W/CVSPORTS/papers/Ponglertnapakorn_Where_Is_The_Ball_3D_Ball_Trajectory_Estimation_From_2D_CVPRW_2025_paper.pdf) explicitly separate trajectory boundaries and height estimation. Both suggest checking for a change in motion before joining positions across a possible touch. Neither validates a height model for a moving EA camera or the game's simulated physics. Clubs provides an extra observation on the HUD. Use that observation to test the ground projection before considering a more expensive learned height model.

[FIFA's in-contest definition](https://www.fifatrainingcentre.com/en/resources-tools/football-language/in-contest/in-contest.php) allows a loose ball after an intervention. Tracking uncertainty is a separate issue. The software should distinguish a confirmed duel, a flying ball, and a missing observation. Only a verified intervention followed by demonstrated possession can support credit for a regain. An interception, a forced pass, and gathering the second ball can involve three different players. Missing evidence cannot identify any of them.

## Two uses of the same readings

- **Contact safety.** Before control decoding, fit the opposite kit's visible feet to its anonymous radar constellation. Compare the projected camera ball to a path assembled from the other ticks. Require three consecutive moving samples with similar horizontal coordinates and at least four nominal metres of consistent depth separation. The number describes separation on the projected pitch. It cannot measure ball height. Suppress apparent contacts, selected-player control and body-motion votes there. Split same-kit touch sequences at the flight. Keep the camera detections and both sets of coordinates for review.
- **Replay.** At 6 Hz, test observations surrounding the nominal sample on a 24 Hz time grid. Repeated decoded images can occupy multiple ticks. Test competing orange candidates, velocity, reversals, cuts and support from several positions. Where available, cross-check the camera transform against teammate markers with orange excluded. A physical jump alone does not select the bad endpoint. Look for an unsupported reading and contradictory projections or a supported alternative nearby. During stationary periods reject bad dots without adding motion. Preserve the raw frames. The browser exposes the original dot with smoothing off. The native playback cache only adds coordinates where the analytical world has no ball. Replay positions give no player credit.

## Validation design

Compare the same fixture and camera detections before and after the change. Remove the regular ball readings from the comparison pass and use only opposing marker rows at those times in the independent geometry fit. Compare the recovered subset with the withheld readings. This measures agreement on recoverable observations. Images from the same feed share errors, and a withheld measurement can itself be wrong. Actual precision requires independent annotation of positive and negative examples, including failed recoveries.

On the [earlier red-opponent broadcast](https://www.twitch.tv/videos/2954983023?t=1h2m56s), 901 of 1,445 readings were comparable. Median, 95th and 99th percentile disagreements were 0.541, 1.604 and 27.528 nominal metres. 44 exceeded 2.5 metres. This was an anonymous detector comparison using a single kit cluster for geometry. The generic VPG tag failed the production fixture check. No club or player was assigned. This is a different game from the same channel, with a different layout and weaker camera corroboration. The experiment cannot isolate which difference caused the tail. The new flight veto and staggered replay path are disabled on that layout.

## Reproduction

Run from the workspace with the local models, validation archives and GPU available. The worker uses a temporary database copy. Browser and native checks use generated local outputs.

```powershell
python -m siege_ai_v2.check_live_worker --radar --paired
python -m siege_ai_v2.check_flight_radar --latest
python -m siege_ai_v2.check_render_visibility blackout
python -m siege_ai_v2.check_flight_transfer
python -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'
siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture
```

## Final worker results

[Isolated worker](validation/flight-final-worker.json) · [Browser replay](validation/flight-final-review.html) · [Position audit](validation/flight-final-check.json) · [Visibility checks](validation/flight-final-visibility.json) · [Desktop tests](validation/native-flight-final.txt) · [Red comparison](validation/transfer-discs/flight-transfer.json)

The local RTX 4070 Ti run took 153.36 seconds for 900 seconds of footage and reported 1,148 MiB of peak reserved model memory. It returned REVIEW with zero player statistics and zero club motifs written. The independent radar check remains unsatisfied.

| Measurement | Previously | With flight checks |
|---|---:|---:|
| Browser ball samples | 2,041 | 2,505 |
| Internal browser gaps | 343 | 273 |
| Gaps longer than one second | 109 | 94 |
| Consecutive browser jumps over 7.5 nominal metres outside cuts | 13 | 0 |
| Desktop ball samples | 1,981 | 2,402 |
| Desktop visible-to-missing transitions within play | 304 | 258 |

Chrome checked 486 additional estimates, three replacements, 20 hidden readings and 160 flight warnings with the raw toggle. Eleven apparent contacts were withdrawn. No inference establishes that all eleven were false. The masked comparison matched 1,206 of 1,558 original readings with 0.420, 0.962 and 1.310 nominal metre disagreements at the median, 95th and 99th percentiles. Eight exceeded 2.5 metres. A lower gap count can result from removing isolated false sightings. The added coverage and the withheld samples must be reported together.

In the red layout, [the error audit](validation/transfer-discs/red-ball-errors.json) found 28 of 44 large disagreements within two nominal metres of an opponent marker. Of all 1,445 readings, 176 met that condition. These are descriptive counts with different denominators. At [3,889 seconds](https://www.twitch.tv/videos/2954983023?t=3889s) a red triangle occupies the area read as the ball. At [3,912 seconds](https://www.twitch.tv/videos/2954983023?t=3912s) a large yellow landing target moves behind the radar. Its centre matches the original readings at 816–818. Bright colour alone cannot reject that symbol because 853 of 1,445 observations meet the same brightness check. The next discriminator should measure the cross's width and outline against the tiny HUD template. Evaluate on a separate broadcaster and include actual touches next to red players before changing the reader.

