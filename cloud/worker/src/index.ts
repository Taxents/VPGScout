import {
  computeServerQualityScore,
  shouldOverwrite,
  validateAndSanitizePayload,
  verifyAgainstOfficialVpg,
} from "./verify";

export interface Env {
  DB: D1Database;
  VPG_PUBLIC_API_BASE: string;
  MAX_SUBMITS_PER_HOUR: string;
  MAX_SYNCS_PER_HOUR: string;
  MAX_GLOBAL_SUBMITS_PER_HOUR?: string;
  MIN_ENGINE_VERSION: string;
}

const MAX_BODY_BYTES = 256 * 1024; // 256 KB hard cap

const SECURITY_HEADERS: Record<string, string> = {
  "Content-Type": "application/json; charset=utf-8",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Cache-Control": "no-store",
  "Referrer-Policy": "no-referrer",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
};

function jsonResp(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), { status, headers: SECURITY_HEADERS });
}

async function sha256Hex(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

async function checkRateLimit(
  db: D1Database,
  bucketKey: string,
  maxPerHour: number,
): Promise<boolean> {
  const nowSec = Math.floor(Date.now() / 1000);
  const windowSec = 3600;
  const row = await db
    .prepare("SELECT window_start, count FROM rate_limits WHERE bucket_key = ?1")
    .bind(bucketKey)
    .first<{ window_start: number; count: number }>();

  if (!row || nowSec - row.window_start >= windowSec) {
    await db
      .prepare("INSERT OR REPLACE INTO rate_limits (bucket_key, window_start, count) VALUES (?1, ?2, 1)")
      .bind(bucketKey, nowSec)
      .run();
    return true;
  }
  if (row.count >= maxPerHour) {
    return false;
  }
  await db
    .prepare("UPDATE rate_limits SET count = count + 1 WHERE bucket_key = ?1")
    .bind(bucketKey)
    .run();
  return true;
}

async function isBanned(db: D1Database, ipHash: string, deviceHash: string): Promise<boolean> {
  const hit = await db
    .prepare("SELECT hash FROM banned_devices WHERE hash = ?1 OR hash = ?2 LIMIT 1")
    .bind(ipHash, deviceHash)
    .first();
  return Boolean(hit);
}

async function logAudit(
  db: D1Database,
  matchId: number,
  ipHash: string,
  deviceHash: string,
  engineVersion: string,
  qualityScore: number,
  decision: string,
  reason: string,
): Promise<void> {
  await db
    .prepare(
      `INSERT INTO cloud_upload_audit
       (match_id, ip_hash, device_hash, engine_version, quality_score, decision, reason, created_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)`,
    )
    .bind(
      matchId,
      ipHash,
      deviceHash,
      engineVersion,
      qualityScore,
      decision,
      reason.slice(0, 240),
      new Date().toISOString(),
    )
    .run();
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    const method = request.method.toUpperCase();
    const clientIp = request.headers.get("CF-Connecting-IP") ?? "0.0.0.0";
    const ipHash = await sha256Hex(`ip:${clientIp}`);

    try {
      // GET /v1/health
      if (method === "GET" && url.pathname === "/v1/health") {
        const counter = await env.DB.prepare("SELECT last_seq FROM master_sync_counter WHERE id = 1").first<{
          last_seq: number;
        }>();
        const total = await env.DB.prepare("SELECT COUNT(*) as n FROM master_matches").first<{ n: number }>();
        return jsonResp({
          ok: true,
          service: "vpgscout-cloud",
          matches: total?.n ?? 0,
          latest_seq: counter?.last_seq ?? 0,
        });
      }

      // GET /v1/sync?since_seq=0&limit=100
      if (method === "GET" && url.pathname === "/v1/sync") {
        const maxSyncs = Number(env.MAX_SYNCS_PER_HOUR || "180");
        if (!(await checkRateLimit(env.DB, `sync:${ipHash}`, maxSyncs))) {
          return jsonResp({ ok: false, error: "rate_limited" }, 429);
        }
        const sinceSeq = Math.max(0, Number(url.searchParams.get("since_seq") ?? "0") || 0);
        const limit = Math.min(200, Math.max(1, Number(url.searchParams.get("limit") ?? "100") || 100));

        const rows = await env.DB.prepare(
          `SELECT match_id, sync_seq, engine_version, quality_score, payload_json, updated_at
           FROM master_matches
           WHERE sync_seq > ?1
           ORDER BY sync_seq ASC
           LIMIT ?2`,
        )
          .bind(sinceSeq, limit)
          .all<{
            match_id: number;
            sync_seq: number;
            engine_version: string;
            quality_score: number;
            payload_json: string;
            updated_at: string;
          }>();

        const items = (rows.results ?? []).map((r) => ({
          match_id: r.match_id,
          sync_seq: r.sync_seq,
          engine_version: r.engine_version,
          quality_score: r.quality_score,
          updated_at: r.updated_at,
          payload: JSON.parse(r.payload_json),
        }));
        const nextSeq = items.length > 0 ? items[items.length - 1].sync_seq : sinceSeq;
        return jsonResp({ ok: true, since_seq: sinceSeq, next_seq: nextSeq, count: items.length, matches: items });
      }

      // GET /v1/matches/:match_id
      const matchRoute = /^\/v1\/matches\/(\d{1,9})$/.exec(url.pathname);
      if (method === "GET" && matchRoute) {
        const matchId = Number(matchRoute[1]);
        const row = await env.DB.prepare(
          `SELECT match_id, sync_seq, engine_version, quality_score, payload_json, updated_at
           FROM master_matches WHERE match_id = ?1`,
        )
          .bind(matchId)
          .first<{
            match_id: number;
            sync_seq: number;
            engine_version: string;
            quality_score: number;
            payload_json: string;
            updated_at: string;
          }>();
        if (!row) return jsonResp({ ok: false, error: "not_found" }, 404);
        return jsonResp({
          ok: true,
          match_id: row.match_id,
          sync_seq: row.sync_seq,
          engine_version: row.engine_version,
          quality_score: row.quality_score,
          updated_at: row.updated_at,
          payload: JSON.parse(row.payload_json),
        });
      }

      // POST /v1/matches/submit
      if (method === "POST" && url.pathname === "/v1/matches/submit") {
        const ct = (request.headers.get("content-type") ?? "").toLowerCase();
        if (!ct.startsWith("application/json")) {
          return jsonResp({ ok: false, error: "unsupported_media_type" }, 415);
        }
        const origin = (request.headers.get("origin") ?? "").trim();
        if (origin && origin !== "https://vpgscout-cloud.taxents.workers.dev") {
          return jsonResp({ ok: false, error: "forbidden_origin" }, 403);
        }
        const contentLen = Number(request.headers.get("content-length") ?? "0");
        if (contentLen > MAX_BODY_BYTES) {
          return jsonResp({ ok: false, error: "payload_too_large" }, 413);
        }
        const rawText = await request.text();
        if (rawText.length > MAX_BODY_BYTES) {
          return jsonResp({ ok: false, error: "payload_too_large" }, 413);
        }

        const maxSubmits = Number(env.MAX_SUBMITS_PER_HOUR || "30");
        const maxGlobalSubmits = Number(env.MAX_GLOBAL_SUBMITS_PER_HOUR || "500");
        if (!(await checkRateLimit(env.DB, "submit-global", maxGlobalSubmits))) {
          return jsonResp({ ok: false, error: "rate_limited_global" }, 429);
        }
        if (!(await checkRateLimit(env.DB, `submit:${ipHash}`, maxSubmits))) {
          return jsonResp({ ok: false, error: "rate_limited" }, 429);
        }

        let submission;
        let deviceId: string;
        try {
          const parsed = validateAndSanitizePayload(rawText, env.MIN_ENGINE_VERSION || "5.0.0");
          submission = parsed.submission;
          deviceId = parsed.deviceId;
        } catch (err) {
          return jsonResp({ ok: false, error: "validation_failed", detail: String((err as Error).message) }, 400);
        }

        const deviceHash = await sha256Hex(`dev:${deviceId}`);
        if (!(await checkRateLimit(env.DB, `submit-dev:${deviceHash}`, maxSubmits))) {
          return jsonResp({ ok: false, error: "rate_limited_device" }, 429);
        }
        if (await isBanned(env.DB, ipHash, deviceHash)) {
          await logAudit(env.DB, submission.match_id, ipHash, deviceHash, submission.engine_version, 0, "rejected", "banned");
          return jsonResp({ ok: false, error: "forbidden" }, 403);
        }

        const qualityScore = computeServerQualityScore(submission);

        try {
          await verifyAgainstOfficialVpg(env.DB, env.VPG_PUBLIC_API_BASE, submission);
        } catch (err) {
          const reason = String((err as Error).message);
          await logAudit(
            env.DB,
            submission.match_id,
            ipHash,
            deviceHash,
            submission.engine_version,
            qualityScore,
            "rejected",
            reason,
          );
          return jsonResp({ ok: false, error: "official_verification_failed", detail: reason }, 422);
        }

        const existing = await env.DB.prepare(
          "SELECT engine_version, quality_score FROM master_matches WHERE match_id = ?1",
        )
          .bind(submission.match_id)
          .first<{ engine_version: string; quality_score: number }>();

        const decision = shouldOverwrite(existing, submission.engine_version, qualityScore);
        if (!decision.allow) {
          await logAudit(
            env.DB,
            submission.match_id,
            ipHash,
            deviceHash,
            submission.engine_version,
            qualityScore,
            "skipped",
            decision.reason,
          );
          return jsonResp({
            ok: true,
            accepted: false,
            reason: decision.reason,
            quality_score: qualityScore,
          });
        }

        const nowIso = new Date().toISOString();
        await env.DB.prepare("UPDATE master_sync_counter SET last_seq = last_seq + 1 WHERE id = 1").run();
        const seqRow = await env.DB.prepare("SELECT last_seq FROM master_sync_counter WHERE id = 1").first<{
          last_seq: number;
        }>();
        const nextSeq = seqRow?.last_seq ?? 1;

        await env.DB.prepare(
          `INSERT OR REPLACE INTO master_matches
           (match_id, sync_seq, engine_version, quality_score,
            home_team_id, away_team_id, home_score, away_score,
            video_url, live_ticks, clean_ratio, attribution_ratio, ea_verified,
            payload_json, contributor_hash, updated_at)
           VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16)`,
        )
          .bind(
            submission.match_id,
            nextSeq,
            submission.engine_version,
            qualityScore,
            submission.home_team_id,
            submission.away_team_id,
            submission.home_score,
            submission.away_score,
            submission.video_url,
            submission.live_ticks,
            submission.clean_ratio,
            submission.attribution_ratio,
            submission.ea_verified ? 1 : 0,
            JSON.stringify(submission),
            deviceHash.slice(0, 16),
            nowIso,
          )
          .run();

        for (const a of submission.aliases) {
          await env.DB.prepare(
            `INSERT INTO master_player_aliases (vpg_user_id, alias_text, source, confirmations, updated_at)
             VALUES (?1, ?2, ?3, 1, ?4)
             ON CONFLICT(vpg_user_id, alias_text) DO UPDATE SET
               confirmations = confirmations + 1,
               updated_at = excluded.updated_at`,
          )
            .bind(a.vpg_user_id, a.alias_text, a.source, nowIso)
            .run();
        }

        await logAudit(
          env.DB,
          submission.match_id,
          ipHash,
          deviceHash,
          submission.engine_version,
          qualityScore,
          "accepted",
          decision.reason,
        );

        return jsonResp({
          ok: true,
          accepted: true,
          sync_seq: nextSeq,
          quality_score: qualityScore,
          reason: decision.reason,
        });
      }

      return jsonResp({ ok: false, error: "not_found" }, 404);
    } catch {
      return jsonResp({ ok: false, error: "internal_error" }, 500);
    }
  },
};
