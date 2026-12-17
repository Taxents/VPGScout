//! Resolve stored references by provider ID. Never reassign one when a handle is reused.
use rusqlite::{params, Connection, OptionalExtension};

pub fn installed(c: &Connection) -> bool {
    c.query_row("SELECT version FROM studio_migrations WHERE name='references'", [], |r| {
        r.get::<_, i64>(0)
    }).ok() == Some(1)
}

pub fn participant(c: &Connection, handle: &str) -> Option<i64> {
    let extra = if installed(c) {
        " UNION SELECT vpg_user_id FROM studio_aliases WHERE handle=?1 COLLATE NOCASE"
    } else { "" };
    let sql = format!("SELECT MIN(id) FROM (
        SELECT vpg_user_id AS id FROM player_matches WHERE username=?1 COLLATE NOCASE
        UNION SELECT vpg_user_id FROM player_meta WHERE username=?1 COLLATE NOCASE
        {extra}
    ) WHERE id>0 HAVING count(DISTINCT id)=1");
    c.query_row(&sql, [handle.trim()], |r| r.get(0)).ok()
}

// The imported match_date field can contain a season label such as S20.
// The registered fixture clock is authoritative. Older snapshots may lack it.
pub fn has_clock(c:&Connection)->bool {
    c.query_row("SELECT exists(SELECT 1 FROM pragma_table_info('fixtures') WHERE name='kickoff_utc')
          AND exists(SELECT 1 FROM pragma_table_info('player_matches') WHERE name='match_id')",[],|row|row.get(0))
        .unwrap_or(false)
}

// Use a unique new handle only when later evidence supports it. A tie stays unresolved.
fn current(c: &Connection, uid: i64) -> Option<String> {
    let rows=if has_clock(c) {
        "SELECT username AS name,coalesce(julianday(f.kickoff_utc),julianday(p.match_date)) AS dt
           FROM player_matches p LEFT JOIN fixtures f USING(match_id) WHERE p.vpg_user_id=?1"
    }else{"SELECT username AS name,julianday(match_date) AS dt FROM player_matches WHERE vpg_user_id=?1"};
    let sql = format!("WITH handles AS (
        {rows}
        UNION ALL SELECT username,julianday(hydrated_utc) FROM player_meta WHERE vpg_user_id=?1
        UNION ALL SELECT handle,julianday(last_seen) FROM studio_aliases WHERE vpg_user_id=?1)
        SELECT min(name) FROM handles WHERE dt=(SELECT max(dt) FROM handles)
        HAVING count(DISTINCT lower(name))=1");
    let name: String = c.query_row(&sql, [uid], |r| r.get(0)).ok()?;
    (participant(c, &name) == Some(uid)).then_some(name)
}

pub fn display(c: &Connection, kind: &str, owner: &str, slot: &str, original: &str) -> String {
    let binding = c.query_row(
        "SELECT vpg_user_id FROM studio_references
         WHERE kind=?1 AND owner=?2 AND slot=?3 AND original_name=?4",
        params![kind,owner,slot,original], |r| r.get::<_, Option<i64>>(0)
    ).optional();
    match binding {
        Ok(Some(Some(uid))) => current(c,uid).unwrap_or_else(|| format!("{original} [VPG {uid}]")),
        Ok(Some(None)) => format!("{original} [unresolved]"),
        _ => original.to_string(),
    }
}

pub fn shortlist_key(c: &Connection, handle: &str) -> String {
    if installed(c) {
        // Resolve an explicit unresolved label back to its saved key only after
        // checking the entire label against this database.
        if handle.ends_with(']') {
            if let Some((original,_))=handle.rsplit_once(" [") {
                if display(c,"shortlist","",original,original)==handle {return original.to_string()}
            }
        }
        if let Some(uid)=participant(c,handle) {
            let key: Option<String> = c.query_row(
                "SELECT min(s.username) FROM shortlists s JOIN studio_references b
                    ON b.kind='shortlist' AND b.owner='' AND b.slot=s.username AND b.original_name=s.username
                 WHERE b.vpg_user_id=?1 HAVING count(*)=1", [uid], |r| r.get(0)
            ).ok();
            if let Some(key)=key { return key; }
        }
    }
    handle.to_string()
}

pub fn bind(c: &Connection, kind: &str, owner: &str, slot: &str, handle: &str) -> rusqlite::Result<()> {
    let uid=participant(c,handle);
    c.execute("INSERT INTO studio_references(kind,owner,slot,original_name,vpg_user_id,state)
               VALUES(?1,?2,?3,?4,?5,?6) ON CONFLICT(kind,owner,slot)
               DO UPDATE SET original_name=excluded.original_name,vpg_user_id=excluded.vpg_user_id,state=excluded.state
               WHERE studio_references.original_name<>excluded.original_name",
        params![kind,owner,slot,handle,uid,if uid.is_some() {"linked"} else {"missing"}])?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rename_and_reuse() {
        let c=Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE studio_migrations(name,version);
            INSERT INTO studio_migrations VALUES('references',1);
            CREATE TABLE studio_aliases(vpg_user_id,handle,last_seen);
            CREATE TABLE studio_references(kind,owner,slot,original_name,vpg_user_id,state,PRIMARY KEY(kind,owner,slot));
            CREATE TABLE player_matches(username,vpg_user_id,match_date);
            CREATE TABLE player_meta(username,vpg_user_id,hydrated_utc);
            CREATE TABLE shortlists(username);
            INSERT INTO shortlists VALUES('old');
            INSERT INTO player_matches VALUES('old',81,'2026-01-01');").unwrap();
        bind(&c,"shortlist","","old","old").unwrap();
        c.execute_batch("INSERT INTO player_matches VALUES('new',81,'2026-03-01'),('old',92,'2026-02-01');").unwrap();
        assert_eq!(participant(&c,"old"),None);
        assert_eq!(shortlist_key(&c,"new"),"old");
        assert_eq!(display(&c,"shortlist","","old","old"),"new");
        c.execute_batch("INSERT INTO player_matches VALUES('new',44,'2026-04-01')").unwrap();
        assert_eq!(display(&c,"shortlist","","old","old"),"old [VPG 81]");
    }
}


#[cfg(test)]
mod saved_tests {
    use super::*;
    use crate::{db,squad};
    #[test]
    fn saved_decisions_survive_transfer_and_rename() {
        let path=std::env::temp_dir().join(format!("siege-references-{}-{}.sqlite",
            std::process::id(),chrono::Utc::now().timestamp_nanos_opt().unwrap()));
        let c=db::open_conn(&path).unwrap();
        c.execute_batch(r#"
            CREATE TABLE studio_migrations(name,version);
            INSERT INTO studio_migrations VALUES('references',1);
            CREATE TABLE studio_aliases(vpg_user_id,handle,last_seen);
            CREATE TABLE studio_references(kind,owner,slot,original_name,vpg_user_id,state,PRIMARY KEY(kind,owner,slot));
            CREATE TABLE shortlists(username PRIMARY KEY,status,target_role,notes,added_utc);
            CREATE TABLE player_matches(username,vpg_user_id,match_date);
            INSERT INTO player_matches VALUES ('Original',81,'2026-03-01');
            CREATE TABLE player_meta(username,vpg_user_id,hydrated_utc);
            CREATE TABLE player_ratings(username,primary_pos,current_club,vpg_index,fm_stars,consistency_20);
            INSERT INTO player_ratings VALUES ('Renamed','CM','New Club',70.0,3.0,15);
            CREATE TABLE squad_plans(plan_key PRIMARY KEY,formation,plan_json,updated_utc);
            INSERT INTO squad_plans VALUES('p','3-1-4-2','{"formation":"3-1-4-2","starters":{"CM":"Original"},"backups":{"CM":["Missing"]},"note":"retain"}','');
        "#).unwrap();
        bind(&c,"squad","p","starter/CM","Original").unwrap();
        bind(&c,"squad","p","backup/CM/0","Missing").unwrap();
        assert!(db::toggle_shortlist(&path,"Original",false,"CM"));
        c.execute_batch("UPDATE shortlists SET notes='private'; INSERT INTO player_matches VALUES ('Renamed',81,'2026-04-04')").unwrap();
        let rows=db::get_shortlist(&path);
        assert_eq!(rows[0].username,"Renamed");
        assert_eq!(rows[0].current_club,"New Club");
        assert!(db::toggle_shortlist(&path,"Renamed",false,"CDM"));
        assert_eq!(c.query_row("SELECT notes FROM shortlists",[],|r|r.get::<_,String>(0)).unwrap(),"private");
        let mut plan=squad::load_squad_plan_key(&path,"p");
        assert_eq!(plan.starters["CM"],"Renamed");
        assert_eq!(plan.backups["CM"][0],"Missing [unresolved]");
        plan.formation="3-5-2".into();
        squad::save_squad_plan_key(&path,"p",&plan).unwrap();
        let raw=c.query_row("SELECT plan_json FROM squad_plans",[],|r|r.get::<_,String>(0)).unwrap();
        let v:serde_json::Value=serde_json::from_str(&raw).unwrap();
        assert_eq!(v["note"],"retain");
        assert_eq!(v["formation"],"3-5-2");
        assert_eq!(v["backups"]["CM"][0],"Missing");
        assert!(db::toggle_shortlist(&path,"Renamed",true,""));
        assert!(db::get_shortlist(&path).is_empty());
        assert!(db::toggle_shortlist(&path,"NoID",false,"GK"));
        let missing=db::get_shortlist(&path);
        assert_eq!(missing[0].username,"NoID [unresolved]");
        assert!(db::toggle_shortlist(&path,&missing[0].username,true,""));
        assert!(db::get_shortlist(&path).is_empty());
        drop(c);
        std::fs::remove_file(path).unwrap();
    }
}

