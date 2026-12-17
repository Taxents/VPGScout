# Today and saved passages

[Desktop capture](validation/today.png) · [Compact layout](validation/today-compact.png) · [Fixture library](FIXTURE_LIBRARY.md)

Today opens on Siege. The next three kickoffs use the configured local time zone and the cached VPG schedule. The league sync time indicates freshness. Refresh reads local data. Sync VPG fetches updates. The screen refreshes after a busy operation completes and when you return to Today.

**Scout opponent** opens the club dossier. Recent rows use club slugs and the current tracked season of each league. The dashboard excludes forfeits, unscored fixtures and future completions. A checked replay means the VOD window matches the fixture and source revision. It cannot guarantee that Twitch still serves the recording. The opponent preparation count covers the four displayed matches.

The club dossier now uses completed fixtures for the selected club slug and excludes future results. Statistical index leaders have at least five appearances. A low index by itself cannot establish a pressing target.

**Save place** in Fixtures writes one local bookmark to `data/studio-navigation.sqlite` next to the league database. Replace saved place overwrites this bookmark. Back history stays in memory. Resume from Today or Fixtures reloads the match, selected participant's VPG ID and source timestamp. If the VOD evidence changed, playback resets to the new opening. If the identity disappeared or is ambiguous, the lineup opens without a selected participant. No video or profile data is copied into the bookmark beyond the saved source metadata and participant ID.

**Activity** opens the existing queue. The dashboard surfaces current work, the gaming pause and lineup coverage as the worker reports them. Remaining work includes per-decision updates since last visit, tactical preparation clips, multiple saved investigations and more precise retry timing. The dashboard currently defaults to Siege.

The rendered test uses the local database with its own separate navigation store under validation. It verifies scheduled dates, earlier club membership, a real timestamp and participant across fresh windows, stale source rejection and an unavailable ID. The captures use a headless test window with background sync disabled, so global counters are placeholders in those screenshots.

## Installed build

The [release check](validation/native-today.json) ran the optimized executable with the software renderer and a temporary copy of the database. It responded and exited normally. All shortlist and squad-plan fields matched. Contract refresh timestamps changed, with all other contract fields preserved. The [install receipt](validation/today-install.json) records the verified replacement and [previous executable](backups/today-20261213T0109561505464Z/siege-studio.exe). The live database was not replaced.
