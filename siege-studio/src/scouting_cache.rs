//! A rating rebuild reads a consistent WAL snapshot. Expensive inference and
//! serialization target connection-local TEMP tables. Under the writer lock
//! check the revision again and copy only changed keys. Never retry by
//! overwriting a newer score, roster or release.
use ring::digest::{Context, SHA256};
use rusqlite::{Connection, OptionalExtension, Result, TransactionBehavior};
use std::sync::LazyLock;

const ROLES: &str = include_str!("scouting_roles.sql");
const SCOPE: &str = crate::scouting_scope::SCHEMA;
const ASSIGNMENTS: &str = include_str!("scouting_assignments.sql");
const OUTPUTS: &[(&str, &str)] = &[
    ("studio_appearance_index", "uid,match_id,name"),
    ("studio_fixture_health", "match_id"),
    ("studio_assignments", "uid,match_id"),
    ("player_ratings", "username"),
    ("studio_role_rows", "primary_pos,username"),
    ("studio_league_rows", "slug,selected,handle"),
];
// Output Elo, sync timestamps, notes, image IDs and queue progress must not
// invalidate a rebuild. A correction that keeps the row count fixed must.
const INPUTS: &[(&str,&str)] = &[
    ("player_matches","match_id,vpg_user_id,username,season,league_slug,team_name,team_slug,position_idx,team_formation,position,position_group,match_rating,passes_made,tackles_made,shots,goals,assists,saves,clean_sheet,red_card,team_gf,team_ga,is_forfeit,match_date"),
    ("fixtures","match_id,season,league_slug,kickoff_utc,status,home_team,home_slug,away_team,away_slug,home_score,away_score,is_forfeit"),
    ("player_meta","username,vpg_user_id,nationality,declared_pos,active_club,active_club_slug"),
    ("leagues","season,league_slug"),
    ("clubs","team_slug,team_name,current_league_slug"),
    ("league_tables","season,league_slug,team_name,team_slug,played"),
    ("vpg_leaderboards","season,league_slug,category,username,nationality,team_name,team_slug,position_group,rank_pos,points,matches_played,avg_rating,goals,assists,tackles_made,passes_made,saves,clean_sheet,red_card"),
    ("studio_board_rows","league_slug,season,category,rank_pos,username,team_slug,team_name,nationality,matches_played,points,rating_sum,metrics"),
    ("studio_board_snapshots","league_slug,season,category"),
    ("studio_aliases","handle,vpg_user_id"),
];

static MODEL: LazyLock<String> = LazyLock::new(|| {
    let mut h = Context::new(&SHA256);
    for text in [
        include_str!("rating.rs"),
        include_str!("scouting_cache.rs"),
        include_str!("scouting_stats.rs"),
        include_str!("scouting_season.rs"),
        include_str!("scouting_attributes.rs"),
        include_str!("scouting_scope.rs"),
        include_str!("scouting_history.rs"),
        include_str!("identity.rs"),
        include_str!("library.rs"),
        include_str!("../../config/taxonomy.json"),
        ROLES,
        SCOPE,
        ASSIGNMENTS,
        crate::scouting_stats::QUERY,
    ] {
        h.update(text.as_bytes());
    }
    h.finish().as_ref().iter().map(|b| format!("{b:02x}")).collect()
});

fn present(c: &Connection, kind: &str, name: &str) -> Result<bool> {
    c.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type=?1 AND name=?2)", [kind, name], |r| {
        r.get(0)
    })
}

fn triggers(c: &Connection, install: bool) -> Result<bool> {
    let mut changed = false;
    if install {
        c.execute_batch(SAMPLE_SCHEMA)?;
    }
    for &(table, inputs) in INPUTS {
        if !present(c, "table", table)? {
            continue;
        }
        for op in ["INSERT", "DELETE", "UPDATE"] {
            let name = format!("studio_dirty_{table}_{op}");
            if present(c, "trigger", &name)? {
                continue;
            }
            if !install {
                return Ok(true);
            }
            let mut when = String::new();
            if op == "UPDATE" {
                let mut statement = c.prepare(&format!("PRAGMA table_info({table})"))?;
                let columns = statement
                    .query_map([], |r| r.get::<_, String>(1))?
                    .collect::<Result<std::collections::HashSet<_>>>()?;
                let fields: Vec<_> = inputs.split(',').filter(|key| columns.contains(*key)).collect();
                if !fields.is_empty() {
                    when = format!(
                        " WHEN {}",
                        fields
                            .iter()
                            .map(|k| format!("OLD.{k} IS NOT NEW.{k}"))
                            .collect::<Vec<_>>()
                            .join(" OR ")
                    );
                }
            }
            let mut dirty = String::new();
            if matches!(table, "fixtures" | "player_matches" | "leagues") {
                for side in ["OLD", "NEW"] {
                    if (side == "OLD" && op == "INSERT") || (side == "NEW" && op == "DELETE") {
                        continue;
                    }
                    let mid = if table == "leagues" { "-1".to_string() } else { format!("{side}.match_id") };
                    dirty+=&format!("INSERT INTO studio_changed_fixtures(mid) SELECT {mid}
                        WHERE {mid} IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid={mid}); ");
                }
            }
            c.execute_batch(&format!(
                "CREATE TRIGGER {name} AFTER {op} ON {table}{when}
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; {dirty} END;"
            ))?;
            changed = true;
        }
    }
    Ok(changed)
}

// Large stats fields spill to overflow pages at the much smaller key
// threshold of WITHOUT ROWID tables. Only the two generated wide projections
// are eligible. Preserve the prior cache verbatim, including its indexes.
// Unknown dependencies or a prior rollback copy always take precedence.
fn repack(c: &Connection, table: &str, view: &str) -> Result<bool> {
    let old = format!("{table}_pre_v3");
    let Some(sql) = c
        .query_row("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", [table], |r| {
            r.get::<_, String>(0)
        })
        .optional()?
    else {
        return Ok(false);
    };
    if !sql.trim_end().ends_with("WITHOUT ROWID") || present(c, "table", &old)? {
        return Ok(false);
    }
    if c.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type IN ('view','trigger')
            AND instr(lower(sql),?1)>0 AND name<>?2)",
        [table, view],
        |r| r.get::<_, bool>(0),
    )? {
        return Ok(false);
    }
    c.execute_batch(&format!(
        "DROP VIEW IF EXISTS {view};
        ALTER TABLE main.{table} RENAME TO {old};"
    ))?;
    Ok(true)
}

fn restore_projection(c: &Connection, table: &str) -> Result<()> {
    c.execute_batch(&format!("INSERT INTO main.{table} SELECT * FROM main.{table}_pre_v3;"))?;
    let exact = c.query_row(
        &format!(
            "SELECT (SELECT count(*) FROM {table})=
        (SELECT count(*) FROM {table}_pre_v3) AND NOT EXISTS(
        SELECT * FROM {table}_pre_v3 EXCEPT SELECT * FROM {table})"
        ),
        [],
        |r| r.get::<_, bool>(0),
    )?;
    if !exact {
        return Err(rusqlite::Error::InvalidQuery);
    }
    Ok(())
}

pub fn install(c: &mut Connection) -> Result<()> {
    let mode: String = c.query_row("PRAGMA journal_mode", [], |r| r.get(0))?;
    if mode != "wal" && mode != "memory" {
        c.execute_batch("PRAGMA journal_mode=WAL;")?;
    }
    let installed = present(c, "table", "studio_rating_schema")?
        && c.query_row(
            "SELECT EXISTS(SELECT 1 FROM studio_rating_schema WHERE model=?1)",
            [MODEL.as_str()],
            |r| r.get::<_, bool>(0),
        )?
        && ["studio_role_cards", "studio_reported_matches", "studio_scoped_cards"]
            .iter()
            .all(|v| present(c, "view", v).unwrap_or(false));
    if installed
        && ["studio_sample_cache", "studio_sample_fixtures", "studio_changed_fixtures",
            "studio_index_shape", "studio_index_stamp"]
            .iter()
            .all(|t| present(c, "table", t).unwrap_or(false))
        && !triggers(c, false)?
    {
        return Ok(());
    }
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    tx.execute_batch(
        "CREATE TABLE IF NOT EXISTS studio_data_version(
        key TEXT PRIMARY KEY, val INTEGER NOT NULL, updated_utc TEXT NOT NULL);
        INSERT OR IGNORE INTO studio_data_version VALUES('vpg_rev',0,CURRENT_TIMESTAMP);
        INSERT OR IGNORE INTO studio_data_version VALUES('video_rev',0,CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS studio_rating_schema(model TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS studio_index_stamp(id INTEGER PRIMARY KEY,
          digest TEXT NOT NULL,cards INTEGER NOT NULL,roles INTEGER NOT NULL,appearances INTEGER NOT NULL);",
    )?;
    if !installed {
        let roles = repack(&tx, "studio_role_rows", "studio_role_cards")?;
        let leagues = repack(&tx, "studio_league_rows", "studio_scoped_cards")?;
        tx.execute_batch(ROLES)?;
        tx.execute_batch(SCOPE)?;
        if roles {
            restore_projection(&tx, "studio_role_rows")?;
        }
        if leagues {
            restore_projection(&tx, "studio_league_rows")?;
        }
        for &(table, _) in INPUTS {
            for op in ["INSERT", "DELETE", "UPDATE"] {
                tx.execute_batch(&format!("DROP TRIGGER IF EXISTS studio_dirty_{table}_{op};"))?;
            }
        }
        tx.execute("DELETE FROM studio_rating_schema", [])?;
        tx.execute("INSERT INTO studio_rating_schema VALUES(?1)", [MODEL.as_str()])?;
    }
    if triggers(&tx, true)? || !installed {
        tx.execute("INSERT OR IGNORE INTO studio_changed_fixtures VALUES(-1)", [])?;
        tx.execute(
            "UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP WHERE key='vpg_rev'",
            [],
        )?;
    }
    tx.commit()
}

pub fn fingerprint(c: &Connection) -> Result<String> {
    // Crossing a kickoff changes eligibility even without a database write.
    c.query_row(
        "SELECT val,(SELECT count(*) FROM fixtures WHERE status='complete'
             AND is_forfeit=0 AND julianday(kickoff_utc)<julianday('now'))
             FROM studio_data_version WHERE key='vpg_rev'",
        [],
        |r| Ok(format!("{}:{}:{}", MODEL.as_str(), r.get::<_, i64>(0)?, r.get::<_, i64>(1)?)),
    )
}

// A withdrawal changes the evidence projections, never the numerical VPG
// model. Still protect a model rebuild racing a publication with a CAS.
pub fn video_revision(c: &Connection) -> Result<i64> {
    c.query_row("SELECT val FROM studio_data_version WHERE key='video_rev'", [], |r| r.get(0))
}

pub fn current(c: &Connection, key: &str) -> Result<Option<usize>> {
    let rows = c.query_row(
        "SELECT cards FROM studio_index_stamp WHERE id=1 AND digest=?1
        AND cards=(SELECT count(*) FROM player_ratings)
        AND roles=(SELECT count(*) FROM studio_role_rows)
        AND appearances=(SELECT count(*) FROM studio_appearance_index)",
        [key],
        |r| r.get(0),
    )
    .optional()?;
    if rows.is_some() && !intact(c)? {
        return Ok(None);
    }
    Ok(rows)
}

// A user can remove disposable cache rows without changing any provider
// input. A partial cache must not become the next full-season denominator.
fn intact(c: &Connection) -> Result<bool> {
    c.query_row(
        "SELECT EXISTS(SELECT 1 FROM studio_index_shape WHERE id=1
        AND samples=(SELECT count(*) FROM studio_sample_cache)
        AND fixtures=(SELECT count(*) FROM studio_sample_fixtures)
        AND jobs=(SELECT count(*) FROM studio_assignments)
        AND health=(SELECT count(*) FROM studio_fixture_health)
        AND leagues=(SELECT count(*) FROM studio_league_rows)
        AND appearances=(SELECT count(*) FROM studio_appearance_index))",
        [],
        |r| r.get(0),
    )
}

pub fn put(c: &Connection, key: &str) -> Result<()> {
    c.execute(
        "INSERT OR REPLACE INTO studio_index_shape VALUES(1,
        (SELECT count(*) FROM studio_sample_cache),(SELECT count(*) FROM studio_sample_fixtures),
        (SELECT count(*) FROM studio_assignments),(SELECT count(*) FROM studio_fixture_health),
        (SELECT count(*) FROM studio_league_rows),(SELECT count(*) FROM studio_appearance_index))",
        [],
    )?;
    c.execute(
        "INSERT OR REPLACE INTO studio_index_stamp VALUES (1,?1,
        (SELECT count(*) FROM player_ratings),(SELECT count(*) FROM studio_role_rows),
        (SELECT count(*) FROM studio_appearance_index))",
        [key],
    )?;
    c.execute(
        "INSERT OR REPLACE INTO studio_data_version SELECT 'rating_built_rev',val,
        CURRENT_TIMESTAMP FROM studio_data_version WHERE key='vpg_rev'",
        [],
    )?;
    Ok(())
}

// This table is a disposable projection. One trigger dirties a whole fixture,
// since a correction to one score can change eligibility for both teams.
const SAMPLE_SCHEMA: &str = "
    CREATE TABLE IF NOT EXISTS studio_index_shape(
        id INTEGER PRIMARY KEY,samples INTEGER NOT NULL,fixtures INTEGER NOT NULL,
        jobs INTEGER NOT NULL,health INTEGER NOT NULL,leagues INTEGER NOT NULL,
        appearances INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS studio_changed_fixtures(mid INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS studio_sample_fixtures(mid INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS studio_sample_cache(
        uid INTEGER,match_id INTEGER,username TEXT,position TEXT,evidence TEXT,season TEXT,
        lineup_linked INTEGER,league_slug TEXT,match_rating REAL,passes_made,tackles_made,
        shots,goals,assists,saves,clean_sheet,keeper_goals,red_card,club TEXT,team_slug TEXT,played TEXT);
    CREATE INDEX IF NOT EXISTS studio_sample_fixture ON studio_sample_cache(match_id);
    CREATE INDEX IF NOT EXISTS studio_sample_chronological ON studio_sample_cache(played,match_id,uid);
";
const FIELDS: &str = "uid,match_id,username,position,evidence,season,lineup_linked,league_slug,
    match_rating,passes_made,tackles_made,shots,goals,assists,saves,clean_sheet,
    keeper_goals,red_card,club,team_slug,played";

fn stage_samples(c: &Connection, force: bool) -> Result<()> {
    c.execute_batch("CREATE TEMP TABLE eligible(mid INTEGER PRIMARY KEY);
        INSERT INTO eligible SELECT match_id FROM fixtures WHERE status='complete'
            AND is_forfeit=0 AND julianday(kickoff_utc)<julianday('now');
        CREATE TEMP TABLE changed(mid INTEGER PRIMARY KEY);
        INSERT INTO changed SELECT mid FROM main.studio_changed_fixtures WHERE mid<>-1;
        INSERT OR IGNORE INTO changed SELECT mid FROM eligible EXCEPT SELECT mid FROM main.studio_sample_fixtures;
        INSERT OR IGNORE INTO changed SELECT mid FROM main.studio_sample_fixtures EXCEPT SELECT mid FROM eligible;")?;
    let rebuild = force || !intact(c)?
        || c.query_row("SELECT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=-1)", [], |r| {
            r.get::<_, bool>(0)
        })?;
    if rebuild {
        c.execute_batch(
            "INSERT OR IGNORE INTO changed SELECT mid FROM eligible;
            INSERT OR IGNORE INTO changed SELECT mid FROM main.studio_sample_fixtures;
            INSERT OR IGNORE INTO changed SELECT match_id FROM main.studio_assignments;
            INSERT OR IGNORE INTO changed SELECT match_id FROM main.studio_appearance_index;
            INSERT OR IGNORE INTO changed SELECT match_id FROM main.studio_sample_cache;",
        )?;
    }
    // The identical sample query drives the cold rebuild and the changed
    // cohort. Restrict its inputs before the identity and score windows.
    let restrict = |sql: &str| {
        let marker = "/* changed_fixtures */";
        if sql.matches(marker).count() != 1 {
            return Err(rusqlite::Error::InvalidQuery);
        }
        Ok(sql.replace(marker, "p.match_id IN (SELECT mid FROM temp.changed) AND"))
    };
    let samples = restrict(crate::scouting_stats::QUERY.trim_end().trim_end_matches(';'))?;
    let assignments = restrict(ASSIGNMENTS)?;
    // Merge the already ordered cache and the new fixtures while streaming
    // into the ledger. Do not materialize a second full season in TEMP.
    c.execute_batch(&format!(
        "CREATE TEMP TABLE incoming AS SELECT {FIELDS} FROM ({samples});
        CREATE TEMP VIEW rating_samples AS SELECT * FROM main.studio_sample_cache
           WHERE match_id NOT IN (SELECT mid FROM temp.changed)
           UNION ALL SELECT * FROM incoming;
        {assignments}"
    ))?;
    if std::env::var_os("SIEGE_PROFILE_INDEX").is_some() {
        let (count, n): (i64, i64) =
            c.query_row("SELECT (SELECT count(*) FROM changed),count(*) FROM incoming", [], |r| {
                Ok((r.get(0)?, r.get(1)?))
            })?;
        eprintln!("Source refresh {count} fixtures and {n} appearances");
    }
    Ok(())
}

fn publish_samples(c: &Connection) -> Result<()> {
    c.execute_batch(
        "DELETE FROM main.studio_sample_cache WHERE match_id IN (SELECT mid FROM temp.changed);
        INSERT INTO main.studio_sample_cache SELECT * FROM temp.incoming;
        DELETE FROM main.studio_sample_fixtures WHERE mid NOT IN (SELECT mid FROM temp.eligible);
        INSERT OR IGNORE INTO main.studio_sample_fixtures SELECT mid FROM temp.eligible;
        DELETE FROM main.studio_changed_fixtures;",
    )
}

pub fn stage(c: &Connection, force: bool) -> Result<()> {
    for &(table, _) in OUTPUTS {
        c.execute_batch(&format!("CREATE TEMP TABLE next_{table} AS SELECT * FROM main.{table} WHERE 0;"))?;
    }
    c.execute_batch("CREATE TEMP TABLE next_elo(slug TEXT PRIMARY KEY,elo REAL NOT NULL);")?;
    stage_samples(c, force)
}

// Most league and role updates only change the peer statistics in the body
// of the card. Do not rewrite an unchanged rank or identity index. For a
// legacy WITHOUT ROWID projection retain the natural-key merge.
fn indexed_fields(c: &Connection, table: &str) -> Result<&'static [&'static str]> {
    let columns: &[&str] = match table {
        "player_ratings" => &["vpg_index", "primary_pos", "current_league_slug"],
        "studio_role_rows" => &["vpg_index", "uid"],
        "studio_league_rows" => &["rating", "uid"],
        _ => return Ok(&[]),
    };
    let keyed: bool = c.query_row(
        "SELECT wr FROM pragma_table_list WHERE schema='main' AND name=?1",
        [table], |row| row.get(0),
    )?;
    Ok(if keyed { &[] } else { columns })
}

// Compare inside the read snapshot. Only the small merge below needs the
// live writer. Primary keys are hard-coded, all columns come from the schema.
pub fn delta(c: &Connection) -> Result<()> {
    for &(table, keys) in OUTPUTS {
        let timer = std::time::Instant::now();
        let key: Vec<_> = keys.split(',').collect();
        let same = key.iter().map(|k| format!("a.{k}=b.{k}")).collect::<Vec<_>>().join(" AND ");
        let mut stmt = c.prepare(&format!("PRAGMA main.table_info({table})"))?;
        let cols = stmt.query_map([], |r| r.get::<_, String>(1))?.collect::<Result<Vec<_>>>()?;
        let diff = cols
            .iter()
            .filter(|k| !key.contains(&k.as_str()) && *k != "updated_utc")
            .map(|k| {
                let escaped = k.replace('"', "\"\"");
                format!("a.\"{escaped}\" IS NOT b.\"{escaped}\"")
            })
            .collect::<Vec<_>>()
            .join(" OR ");
        // Assignments and linked receipts are fixture-local. An archive
        // receipt can change eligibility when the player joins a live league.
        let filter = match table {
            "studio_assignments" => "a.match_id IN (SELECT mid FROM temp.changed) AND",
            "studio_appearance_index" => {
                "(a.basis='archive' OR a.match_id IN (SELECT mid FROM temp.changed)) AND"
            }
            _ => "",
        };
        let first = key[0];
        let selected = key.iter().map(|k| format!("a.{k}")).collect::<Vec<_>>().join(",");
        let indexed = indexed_fields(c, table)?;
        let (extra, order) = if indexed.is_empty() {
            (String::new(), selected.clone())
        } else {
            let stable = indexed.iter().map(|col| format!("a.{col} IS b.{col}"))
                .collect::<Vec<_>>().join(" AND ");
            (format!(",b.rowid AS old_id,(b.rowid IS NOT NULL AND {stable}) AS stable_idx"),
             "stable_idx DESC,b.rowid IS NULL,b.rowid".to_string())
        };
        c.execute_batch(&format!(
            "CREATE UNIQUE INDEX temp.key_{table} ON next_{table}({keys});
           CREATE TEMP TABLE remove_{table} AS SELECT {selected} FROM main.{table} a
                WHERE {filter} NOT EXISTS(SELECT 1 FROM next_{table} b WHERE {same});
           CREATE TEMP TABLE change_{table} AS SELECT a.*{extra} FROM next_{table} a
                LEFT JOIN main.{table} b ON {same} WHERE b.{first} IS NULL OR {diff} ORDER BY {order};"
        ))?;
        if std::env::var_os("SIEGE_PROFILE_INDEX").is_some() {
            eprintln!("Diff {table} {:.1}ms", timer.elapsed().as_secs_f64() * 1000.);
        }
    }
    Ok(())
}

fn merge(c: &Connection, table: &str, keys: &str) -> Result<usize> {
    let mut stmt = c.prepare(&format!("PRAGMA main.table_info({table})"))?;
    let columns = stmt.query_map([], |r| r.get::<_, String>(1))?.collect::<Result<Vec<_>>>()?;
    let indexed = indexed_fields(c, table)?;
    let fields = |stable: bool| columns.iter()
        .filter(|v| !keys.split(',').any(|k| k == v.as_str())
            && !(stable && indexed.contains(&v.as_str())))
        .map(|column| format!("\"{column}\"=excluded.\"{column}\""))
        .collect::<Vec<_>>().join(",");
    if indexed.is_empty() {
        return c.execute(&format!(
            "INSERT INTO main.{table} SELECT * FROM change_{table} WHERE 1
                ON CONFLICT({keys}) DO UPDATE SET {}", fields(false)
        ), []);
    }
    let names = columns.iter().map(|k| format!("\"{k}\"")).collect::<Vec<_>>().join(",");
    let same = keys.split(',').map(|k| format!("{table}.{k} IS excluded.{k}"))
        .collect::<Vec<_>>().join(" AND ");
    let expected = c.query_row(&format!("SELECT count(*) FROM change_{table}"), [], |r| r.get::<_, usize>(0))?;
    let mut changed = 0;
    for stable in [true, false] {
        // Prefer immutable row locations while retaining the natural keys as
        // a guard. A concurrent delete and reuse must never redirect a write.
        // Allocate rowids for new rows last, after any alias transfers.
        let guard = if stable {
            indexed.iter().fold(same.clone(), |mut s, k| {
                s.push_str(&format!(" AND {table}.{k} IS excluded.{k}"));
                s
            })
        } else { same.clone() };
        changed += c.execute(&format!(
            "INSERT INTO main.{table}(rowid,{names})
                SELECT old_id,{names} FROM change_{table} WHERE stable_idx={}
                ON CONFLICT(rowid) DO UPDATE SET {} WHERE {guard}",
            i32::from(stable), fields(stable)
        ), [])?;
    }
    if expected != changed {
        return Err(rusqlite::Error::InvalidQuery);
    }
    Ok(changed)
}

pub fn publish(c: &Connection, season: &str, key: &str) -> Result<usize> {
    let mut changed = 0;
    for &(table, keys) in OUTPUTS {
        // Delete superseded aliases before inserting a new owner of a unique
        // (account,role) pair. A conflicting new candidate aborts the transaction.
        // Role rows also have a unique (uid,position) index. Remove both
        // sides of a transfer first. All other tables have one natural key.
        let moved = if table == "studio_role_rows" {
            " UNION ALL SELECT a.primary_pos,a.username FROM main.studio_role_rows a
              JOIN change_studio_role_rows b USING(primary_pos,username) WHERE a.uid IS NOT b.uid"
                .to_owned()
        } else {
            String::new()
        };
        c.execute(
            &format!(
                "DELETE FROM main.{table} WHERE ({keys}) IN
            (SELECT {keys} FROM remove_{table}{moved})"
            ),
            [],
        )?;
        let m = std::time::Instant::now();
        let n = merge(c,table,keys)?;
        if std::env::var_os("SIEGE_PROFILE_INDEX").is_some() {
            eprintln!("Merge {table} {n} rows in {:.1}ms", m.elapsed().as_secs_f64() * 1000.);
        }
        changed += n;
    }
    c.execute(
        "UPDATE clubs AS c SET elo_rating=n.elo FROM next_elo n
        WHERE c.team_slug=n.slug AND c.elo_rating IS NOT n.elo",
        [],
    )?;
    c.execute(
        "UPDATE league_tables AS c SET elo_rating=n.elo FROM next_elo n
        WHERE c.team_slug=n.slug AND c.season=?1 AND c.elo_rating IS NOT n.elo",
        [season],
    )?;
    publish_samples(c)?;
    put(c, key)?;
    Ok(changed)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn card_merge_updates_only_changed_indexes_and_checks_the_old_owner() {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch(
            "CREATE TABLE studio_league_rows(slug,selected,handle,rating,uid,stats,
                PRIMARY KEY(slug,selected,handle));
             CREATE TABLE touched(what);
             CREATE TRIGGER rank_change AFTER UPDATE OF uid,rating ON studio_league_rows
                BEGIN INSERT INTO touched VALUES(NEW.handle); END;
             INSERT INTO studio_league_rows VALUES('a','ST','one',30,1,'before'),('b','CB','two',60,2,'before');
             CREATE TEMP TABLE change_studio_league_rows AS
                SELECT *,rowid AS old_id,uid=1 AS stable_idx FROM studio_league_rows;
             UPDATE change_studio_league_rows SET stats='after';
             UPDATE change_studio_league_rows SET rating=75 WHERE uid=2;
             INSERT INTO change_studio_league_rows VALUES('c','GK','three',90,3,'added',NULL,0);"
        ).unwrap();
        let run = || merge(&c, "studio_league_rows", "slug,selected,handle");
        assert_eq!(run().unwrap(), 3);
        assert_eq!(c.query_row("SELECT group_concat(what) FROM touched", [], |r| r.get::<_, String>(0)).unwrap(), "two");
        assert_eq!(c.query_row("SELECT count(*) FROM studio_league_rows WHERE stats='after' OR stats='added'",
            [], |r| r.get::<_, i64>(0)).unwrap(), 3);
        c.execute_batch("DELETE FROM change_studio_league_rows WHERE uid<>1;
            UPDATE studio_league_rows SET handle='other',stats='private' WHERE uid=1;").unwrap();
        assert!(run().is_err());
        assert_eq!(c.query_row("SELECT stats FROM studio_league_rows WHERE uid=1", [],
            |r| r.get::<_, String>(0)).unwrap(), "private");
    }

    #[test]
    fn a_partial_projection_or_missing_seed_invalidates_the_fast_path() {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch(SAMPLE_SCHEMA).unwrap();
        c.execute_batch(
            "CREATE TABLE studio_data_version(key TEXT PRIMARY KEY,val INTEGER,updated_utc TEXT);
             INSERT INTO studio_data_version VALUES('vpg_rev',42,'');
             CREATE TABLE studio_index_stamp(id INTEGER PRIMARY KEY,digest,cards,roles,appearances);
             INSERT INTO studio_sample_cache(uid,match_id,played) VALUES(7,100,'2026-10-10');
             INSERT INTO studio_sample_fixtures VALUES(100);",
        )
        .unwrap();
        for &(name, _) in OUTPUTS {
            c.execute_batch(&format!("CREATE TABLE {name}(id); INSERT INTO {name} VALUES(7);")).unwrap();
        }
        assert!(!intact(&c).unwrap());
        put(&c, "generation").unwrap();
        assert_eq!(current(&c, "generation").unwrap(), Some(1));
        for name in [
            "studio_sample_cache", "studio_sample_fixtures", "studio_assignments",
            "studio_league_rows", "studio_fixture_health", "studio_appearance_index",
            "studio_role_rows", "player_ratings",
        ] {
            c.execute_batch(&format!("SAVEPOINT check_cache; DELETE FROM {name};")).unwrap();
            assert_eq!(current(&c, "generation").unwrap(), None, "{name}");
            c.execute_batch("ROLLBACK TO check_cache; RELEASE check_cache;").unwrap();
            assert_eq!(current(&c, "generation").unwrap(), Some(1));
        }
    }

    #[test]
    fn wide_projection_upgrade_is_atomic_and_stays_reversible() {
        let mut c = Connection::open_in_memory().unwrap();
        c.execute_batch(
            "CREATE TABLE studio_role_rows(id INTEGER PRIMARY KEY,stats TEXT) WITHOUT ROWID;
            INSERT INTO studio_role_rows VALUES(1,'old'),(2,NULL);
            CREATE VIEW studio_role_cards AS SELECT * FROM studio_role_rows;",
        )
        .unwrap();
        {
            let tx = c.transaction().unwrap();
            assert!(repack(&tx, "studio_role_rows", "studio_role_cards").unwrap());
            tx.execute_batch("CREATE TABLE studio_role_rows(id INTEGER PRIMARY KEY,stats TEXT);").unwrap();
            restore_projection(&tx, "studio_role_rows").unwrap();
            // An error in any later stage rolls back both the data and views.
            tx.rollback().unwrap();
        }
        assert!(present(&c, "view", "studio_role_cards").unwrap());
        assert!(!present(&c, "table", "studio_role_rows_pre_v3").unwrap());
        let tx = c.transaction().unwrap();
        assert!(repack(&tx, "studio_role_rows", "studio_role_cards").unwrap());
        tx.execute_batch("CREATE TABLE studio_role_rows(id INTEGER PRIMARY KEY,stats TEXT);").unwrap();
        restore_projection(&tx, "studio_role_rows").unwrap();
        tx.execute("UPDATE studio_role_rows SET stats='changed'", []).unwrap();
        tx.commit().unwrap();
        assert!(!repack(&c, "studio_role_rows", "studio_role_cards").unwrap());
        let n: i64 = c
            .query_row(
                "SELECT count(*) FROM studio_role_rows_pre_v3
            WHERE (id=1 AND stats='old') OR (id=2 AND stats IS NULL)",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(n, 2);
    }

    #[test]
    fn same_length_data_change_affects_key() {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch(
            "CREATE TABLE fixtures(match_id,home_score,kickoff_utc,status,is_forfeit,note);
           CREATE TABLE studio_data_version(key TEXT PRIMARY KEY,val INTEGER,updated_utc TEXT);
           INSERT INTO studio_data_version VALUES('vpg_rev',0,''),('video_rev',0,'');
           INSERT INTO fixtures VALUES(1,1,'2099-12-01','complete',0,'old');",
        )
        .unwrap();
        assert!(triggers(&c, true).unwrap());
        assert!(!triggers(&c, false).unwrap());
        let before = fingerprint(&c).unwrap();
        c.execute("UPDATE fixtures SET note='new', home_score=1", []).unwrap();
        assert_eq!(before, fingerprint(&c).unwrap());
        c.execute("UPDATE fixtures SET home_score=2", []).unwrap();
        assert_ne!(before, fingerprint(&c).unwrap());
    }

    #[test]
    fn revision_conflicts_detected_after_wal_snapshot() {
        let path = std::env::temp_dir().join(format!(
            "siege_snapshot_{}_{}.sqlite",
            std::process::id(),
            chrono::Utc::now().timestamp_nanos_opt().unwrap()
        ));
        let mut a = Connection::open(&path).unwrap();
        a.execute_batch(
            "PRAGMA journal_mode=WAL;
            CREATE TABLE fixtures(match_id,home_score,kickoff_utc,status,is_forfeit);
            CREATE TABLE studio_data_version(key TEXT PRIMARY KEY,val INTEGER,updated_utc TEXT);
            INSERT INTO studio_data_version VALUES('video_rev',0,''),('vpg_rev',0,'');",
        )
        .unwrap();
        triggers(&a, true).unwrap();
        let tx = a.transaction().unwrap();
        let key = fingerprint(&tx).unwrap();
        let b = Connection::open(&path).unwrap();
        b.execute("INSERT INTO fixtures VALUES(21,2,'2000-01-01','complete',0)", []).unwrap();
        assert_eq!(key, fingerprint(&tx).unwrap());
        tx.commit().unwrap();
        assert_ne!(key, fingerprint(&a).unwrap());
        drop((a, b));
        std::fs::remove_file(path).unwrap();
    }
}
