# Player continuity in the viewer

[Match Room motion update](PLAYBACK_REPAIR.md) covers the paired radar release, transition fixes and updated counts. The verification figures below describe the earlier same-ID implementation.

The [whole-team tracking audit and redesign](TRACKING_REDESIGN.md) measures remaining interruptions across every role, including gaps that the same-ID test below cannot see.

The desktop Match Room starts in **Smooth** mode. Select **Raw** on the radar header to compare the original detections. In a saved lineup page, use **Smooth playback**. Dark centres on desktop player markers and dashed outlines on the lineup pitch indicate estimates. The back-three overlay starts off because the deepest three visible players can change when a marker disappears.

The desktop used to jump ahead to the next tracking sample. Playback now uses the last available sample for source time and blends toward the next one at each refresh. The preview clock uses the same convention. Raw frames still drive statistics, team shape, and event labels. No source footage has been changed.

- Recover short gaps only between matching track IDs on the same side, with compatible names, a reachable endpoint and room on the pitch. No extension through inactive footage, a known cut or a long gap. New worker exports record cut boundaries. Older exports can only use the boundaries already available to them.
- Fade entrances and exits when continuous motion is unsupported. A fade is a display transition and carries no evidence of a touch.
- In the standalone lineup page, incoming markers are drawn separately from the active sample. They cannot increase the sample count or change who is selected. Raw mode bypasses both fills and fades.

## Verification

The native test loads the existing ATLANTICO CF versus Siege run. Across 5,400 samples, it found 3,479 one-sample absences bracketed by the same ID in live play. It filled 3,270 and left 209 unresolved. Including longer gaps, it produced 5,763 estimated player positions. This measures continuity, not positional accuracy. The native tests also check cuts, implausible motion, missing play, name conflicts and the intermediate positions and opacity.

The standalone test runs the actual page in Chromium. It checks the interpolated midpoint opacity for 3,664 entrances and 3,585 exits outside cut boundaries. It also plays the camera gap, opponent movement and ball examples and switches back to original observations. See the [replay](validation/player-log.html) and [browser test output](validation/smooth-browser.txt).

