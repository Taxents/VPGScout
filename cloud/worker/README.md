# VPGScout Cloud Master DB (Cloudflare Workers + D1 — Free Tier)

Zero-trust shared scouting database so every VPGScout user automatically contributes their local VOD processing to one master database and syncs everyone else's verified results.

## Security Model
- **Zero credentials in the desktop app**: Clients never see DB credentials or raw SQL access.
- **Independent VPG ground-truth verification**: Before accepting any match upload, the Worker independently queries `https://api.virtualprogaming.com/public/match/{match_id}` (cached in D1) and verifies the match exists, is complete, is not a forfeit, matches the exact official teams & score, and that every submitted `vpg_user_id` is an official participant.
- **Monotonic anti-downgrade overwrite**: Quality score is computed **server-side**; a match is overwritten only if the upload has a strictly newer `engine_version` OR the same engine with a measurably higher quality score (`+0.01`). Outdated or malicious clients can never downgrade master records.
- **Strict public-data-only allowlist**: Rejects any payload with private fields (`shortlist`, `squad_plan`, `contract`, local file paths, tokens, etc.), enforces strict physical/statistical bounds, and caps request size at `256 KB`.
- **Abuse controls**: Per-IP sliding-window rate limits, `banned_devices` instant blocklist, 100% parameterized D1 queries, and immutable `cloud_upload_audit` logging.

## Free 3-Step Deploy (No Credit Card Required)
```powershell
cd cloud\worker
npm install
npx wrangler login
npx wrangler d1 create vpgscout-master
# Paste the returned database_id into wrangler.toml, then:
npm run db:init:remote
npm run deploy
```

Once deployed, set `VPGSCOUT_CLOUD_URL=https://vpgscout-cloud.<your-subdomain>.workers.dev` (or bake it into `siege_engine/cloud/sync.py` as `DEFAULT_CLOUD_URL`).
