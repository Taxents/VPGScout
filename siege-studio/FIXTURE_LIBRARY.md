# Match navigation and private reviews

## Find a match

Open **Fixtures**. Search by team, league slug, fixture number, VPG username or player account number. Press Enter or choose **Find**. The list shows 32 matches per page, newest first. **Replay** selects fixtures with a current reviewed archive window. **Full lineups** and **Incomplete** use local sync status. A complete VPG lineup gives the starting point for identity checks. It does not establish a player's on-screen position or credit for any action.

Open a completed fixture from its score in Competitions or Clubs, or select **Fixture** on a queue row. The library covers played matches with scores in the current tracked seasons. Forfeits and future fixtures are excluded. The detail panel distinguishes an unchecked roster, an unavailable source and an empty response. Select a participant to see up to 20 recent appearances linked to the same VPG account, including historical names. Duplicate or missing account IDs cannot open another player's history.

Choose a scoreboard marker or adjust the replay time by ten seconds. **Open Twitch** builds a link to the original archive at that time. The marker is the observed scoreboard change. It may follow the action. Use **Back to lineups** after inspecting a player. If you followed an appearance to a different match, **Previous passage** restores the earlier participant and passage. The in-memory history holds 32 visits. A changed window resets the timestamp and requires a fresh check.

## Private collection

Open **Match Room**, then **+ Private review**. Enter a local recording path, two ordered half paths separated by `|`, or a public Twitch archive link. For Twitch, the optional `?t=1h34m54s` sets the start of a 20-minute analysis window. Enter two different club names and an optional label, then choose **Import privately**. The original source needs to remain accessible.

Local imports use ordered content hashes. Reopening the same recording with another label reuses the saved registration. A conflicting team pairing is rejected. Re-encoded copies may have different hashes. Twitch keys include the video ID and start time. The local registration contains the paths needed to resume. These paths stay in the local `runs/.private` collection. Output manifests omit the paths. The analysis uses an isolated SQLite file and a staging directory. A completed report enters Match Room with a `private_` prefix and cannot pass the league publication gate.

During a gaming pause, the import saves its registration. Once FC closes, select the saved **Resume** entry and choose **Import privately**. A retry restarts analysis. It does not resume a partially decoded frame stream. This version does not yet include private roster editing, audio cues for these imports, manual fixture linking or automatic alignment of alternate recordings.

## Verification

The [installed release](validation/library-install.json) matches the [smoke-tested executable](validation/native-library.json). The startup test used software rendering and an isolated copy with queue jobs disabled. The previous binary is in [the recovery folder](backups/r0-20261212T234244-381455Z). The build completed with 14 unused-code warnings. All six native tests and 207 Python tests passed.

- The [native tests](validation/test-library.txt) exercised the real 22-player ATLANTICO CF versus Siege lineup, selected the 0–1 scoreboard marker at [01:34:54](https://www.twitch.tv/videos/2954983023?t=1h34m54s), opened the away goalkeeper, followed another appearance and returned to the original player and timestamp. The test validates the URL and view state. It does not control Twitch playback.
- Software-rendered desktop previews show [the fixture](validation/fixture-library.png), [the minimum window size](validation/fixture-compact.png) and [the participant view](validation/fixture-player.png). The test harness leaves the unrelated global player counter at its default.
- [Private registration](validation/private-import.json) used both halves of fixture 1653934 with trial names in a temporary directory. Repeated registration yielded one item. The original recordings and protected database checksums matched after the test. [A separate CLI test](validation/private-cli.json) verified the saved state under a gaming pause. The [Python suite](validation/test-library-python.txt) tests staged publication with a simulated engine. End-to-end private inference still needs a run while FC is closed.

From the workspace, run `cargo test --manifest-path siege-studio/Cargo.toml --offline -- --include-ignored --nocapture` for the native tests including the local fixture. Run `python -m unittest discover -s siege_ai_v2 -t . -p "test_*.py"` for Python.

