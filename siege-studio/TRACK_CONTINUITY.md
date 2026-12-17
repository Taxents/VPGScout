# Track continuity before attribution

The [worker audit](../siege_ai_v2/continuity.py) runs on the observed pitch before actions and profiles are computed. New match briefs show track splits, single-sample player interruptions inside surviving tracks, remaining abrupt links and internal ball losses. The full breakdown is in `coverage.track_continuity`, including team totals, the longest observed run, ball outages, duplicate samples and up to twelve jump locations. Indices refer to samples in the exported match. A break in an individual track and a role missing from the rendered replay are different measurements. This check cannot see gaps between two unrelated IDs.

## What changed

- Camera fragments must be chronologically separate. Compare actual endpoint positions, reject joins over one second apart and cap simultaneous observations at eleven per side. The previous whole-view cap could discard a later fragment even when most of the team was off screen. Avoid assigning formation roles from more than ten outfield fragments at once.
- Split camera links before OCR when team membership changes, absence exceeds one second or distance exceeds 1.25 + 13 × elapsed seconds in nominal metres. Reset velocity at a split. The distance rule comes from the existing radar reach check. It is an engineering screen for suspicious movement.
- Split radar segments before velocity and name assignment. A candidate needs a checked camera agreement in the surviving piece, at least three readings and the original per-sample confidence checks. Marker and event evidence remain separate.
- Remove camera names with conflicting tracks, duplicate identities, ambiguous rosters, missing match IDs for players or the wrong side before event attribution. Exclude duplicate track IDs and imputed samples from camera heatmaps, speed and time observed. The normal camera finalizer already discards imputed player locations.

## Two archived VPG matches

[Numeric report](validation/continuity-audit.json) · [Regression tests](validation/test-continuity-all.txt)

| Check | Atlantico versus Siege 1658021 | Noir versus ACG 1664581 |
|---|---:|---:|
| Oriented or live world samples | 4,713 | 4,884 |
| Abrupt player links flagged before splitting | 26 | 227 |
| Total splits including absences | 100 | 2,293 |
| Single-sample losses inside surviving tracks | 3,626 | 1,136 |
| Internal ball interruptions | 347 | 678 |

Neither run had remaining links above the same distance threshold. Splitting changes which observations can share an ID. It does not repair localization errors, establish identity or add missing positions. The totals include both sides. All coordinates survived in both comparisons.

Atlantico was reconstructed from stored radar and camera observations. Of 25,398 candidate labels, 24,616 retained the same VPG user ID, role, symbol and sample. The other 782 lost eligibility. The check rebuilt the 22 player timelines, 12 possible possession changes and 85 movement examples without enabling player credit.

Noir used the archived final camera positions to test the split rule, including a 48.48 m jump in one sample. The split alone does not distinguish a bad calibration from a player swap. Earlier camera fragment selection and merging were exercised with controlled tracks. A fresh end-to-end video inference run is still needed to measure the change in recovered bodies, false detections and identity recall.

Run `python -X utf8 -m siege_ai_v2.check_continuity_report` with the local numeric fixtures. Both baseline frame sets must reproduce their archived simultaneous coverage before comparison. The audit alone took about 0.07–0.10 seconds per match on this machine. This excludes reconstruction and video inference. The changes apply to future worker runs. No saved match, installed cache or profile database was rewritten.
