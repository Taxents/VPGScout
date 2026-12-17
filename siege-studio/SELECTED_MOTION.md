# Following the selected player between camera sightings

The [local replay](validation/selected-review.html) has nine short paths in the selected player panel. Select a path and press **Replay path**. Gold marks simultaneous camera and radar evidence. White follows the candidate between sightings. The highlight ends at the final sighting. Single observations are still available separately.

## Evidence required

For a paired broadcast with the triangle layout and an eligible lobby candidate, the report starts with [selected-player sightings](STAR_IDENTITY.md). A conflicting lobby slot disqualifies the candidate. At both ends require a recent HUD read, four other camera anchors and agreement within 2.5 radar pixels. Check each consecutive pair of sightings up to three seconds apart at 6 Hz.

Every sample must contain one measured marker on the same fragment, with matching raw location, shape confidence and selected colour. Reject camera breaks, stationary intervals, interpolations, excessive motion, nearby competitors, ambiguous transitions in either direction and a second matching colour reachable from both ends. Join consecutive accepted intervals at shared sightings. Show paths spanning at least four frame intervals. Only the animation between samples is interpolated. No control, action, profile or rating receives the candidate identity.

## Real 11v11 check

Fixture 1664581, [Noir view at 30m13s](https://www.twitch.tv/videos/2953157619?t=1813s) and [opposite view around 55m18s](https://www.twitch.tv/videos/2953135352?t=3318s). At samples 1998–2003 all six locations match the second view. Three sampled radar images per source showed corresponding movement. Removing the middle camera sighting at 2001 preserved all six coordinates. This is a sampled comparison. A second view supports the position and cannot by itself prove the account.

Of 57 sightings, 20 bound nine paths with 50 intervening measured locations. Shifting the camera and HUD evidence together by ±1 or ±2 seconds produced zero paths in each control.

| Second broadcast | All positions | Between sightings |
|---|---:|---:|
| Matched | 26 | 20 |
| Usable comparison without a match | 16 | 10 |
| Weak team alignment or coverage | 15 | 11 |
| Outside comparison windows | 13 | 9 |

Nine unmatched locations had a strong opposing-feed marker at about 2.24 pixels. The two-pixel acceptance limit is unchanged. For seven supported blocks, omit all candidate times with a three-frame buffer and compare each side separately at offsets from −3 to +3 samples. All 14 comparisons favour the existing clock alignment. An offset selected to improve one player's path would degrade agreement elsewhere.

## Reproduction

Run `python -m siege_ai_v2.check_selected_motion` with the archived numeric inputs, then repeat with `--browser`. The archived page includes one extra empty terminal frame. The check verifies the source, start, frequency and empty tail before comparing the common interval. The live worker requires matching lengths. See [measurements](validation/selected-motion.json) for position sequences and timing controls. Chrome checked the ring coordinates, colours, fractional frames, endpoints and switching back to individual sightings. This check reuses the saved worker output and does not rerun video inference.

## Motion around a single sighting

Choose a sighting labelled **motion** and press **Replay around sighting**. Gold marks the chosen camera observation. White follows an anonymous marker for up to three seconds on each side. The two-anchor paths remain a separate control. Both features are review-only.

The [single-anchor tracker](../siege_ai_v2/selected_context.py) walks separately backward and forward from each camera sighting. It checks raw detections before filtering and requires continuous colour, shape, a unique nearest neighbour in both directions, the same observed fragment and adequate team coverage. Stop immediately at a cut, missing measurement, competing colour, conflicting sighting or disputed time. No gap is bridged for this highlight.

From 57 Noir sightings, 43 allowed at least four intervals of context. Overlapping clips contained 476 distinct timestamps, including 383 beyond the original sightings and two-anchor paths. The browser test checked 769 rendered positions including repetitions, boundaries and disabled buttons.

Following each initial sighting forward without consulting later sightings reached 17 distinct subsequent observations in 20 comparisons. All agreed with the projected camera position within 2.5 pixels. The camera selection itself required radar agreement and the original fragments were computed offline. This is a consistency check with substantial selection bias.

The other feed supported 113 of the 383 additional positions. There were 70 unmatched, 100 weak and 100 outside the available comparisons. A separate control took 223 additional positions with room for both shifts in accepted windows, without applying the per-frame peer count. There were 113 aligned matches, five when the other feed was 1.5 seconds early, four when late and one against the wrong team. The feeds show the same triangle shape for Noir with different colours. These results test localization and synchronization only. [Measurements](validation/selected-context.json) · [Test run](validation/test-context-all.txt).
