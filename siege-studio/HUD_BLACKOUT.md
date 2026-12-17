# Keeping camera-visible players through a radar blackout

[Replay](validation/blackout-review.html) · [Measured gaps](validation/blackout-visibility.json) · [Masked tests](validation/blackout-mask.json) · [Source at 1h26m41s](https://www.twitch.tv/videos/2954983023?t=5201s)

## Where to look

In Atlântico CF vs Siege, frames 1,396–1,401 contain no readable team or opponent radar markers. The camera still shows the formation near the penalty area. The radar comes back briefly before the next cut. Overhead colours remain visible on several players. This is a different problem from losing a player behind another marker.

The previous [coverage check](validation/flight-final-visibility.json) found 522 missing role passages across 4,767 live samples. Of these, 213 lasted up to one second with visible positions on both sides. Another 97 longer gaps accounted for 1,666 missing role samples. At play boundaries 146 gaps lacked continuous flanks. Six team resets affected 11 roles each. The report now shows these categories for each role and links each gap back to the original footage. The clock uses elapsed video time.

## How it works

The [recovery pass](../siege_ai_v2/hud_blackout.py) requires a continuous shot, complete radar loss for at most a second, reliable camera registration to the anonymous opposition at both ends, little camera movement and at least four stable same-colour endpoints. For every intervening camera frame a unique body from the correct kit must appear near the expected path. Contradictory overhead colours veto it. At least two colour checks must support the path, including one inside the missing interval. The movement comes from the projected feet with a linearly varying adjustment that removes the projection mismatch at either endpoint. Reject excess displacement, crossings, competing positions, disallowed identities and any path that would overwrite existing evidence.

The browser can show a colour estimate. The desktop has stricter identity requirements. It requires compatible names for these bridges and does not carry a player name onto a newly anonymous segment. Neither surface changes the underlying player log.

## Validation

The [mask test](../siege_ai_v2/check_blackout.py) limits the solver's access to the first and last radar frames, leaving camera bodies and overhead markers visible. On the first and second halves of the same stream it returned 187 and 206 paths from 1,262 and 1,336 eligible windows. Of 738 proposed locations, 728 had a sufficiently confident radar observation for comparison. Median disagreements were 0.342 and 0.373 nominal metres. The 95th percentiles were 0.843 and 0.837. No compared position was closer to another observed teammate. No substituted exit was accepted in 106 nearby-player challenges. These windows overlap. Thresholds were developed on this fixture, so the numbers describe a regression check. An independent broadcaster, explicit identity labels, and moving-camera dropouts are still needed.

Run `python -m siege_ai_v2.check_blackout` for the mask test. For a full local comparison run `python -m siege_ai_v2.check_live_worker --radar --paired`, then `python -m siege_ai_v2.check_blackout --worker` and `python -m siege_ai_v2.check_render_visibility blackout` with the archived flight comparison available.

## Result on the actual disappearance

The [new isolated worker](validation/blackout-worker.json) processed 900 seconds in 154.49 seconds. During the one-second loss the browser recovered CAM, LDM, LM and LB for six samples each. [Native playback](validation/native-blackout-final.txt) accepted only CAM. The three other paths went from a named to an anonymous track. RCB and RB came together without clear returning radar anchors. Attempting to keep both visible could exchange their identities.

Across the browser replay the missing count declined from 4,043 to 4,019 player samples. Blank team time declined from 20.5 to 19.5 seconds. All 11 were visible together for 2,828 of 4,767 live samples, still 59.3%. RCB had 2,415 raw, 1,770 estimated and 582 missing positions in 63 gaps. No marker dimmed or appeared twice in the seven intermediate animation checks for each matching pair of adjacent samples. This test cannot detect swaps between two plausible tracks. The camera control, ball timeline, control ledger and player log files matched the preceding worker byte for byte. The full suite passed [519 Python tests](validation/test-blackout-final.txt) and 35 native tests. Existing saved runs were left intact.

