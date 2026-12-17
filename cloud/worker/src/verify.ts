// Zero-trust validation, sanitization, and independent VPG ground-truth verification.

export interface OfficialFixture {
  match_id: number;
  home_team_id: number;
  away_team_id: number;
  home_score: number;
  away_score: number;
  is_complete: boolean;
  is_forfeit: boolean;
  participant_ids: number[];
  participant_teams?: Record<string, number>;
}

export interface TeamTacticRow {
  team_id: number;
  side: "home" | "away";
  possession_pct: number;
  field_tilt_pct: number;
  shots: number;
  xg: number;
  passes_made: number;
  passes_attempted: number;
  ppda: number | null;
  defensive_line_y: number | null;
}

export interface PlayerTacticRow {
  vpg_user_id: number;
  team_id: number;
  position: string | null;
  goals: number;
  assists: number;
  shots: number;
  xg: number;
  passes_made: number;
  passes_attempted: number;
  tackles: number;
  interceptions: number;
  avg_x: number | null;
  avg_y: number | null;
  attribution_confidence: number;
}

export interface EaPlayerStatRow {
  vpg_user_id: number;
  ea_match_id: string;
  pro_name: string;
  position: string | null;
  rating: number | null;
  goals: number;
  assists: number;
  shots: number;
  passes_made: number;
  passes_attempted: number;
  tackles_made: number;
  tackles_attempted: number;
  saves: number;
}

export interface AliasRow {
  vpg_user_id: number;
  alias_text: string;
  source: "ea_proclubs" | "lobby_verified";
}

export interface SanitizedMatchSubmission {
  match_id: number;
  engine_version: string;
  home_team_id: number;
  away_team_id: number;
  home_score: number;
  away_score: number;
  video_url: string | null;
  live_ticks: number;
  clean_ratio: number;
  attribution_ratio: number;
  ea_verified: boolean;
  team_tactics: TeamTacticRow[];
  player_tactics: PlayerTacticRow[];
  ea_stats: EaPlayerStatRow[];
  aliases: AliasRow[];
}

const ALLOWED_TOP_KEYS = new Set([
  "match_id",
  "engine_version",
  "home_team_id",
  "away_team_id",
  "home_score",
  "away_score",
  "video_url",
  "live_ticks",
  "clean_ratio",
  "attribution_ratio",
  "ea_verified",
  "team_tactics",
  "player_tactics",
  "ea_stats",
  "aliases",
  "device_id",
]);

const FORBIDDEN_SUBSTRINGS = [
  "shortlist",
  "squad_plan",
  "contract",
  "password",
  "secret",
  "cookie",
  "authorization",
  "bearer ",
  "file://",
  "c:\\",
  "d:\\",
  "/users/",
  "/home/",
];

const ALLOWED_VIDEO_HOSTS = new Set([
  "twitch.tv",
  "www.twitch.tv",
  "m.twitch.tv",
  "youtube.com",
  "www.youtube.com",
  "youtu.be",
  "kick.com",
  "www.kick.com",
  "vimeo.com",
  "streamable.com",
]);

export function parseSemver(v: string): [number, number, number] | null {
  const m = /^(\d{1,4})\.(\d{1,4})\.(\d{1,4})$/.exec(v.trim());
  if (!m) return null;
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

export function compareSemver(a: string, b: string): number {
  const pa = parseSemver(a);
  const pb = parseSemver(b);
  if (!pa || !pb) return 0;
  for (let i = 0; i < 3; i++) {
    if (pa[i] !== pb[i]) return pa[i] - pb[i];
  }
  return 0;
}

function asInt(val: unknown, min: number, max: number, name: string): number {
  if (typeof val !== "number" || !Number.isInteger(val) || val < min || val > max) {
    throw new Error(`Invalid integer field ${name}`);
  }
  return val;
}

function asNum(val: unknown, min: number, max: number, name: string): number {
  if (typeof val !== "number" || !Number.isFinite(val) || val < min || val > max) {
    throw new Error(`Invalid numeric field ${name}`);
  }
  return val;
}

function asOptNum(val: unknown, min: number, max: number, name: string): number | null {
  if (val === null || val === undefined) return null;
  return asNum(val, min, max, name);
}

function cleanStr(val: unknown, maxLen: number, name: string): string {
  if (typeof val !== "string") throw new Error(`Invalid string field ${name}`);
  const cleaned = val.replace(/[\u0000-\u001F\u007F]/g, "").trim();
  if (cleaned.length === 0 || cleaned.length > maxLen) {
    throw new Error(`String field ${name} length out of bounds`);
  }
  return cleaned;
}

function cleanOptStr(val: unknown, maxLen: number, name: string): string | null {
  if (val === null || val === undefined || val === "") return null;
  return cleanStr(val, maxLen, name);
}

function sanitizeVideoUrl(val: unknown): string | null {
  if (val === null || val === undefined || val === "") return null;
  if (typeof val !== "string" || val.length > 300) {
    throw new Error("Invalid video_url");
  }
  let u: URL;
  try {
    u = new URL(val);
  } catch {
    throw new Error("Malformed video_url");
  }
  if (u.protocol !== "https:") {
    throw new Error("video_url must use https");
  }
  if (!ALLOWED_VIDEO_HOSTS.has(u.hostname.toLowerCase())) {
    throw new Error("video_url host is not in official allowlist");
  }
  return u.toString();
}

export function validateAndSanitizePayload(
  rawText: string,
  minEngineVersion: string,
): { submission: SanitizedMatchSubmission; deviceId: string } {
  const lower = rawText.toLowerCase();
  for (const bad of FORBIDDEN_SUBSTRINGS) {
    if (lower.includes(bad)) {
      throw new Error(`Rejected payload containing forbidden private field or path: ${bad}`);
    }
  }

  let body: unknown;
  try {
    body = JSON.parse(rawText);
  } catch {
    throw new Error("Malformed JSON body");
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    throw new Error("Payload must be a JSON object");
  }
  const obj = body as Record<string, unknown>;
  for (const key of Object.keys(obj)) {
    if (!ALLOWED_TOP_KEYS.has(key)) {
      throw new Error(`Unexpected top-level field: ${key}`);
    }
  }

  const engineVersion = cleanStr(obj.engine_version, 24, "engine_version");
  if (!parseSemver(engineVersion)) {
    throw new Error("engine_version must be semver X.Y.Z");
  }
  if (compareSemver(engineVersion, minEngineVersion) < 0) {
    throw new Error(`engine_version ${engineVersion} is below minimum ${minEngineVersion}`);
  }

  const matchId = asInt(obj.match_id, 1, 999_999_999, "match_id");
  const homeTeamId = asInt(obj.home_team_id, 1, 999_999_999, "home_team_id");
  const awayTeamId = asInt(obj.away_team_id, 1, 999_999_999, "away_team_id");
  if (homeTeamId === awayTeamId) throw new Error("home_team_id and away_team_id cannot match");

  const homeScore = asInt(obj.home_score, 0, 30, "home_score");
  const awayScore = asInt(obj.away_score, 0, 30, "away_score");
  const videoUrl = sanitizeVideoUrl(obj.video_url);
  const liveTicks = asInt(obj.live_ticks, 0, 25_000, "live_ticks");
  const cleanRatio = asNum(obj.clean_ratio, 0, 1, "clean_ratio");
  const attributionRatio = asNum(obj.attribution_ratio, 0, 1, "attribution_ratio");
  const eaVerified = Boolean(obj.ea_verified);
  const deviceId = cleanOptStr(obj.device_id, 64, "device_id") ?? "anonymous";

  if (!Array.isArray(obj.team_tactics) || obj.team_tactics.length > 2) {
    throw new Error("team_tactics must be an array of at most 2 rows");
  }
  const teamTactics: TeamTacticRow[] = obj.team_tactics.map((row, idx) => {
    if (!row || typeof row !== "object") throw new Error(`Invalid team_tactics[${idx}]`);
    const r = row as Record<string, unknown>;
    const side = r.side === "home" || r.side === "away" ? r.side : (() => {
      throw new Error(`Invalid team_tactics[${idx}].side`);
    })();
    const teamId = asInt(r.team_id, 1, 999_999_999, `team_tactics[${idx}].team_id`);
    if (teamId !== homeTeamId && teamId !== awayTeamId) {
      throw new Error(`team_tactics[${idx}].team_id does not match fixture teams`);
    }
    const passesMade = asInt(r.passes_made, 0, 1200, `team_tactics[${idx}].passes_made`);
    const passesAtt = asInt(r.passes_attempted, 0, 1500, `team_tactics[${idx}].passes_attempted`);
    if (passesMade > passesAtt) throw new Error(`team_tactics[${idx}] passes_made > passes_attempted`);
    return {
      team_id: teamId,
      side,
      possession_pct: asNum(r.possession_pct, 0, 100, `team_tactics[${idx}].possession_pct`),
      field_tilt_pct: asNum(r.field_tilt_pct, 0, 100, `team_tactics[${idx}].field_tilt_pct`),
      shots: asInt(r.shots, 0, 80, `team_tactics[${idx}].shots`),
      xg: asNum(r.xg, 0, 20, `team_tactics[${idx}].xg`),
      passes_made: passesMade,
      passes_attempted: passesAtt,
      ppda: asOptNum(r.ppda, 0, 100, `team_tactics[${idx}].ppda`),
      defensive_line_y: asOptNum(r.defensive_line_y, 0, 100, `team_tactics[${idx}].defensive_line_y`),
    };
  });

  if (!Array.isArray(obj.player_tactics) || obj.player_tactics.length > 22) {
    throw new Error("player_tactics must be an array of at most 22 players");
  }
  const playerTactics: PlayerTacticRow[] = obj.player_tactics.map((row, idx) => {
    if (!row || typeof row !== "object") throw new Error(`Invalid player_tactics[${idx}]`);
    const r = row as Record<string, unknown>;
    const teamId = asInt(r.team_id, 1, 999_999_999, `player_tactics[${idx}].team_id`);
    if (teamId !== homeTeamId && teamId !== awayTeamId) {
      throw new Error(`player_tactics[${idx}].team_id does not match fixture teams`);
    }
    const passesMade = asInt(r.passes_made, 0, 300, `player_tactics[${idx}].passes_made`);
    const passesAtt = asInt(r.passes_attempted, 0, 350, `player_tactics[${idx}].passes_attempted`);
    if (passesMade > passesAtt) throw new Error(`player_tactics[${idx}] passes_made > passes_attempted`);
    return {
      vpg_user_id: asInt(r.vpg_user_id, 1, 999_999_999, `player_tactics[${idx}].vpg_user_id`),
      team_id: teamId,
      position: cleanOptStr(r.position, 16, `player_tactics[${idx}].position`),
      goals: asInt(r.goals, 0, 25, `player_tactics[${idx}].goals`),
      assists: asInt(r.assists, 0, 25, `player_tactics[${idx}].assists`),
      shots: asInt(r.shots, 0, 40, `player_tactics[${idx}].shots`),
      xg: asNum(r.xg, 0, 12, `player_tactics[${idx}].xg`),
      passes_made: passesMade,
      passes_attempted: passesAtt,
      tackles: asInt(r.tackles, 0, 60, `player_tactics[${idx}].tackles`),
      interceptions: asInt(r.interceptions, 0, 60, `player_tactics[${idx}].interceptions`),
      avg_x: asOptNum(r.avg_x, 0, 100, `player_tactics[${idx}].avg_x`),
      avg_y: asOptNum(r.avg_y, 0, 100, `player_tactics[${idx}].avg_y`),
      attribution_confidence: asNum(
        r.attribution_confidence,
        0,
        1,
        `player_tactics[${idx}].attribution_confidence`,
      ),
    };
  });

  const rawEa = obj.ea_stats ?? [];
  if (!Array.isArray(rawEa) || rawEa.length > 22) {
    throw new Error("ea_stats must be an array of at most 22 rows");
  }
  const eaStats: EaPlayerStatRow[] = rawEa.map((row, idx) => {
    if (!row || typeof row !== "object") throw new Error(`Invalid ea_stats[${idx}]`);
    const r = row as Record<string, unknown>;
    return {
      vpg_user_id: asInt(r.vpg_user_id, 1, 999_999_999, `ea_stats[${idx}].vpg_user_id`),
      ea_match_id: cleanStr(r.ea_match_id, 48, `ea_stats[${idx}].ea_match_id`),
      pro_name: cleanStr(r.pro_name, 64, `ea_stats[${idx}].pro_name`),
      position: cleanOptStr(r.position, 24, `ea_stats[${idx}].position`),
      rating: asOptNum(r.rating, 0, 10, `ea_stats[${idx}].rating`),
      goals: asInt(r.goals, 0, 25, `ea_stats[${idx}].goals`),
      assists: asInt(r.assists, 0, 25, `ea_stats[${idx}].assists`),
      shots: asInt(r.shots, 0, 40, `ea_stats[${idx}].shots`),
      passes_made: asInt(r.passes_made, 0, 300, `ea_stats[${idx}].passes_made`),
      passes_attempted: asInt(r.passes_attempted, 0, 350, `ea_stats[${idx}].passes_attempted`),
      tackles_made: asInt(r.tackles_made, 0, 60, `ea_stats[${idx}].tackles_made`),
      tackles_attempted: asInt(r.tackles_attempted, 0, 80, `ea_stats[${idx}].tackles_attempted`),
      saves: asInt(r.saves, 0, 40, `ea_stats[${idx}].saves`),
    };
  });

  const playerIds = new Set<number>();
  for (const p of playerTactics) {
    if (playerIds.has(p.vpg_user_id)) {
      throw new Error(`Duplicate player_tactics vpg_user_id ${p.vpg_user_id}`);
    }
    playerIds.add(p.vpg_user_id);
  }
  const eaIds = new Set<number>();
  for (const e of eaStats) {
    if (eaIds.has(e.vpg_user_id)) {
      throw new Error(`Duplicate ea_stats vpg_user_id ${e.vpg_user_id}`);
    }
    eaIds.add(e.vpg_user_id);
  }

  const rawAliases = obj.aliases ?? [];
  if (!Array.isArray(rawAliases) || rawAliases.length > 22) {
    throw new Error("aliases must be an array of at most 22 rows");
  }
  const aliases: AliasRow[] = rawAliases.map((row, idx) => {
    if (!row || typeof row !== "object") throw new Error(`Invalid aliases[${idx}]`);
    const r = row as Record<string, unknown>;
    const src = r.source === "ea_proclubs" || r.source === "lobby_verified" ? r.source : (() => {
      throw new Error(`Invalid aliases[${idx}].source`);
    })();
    return {
      vpg_user_id: asInt(r.vpg_user_id, 1, 999_999_999, `aliases[${idx}].vpg_user_id`),
      alias_text: cleanStr(r.alias_text, 64, `aliases[${idx}].alias_text`),
      source: src,
    };
  });

  return {
    submission: {
      match_id: matchId,
      engine_version: engineVersion,
      home_team_id: homeTeamId,
      away_team_id: awayTeamId,
      home_score: homeScore,
      away_score: awayScore,
      video_url: videoUrl,
      live_ticks: liveTicks,
      clean_ratio: cleanRatio,
      attribution_ratio: attributionRatio,
      ea_verified: eaVerified,
      team_tactics: teamTactics,
      player_tactics: playerTactics,
      ea_stats: eaStats,
      aliases,
    },
    deviceId,
  };
}

/**
 * Compute authoritative quality score server-side (never trusted from client).
 */
export function computeServerQualityScore(sub: SanitizedMatchSubmission): number {
  const tickFactor = Math.min(1.0, sub.live_ticks / 4000.0);
  const eaBonus = sub.ea_verified && sub.ea_stats.length > 0 ? 0.1 : 0.0;
  const raw = sub.clean_ratio * 0.35 + sub.attribution_ratio * 0.35 + tickFactor * 0.2 + eaBonus;
  return Math.round(raw * 10000) / 10000;
}

/**
 * Monotonic anti-downgrade check: newer engine always wins; same engine must improve quality by >= 0.01.
 */
export function shouldOverwrite(
  existing: { engine_version: string; quality_score: number } | null,
  incomingVersion: string,
  incomingQuality: number,
): { allow: boolean; reason: string } {
  if (!existing) return { allow: true, reason: "new_match" };
  const cmp = compareSemver(incomingVersion, existing.engine_version);
  if (cmp > 0) return { allow: true, reason: `newer_engine:${existing.engine_version}->${incomingVersion}` };
  if (cmp < 0) return { allow: false, reason: `stale_engine:${incomingVersion}<${existing.engine_version}` };
  if (incomingQuality > existing.quality_score + 0.01) {
    return {
      allow: true,
      reason: `higher_quality:${existing.quality_score.toFixed(4)}->${incomingQuality.toFixed(4)}`,
    };
  }
  return {
    allow: false,
    reason: `not_better_quality:${incomingQuality.toFixed(4)}<=${existing.quality_score.toFixed(4)}`,
  };
}

function parseCachedParticipants(raw: unknown): { ids: number[]; teams: Record<string, number> } {
  try {
    const parsed = JSON.parse(String(raw || "[]"));
    if (Array.isArray(parsed)) {
      return { ids: parsed.filter((x) => typeof x === "number" && Number.isInteger(x) && x > 0), teams: {} };
    }
    if (parsed && typeof parsed === "object") {
      const obj = parsed as Record<string, unknown>;
      const ids = Array.isArray(obj.ids)
        ? obj.ids.filter((x): x is number => typeof x === "number" && Number.isInteger(x) && x > 0)
        : [];
      const teams: Record<string, number> = {};
      if (obj.teams && typeof obj.teams === "object" && !Array.isArray(obj.teams)) {
        for (const [k, v] of Object.entries(obj.teams as Record<string, unknown>)) {
          if (typeof v === "number" && Number.isInteger(v) && v > 0) teams[k] = v;
        }
      }
      return { ids, teams };
    }
  } catch {
    // ignore malformed cache
  }
  return { ids: [], teams: {} };
}

/**
 * Independently verify the match against official VPG Public API (cached in D1 for 24h).
 */
export async function verifyAgainstOfficialVpg(
  db: D1Database,
  vpgApiBase: string,
  sub: SanitizedMatchSubmission,
): Promise<OfficialFixture> {
  const cached = await db
    .prepare(
      `SELECT match_id, home_team_id, away_team_id, home_score, away_score,
              is_complete, is_forfeit, participant_ids_json, fetched_at
       FROM verified_vpg_fixtures WHERE match_id = ?1`,
    )
    .bind(sub.match_id)
    .first<Record<string, unknown>>();

  let fixture: OfficialFixture | null = null;
  if (cached && typeof cached.fetched_at === "string") {
    const ageMs = Date.now() - Date.parse(cached.fetched_at);
    const cachedParticipants = parseCachedParticipants(cached.participant_ids_json);
    if (
      Number.isFinite(ageMs) &&
      ageMs < 24 * 60 * 60 * 1000 &&
      cachedParticipants.ids.length > 0
    ) {
      fixture = {
        match_id: Number(cached.match_id),
        home_team_id: Number(cached.home_team_id),
        away_team_id: Number(cached.away_team_id),
        home_score: Number(cached.home_score),
        away_score: Number(cached.away_score),
        is_complete: Number(cached.is_complete) === 1,
        is_forfeit: Number(cached.is_forfeit) === 1,
        participant_ids: cachedParticipants.ids,
        participant_teams: cachedParticipants.teams,
      };
    }
  }

  if (!fixture) {
    const url = `${vpgApiBase.replace(/\/$/, "")}/matches/${sub.match_id}/`;
    const resp = await fetch(url, {
      headers: { Accept: "application/json", "User-Agent": "VPGScout-CloudVerifier/1.0" },
    });
    if (!resp.ok) {
      throw new Error(`Official VPG match ${sub.match_id} not found (HTTP ${resp.status})`);
    }
    const raw = (await resp.json()) as Record<string, unknown>;
    const m = (raw.data ?? raw.match ?? raw) as Record<string, unknown>;
    const homeTeamId = Number(
      m.home_team_id ?? m.home_id ?? (m.home_team as Record<string, unknown> | undefined)?.id ?? 0,
    );
    const awayTeamId = Number(
      m.away_team_id ?? m.away_id ?? (m.away_team as Record<string, unknown> | undefined)?.id ?? 0,
    );
    const homeScore = Number(m.home_score ?? m.home_team_score ?? -1);
    const awayScore = Number(m.away_score ?? m.away_team_score ?? -1);
    const status = String(m.status ?? "").toLowerCase();
    const isComplete = status === "complete" || status === "completed" || status === "finished" || (homeScore >= 0 && awayScore >= 0);
    const isForfeit = Boolean(m.is_forfeit) || status.includes("forfeit");

    if (!homeTeamId || !awayTeamId || homeScore < 0 || awayScore < 0) {
      throw new Error(`Official VPG match ${sub.match_id} is incomplete or malformed`);
    }

    const dataUrl = `${vpgApiBase.replace(/\/$/, "")}/matches/${sub.match_id}/data/`;
    const dataResp = await fetch(dataUrl, {
      headers: { Accept: "application/json", "User-Agent": "VPGScout-CloudVerifier/1.0" },
    });
    if (!dataResp.ok) {
      throw new Error(`Official VPG lineup ${sub.match_id} unavailable (HTTP ${dataResp.status})`);
    }
    const dataRaw = (await dataResp.json()) as unknown;
    const dataRows = Array.isArray(dataRaw)
      ? dataRaw
      : dataRaw && typeof dataRaw === "object" && Array.isArray((dataRaw as Record<string, unknown>).data)
        ? ((dataRaw as Record<string, unknown>).data as unknown[])
        : [];
    const participantIds = new Set<number>();
    const participantTeams: Record<string, number> = {};
    for (const item of dataRows) {
      if (item && typeof item === "object") {
        const r = item as Record<string, unknown>;
        const uid = Number(r.user_id ?? r.vpg_user_id ?? r.player_id ?? 0);
        if (uid > 0) {
          participantIds.add(uid);
          const tid = Number(r.team_id ?? 0);
          if (tid > 0) participantTeams[String(uid)] = tid;
        }
      }
    }
    if (participantIds.size === 0) {
      throw new Error(`Official VPG lineup ${sub.match_id} is empty`);
    }

    fixture = {
      match_id: sub.match_id,
      home_team_id: homeTeamId,
      away_team_id: awayTeamId,
      home_score: homeScore,
      away_score: awayScore,
      is_complete: isComplete,
      is_forfeit: isForfeit,
      participant_ids: Array.from(participantIds),
      participant_teams: participantTeams,
    };

    await db
      .prepare(
        `INSERT OR REPLACE INTO verified_vpg_fixtures
         (match_id, home_team_id, away_team_id, home_score, away_score,
          is_complete, is_forfeit, participant_ids_json, fetched_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)`,
      )
      .bind(
        fixture.match_id,
        fixture.home_team_id,
        fixture.away_team_id,
        fixture.home_score,
        fixture.away_score,
        fixture.is_complete ? 1 : 0,
        fixture.is_forfeit ? 1 : 0,
        JSON.stringify({ ids: fixture.participant_ids, teams: participantTeams }),
        new Date().toISOString(),
      )
      .run();
  }

  if (!fixture.is_complete || fixture.is_forfeit) {
    throw new Error("Only official completed non-forfeit VPG matches are accepted");
  }
  if (
    fixture.home_team_id !== sub.home_team_id ||
    fixture.away_team_id !== sub.away_team_id ||
    fixture.home_score !== sub.home_score ||
    fixture.away_score !== sub.away_score
  ) {
    throw new Error("Submitted teams or score do not match official VPG record");
  }
  if (fixture.participant_ids.length > 0) {
    const allowed = new Set(fixture.participant_ids);
    for (const p of sub.player_tactics) {
      if (!allowed.has(p.vpg_user_id)) {
        throw new Error(`Player ${p.vpg_user_id} is not an official participant in match ${sub.match_id}`);
      }
      const officialTeam = fixture.participant_teams?.[String(p.vpg_user_id)];
      if (officialTeam !== undefined && officialTeam !== p.team_id) {
        throw new Error(`Player ${p.vpg_user_id} is not on that official team in match ${sub.match_id}`);
      }
    }
    for (const e of sub.ea_stats) {
      if (!allowed.has(e.vpg_user_id)) {
        throw new Error(`EA stat player ${e.vpg_user_id} is not an official participant in match ${sub.match_id}`);
      }
    }
    for (const a of sub.aliases) {
      if (!allowed.has(a.vpg_user_id)) {
        throw new Error(`Alias player ${a.vpg_user_id} is not an official participant in match ${sub.match_id}`);
      }
    }
  }
  return fixture;
}
