# VPGScout

Local-first FC Pro Clubs / VPG tactical scouting desktop app + zero-trust shared cloud database.

## Architecture
- **Desktop App (`siege-studio/`)**: Native Rust + Slint UI with signed Ed25519 (`minisign`) GitHub Releases auto-updater (`src/update.rs`), local SQLite scouting store, and one-sided attacking heatmaps.
- **VOD & Telemetry Engine (`siege_engine/`, `siege_ai_v2/`)**: Local GPU-accelerated VOD processing (RadarNet-v5 ONNX, 5-way orientation consensus, scoreboard goal oracle, 11v11 global identity solver, pre-match lobby probe, and official EA Pro Clubs API sync).
- **Zero-Trust Cloud Master DB (`cloud/worker/`)**: Free-tier Cloudflare Workers + Cloudflare D1 API that shares verified official match telemetry across all VPGScout users without ever exposing DB credentials or uploading private user data.

## Security Guarantees
- **Signed Auto-Updates**: Every release binary (`vpgscout.update`) is signed in CI with `minisign` (Ed25519 + BLAKE2b-512) and bound to `version:X.Y.Z` in the signed trusted comment. The publish workflow runs zero project code.
- **Zero-Trust Cloud Sync**:
  - Clients hold zero DB credentials.
  - The Worker independently verifies every uploaded `match_id`, team ID, score, and participant list against the official VPG Public API.
  - Monotonic anti-downgrade overwrite ensures newer engine versions or higher-quality processing always win and older/malicious clients can never poison the master DB.
  - Private user data (`shortlists`, `squad_plans`, `club_contracts`, local file paths, credentials) is never read or transmitted.

## Release Flow
1. Generate a one-time signing keypair: `minisign -G -W -p vpgscout.pub -s vpgscout.key`
2. Paste line 2 of `vpgscout.pub` into `siege-studio/src/update.rs` (`PUBLIC_KEY`), and add `vpgscout.key` as GitHub Actions secret `MINISIGN_KEY` (plus `MINISIGN_PASSWORD` if passphrase-protected).
3. Cut a release: `.\tools\release.ps1 3.0.1`

## Cloud Master DB Setup (Free Tier)
See [cloud/worker/README.md](cloud/worker/README.md) for the 3-step Cloudflare Workers + D1 deployment.
