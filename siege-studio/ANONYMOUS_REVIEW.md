# Camera review when broadcast names disagree

[WOLFREAL SPORTEC against PIRATE ESPORT](validation/anonymous-1656073/lineup.html) is a local review of [the original broadcast](https://www.twitch.tv/videos/2955082351?t=42s). The scoreboard read WLF and PRT. The VPG abbreviations were WRS and PSP. Only PIRATE had a match lineup in the local database. No player was credited.

## Limits on automatic use

The worker can retain an anonymous camera review when the normal abbreviation check fails. It requires a completed, unique fixture, a matching job and archive, a club channel with the opponent named in the title, a compatible kickoff and recording length, ordered three-letter consonant tags, stable kit colours, strong scoreboard agreement, a complete clock and a matching score. These checks do not register an alias. An unresolved kit mapping prevents team review. Unverified automatic runs skip name recognition and identity assignment and fail the publication check.

The camera coordinates move with the broadcast. The camera-only view shows the ball and contact outlines. It cannot reconstruct all 22 players. The replay interpolates plausible adjacent ball positions and marks isolated corrections. Turn off **Smooth camera playback** to inspect the original samples. Under **Possession wins under review**, select a time to replay a change or a gap button to inspect the first failed continuity check. Jump warnings use screen displacement and can also reflect camera motion.

## Validation

The local fast screen processed 6,320 samples at 6 Hz, including 762 seconds classified as live. Streaming, lobby probing and coverage checks took 49.63 seconds. Camera screening took 61.82 seconds. The 111.51 second total applies to this fast screen on this machine. Full automatic analysis uses a different detector and has no timing claim here.

Of 14 proposed changes, four passed the strict movement checks. Four had missing samples, two had large position jumps, two lacked sustained movement and two had brief contacts. These are machine results without independent touch labels. The diagnostic buttons and interpolated positions do not affect counts, evidence keys or ratings.

Run `python -X utf8 -m siege_ai_v2.check_anonymous` to rebuild from the saved evidence and check playback in Chrome. The test compares the entire control ledger before and after rendering. The real-footage acquisition test is `siege_ai_v2.check_partial_fixture` and depends on the archive remaining available and the local fixture records remaining unchanged.
