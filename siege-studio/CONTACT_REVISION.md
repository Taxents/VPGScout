# Reviewing a contact

Open [ATLANTICO–Siege](validation/player-log.html) or [ACG–DP](validation/camera-travel.html). Under **Possession investigations**, choose a camera change, replay its buildup and select **Review contact**. The control table opens the same form.

1. Choose open play, retained possession, restart, loose ball or unclear. Leave the actor unknown when the original footage does not establish identity.
2. For a confirmed change, the last controller, challenger and first collector are separate roles. The same player can challenge and collect. They still represent one team gain. Last control alone does not establish responsibility.
3. Check the preview and write what you saw. **Apply review** updates the lineup and team counts. A report with tracked players also updates the player log. The replay button goes to the event boundary. It does not claim an exact touch time.
4. Undo and redo cover this session. **Review history** can reapply a past decision after a restart. Choose **Unreviewed** with a reason to return to the original proposal. The raw model record stays available.

Browser storage is local to the same report location, browser and profile. Autosave requires local storage and Web Locks. A stale tab must reload before editing. **Export review** keeps a portable copy. A different history cannot overwrite an existing one silently. Imported actor IDs must occur once on the correct side. Repeated corrections to an event replace its prior contribution. All manual summaries remain separate from scouting grades and model training.

## Rebuild a portable review

Run from the research root. Supply the actual exported file in place of the example path.

```powershell
python -m siege_ai_v2.contact_revision siege-studio/validation/match-log-rebuilt.json C:/path/to/possession-1658021-review.json
python -m siege_ai_v2.contact_revision siege-studio/validation/camera-travel-contacts.json C:/path/to/possession-1653934-review.json
```

For a new radar run use its `match-evidence.json`. For camera-only reports use the adjacent `*-contacts.json`. The command validates the source and computes the result from the exported revision history. Supplied aggregate totals are ignored. It writes one content-addressed `reviewed-*.json` next to the evidence. Repeating an identical import reuses it. The history, latest decisions, team gains and losses, surviving model event IDs, manual player entries and role counts are available together. Older exports without a history can first be loaded into a matching new viewer with no existing edits.

## Checks and boundaries

The automated assignments in the [browser test](validation/contact-revision-check.json) are synthetic. They exercise the real Siege control ledger in a temporary Chrome profile. The test changes collector, undoes and redoes, rejects a stale tab, restarts Chrome, checks the player and frame, and replays the same export twice. No actual player performance is inferred from this test. Camera-only coverage is tested separately by `siege_ai_v2.check_camera_timeline`.

Only camera proposals with a control event ID can be corrected this way. Additional boundaries and brief touches stay investigative leads. Changing an actor does not reassign the player's movement track or change the ball path. Older HTML files need regeneration to include these controls. League profiles and ratings do not consume these draft snapshots.
