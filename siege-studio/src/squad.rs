use crate::db::{format_stars, get_club_dossier, get_player_summary, open_conn, PlayerSummary};
use rusqlite::params;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::Path;

#[derive(Clone, Debug)]
pub struct FormationSlot {
    pub slot_id: &'static str,   // e.g. "GK", "LCB", "CCB", "RCB", "CDM", "LWB", "LCM", "RCM", "RWB", "LST", "RST"
    pub pos_group: &'static str, // "GK", "CB", "WB", "CDM", "CM", "CAM", "ST"
    pub x: f32,                  // 0.0 (left) .. 1.0 (right) on vertical pitch (top=attack, bottom=GK)
    pub y: f32,                  // 0.0 (attack top) .. 1.0 (GK bottom)
}

pub const FORMATIONS: &[&str] = &["3-1-4-2", "3-5-2", "4-2-3-1", "4-3-3", "5-2-1-2"];

pub fn formation_slots(formation: &str) -> Vec<FormationSlot> {
    match formation {
        "3-5-2" => vec![
            FormationSlot { slot_id: "GK", pos_group: "GK", x: 0.50, y: 0.90 },
            FormationSlot { slot_id: "LCB", pos_group: "CB", x: 0.24, y: 0.74 },
            FormationSlot { slot_id: "CCB", pos_group: "CB", x: 0.50, y: 0.76 },
            FormationSlot { slot_id: "RCB", pos_group: "CB", x: 0.76, y: 0.74 },
            FormationSlot { slot_id: "LDM", pos_group: "CDM", x: 0.36, y: 0.56 },
            FormationSlot { slot_id: "RDM", pos_group: "CDM", x: 0.64, y: 0.56 },
            FormationSlot { slot_id: "LM", pos_group: "WM", x: 0.12, y: 0.45 },
            FormationSlot { slot_id: "CAM", pos_group: "CAM", x: 0.50, y: 0.36 },
            FormationSlot { slot_id: "RM", pos_group: "WM", x: 0.88, y: 0.45 },
            FormationSlot { slot_id: "LST", pos_group: "ST", x: 0.35, y: 0.16 },
            FormationSlot { slot_id: "RST", pos_group: "ST", x: 0.65, y: 0.16 },
        ],
        "4-2-3-1" => vec![
            FormationSlot { slot_id: "GK", pos_group: "GK", x: 0.50, y: 0.90 },
            FormationSlot { slot_id: "LB", pos_group: "FB", x: 0.14, y: 0.72 },
            FormationSlot { slot_id: "LCB", pos_group: "CB", x: 0.38, y: 0.75 },
            FormationSlot { slot_id: "RCB", pos_group: "CB", x: 0.62, y: 0.75 },
            FormationSlot { slot_id: "RB", pos_group: "FB", x: 0.86, y: 0.72 },
            FormationSlot { slot_id: "LDM", pos_group: "CDM", x: 0.36, y: 0.55 },
            FormationSlot { slot_id: "RDM", pos_group: "CDM", x: 0.64, y: 0.55 },
            FormationSlot { slot_id: "LAM", pos_group: "CAM", x: 0.18, y: 0.35 },
            FormationSlot { slot_id: "CAM", pos_group: "CAM", x: 0.50, y: 0.36 },
            FormationSlot { slot_id: "RAM", pos_group: "CAM", x: 0.82, y: 0.35 },
            FormationSlot { slot_id: "ST", pos_group: "ST", x: 0.50, y: 0.15 },
        ],
        "4-3-3" => vec![
            FormationSlot { slot_id: "GK", pos_group: "GK", x: 0.50, y: 0.90 },
            FormationSlot { slot_id: "LB", pos_group: "FB", x: 0.14, y: 0.73 },
            FormationSlot { slot_id: "LCB", pos_group: "CB", x: 0.38, y: 0.76 },
            FormationSlot { slot_id: "RCB", pos_group: "CB", x: 0.62, y: 0.76 },
            FormationSlot { slot_id: "RB", pos_group: "FB", x: 0.86, y: 0.73 },
            FormationSlot { slot_id: "CDM", pos_group: "CDM", x: 0.50, y: 0.56 },
            FormationSlot { slot_id: "LCM", pos_group: "CM", x: 0.28, y: 0.43 },
            FormationSlot { slot_id: "RCM", pos_group: "CM", x: 0.72, y: 0.43 },
            FormationSlot { slot_id: "LW", pos_group: "W", x: 0.18, y: 0.20 },
            FormationSlot { slot_id: "ST", pos_group: "ST", x: 0.50, y: 0.15 },
            FormationSlot { slot_id: "RW", pos_group: "W", x: 0.82, y: 0.20 },
        ],
        "5-2-1-2" => vec![
            FormationSlot { slot_id: "GK", pos_group: "GK", x: 0.50, y: 0.90 },
            FormationSlot { slot_id: "LWB", pos_group: "WB", x: 0.12, y: 0.66 },
            FormationSlot { slot_id: "LCB", pos_group: "CB", x: 0.30, y: 0.75 },
            FormationSlot { slot_id: "CCB", pos_group: "CB", x: 0.50, y: 0.77 },
            FormationSlot { slot_id: "RCB", pos_group: "CB", x: 0.70, y: 0.75 },
            FormationSlot { slot_id: "RWB", pos_group: "WB", x: 0.88, y: 0.66 },
            FormationSlot { slot_id: "LCM", pos_group: "CM", x: 0.35, y: 0.51 },
            FormationSlot { slot_id: "RCM", pos_group: "CM", x: 0.65, y: 0.51 },
            FormationSlot { slot_id: "CAM", pos_group: "CAM", x: 0.50, y: 0.34 },
            FormationSlot { slot_id: "LST", pos_group: "ST", x: 0.35, y: 0.16 },
            FormationSlot { slot_id: "RST", pos_group: "ST", x: 0.65, y: 0.16 },
        ],
        _ => vec![
            // Default: 3-1-4-2 (Siege Primary Meta Shape)
            FormationSlot { slot_id: "GK", pos_group: "GK", x: 0.50, y: 0.90 },
            FormationSlot { slot_id: "LCB", pos_group: "CB", x: 0.23, y: 0.74 },
            FormationSlot { slot_id: "CCB", pos_group: "CB", x: 0.50, y: 0.76 },
            FormationSlot { slot_id: "RCB", pos_group: "CB", x: 0.77, y: 0.74 },
            FormationSlot { slot_id: "CDM", pos_group: "CDM", x: 0.50, y: 0.59 },
            FormationSlot { slot_id: "LWB", pos_group: "WM", x: 0.12, y: 0.42 },
            FormationSlot { slot_id: "LCM", pos_group: "CM", x: 0.35, y: 0.41 },
            FormationSlot { slot_id: "RCM", pos_group: "CM", x: 0.65, y: 0.41 },
            FormationSlot { slot_id: "RWB", pos_group: "WM", x: 0.88, y: 0.42 },
            FormationSlot { slot_id: "LST", pos_group: "ST", x: 0.35, y: 0.17 },
            FormationSlot { slot_id: "RST", pos_group: "ST", x: 0.65, y: 0.17 },
        ],
    }
}

#[derive(Clone, Debug)]
pub struct PositionRating {
    pub pos: String,
    pub apps: i32,
    pub avg_rating: f64,
    pub vpg_index: f64,
    pub star_rating: f64,
    pub familiarity: f64, // 0.0 .. 1.0
}

use crate::rating::index_to_stars;

/// 11v11 VPG positional familiarity matrix when a player has <3 recorded matches in `target_pos`.
fn base_familiarity(from_pos: &str, to_pos: &str) -> f64 {
    if from_pos == to_pos {
        return 1.0;
    }
    fn family(r:&str)->&str{match r{"WM"|"FB"=>"WB","W"|"FW"=>"ST",_=>r}}
    if family(from_pos)==family(to_pos){return 0.92;}
    match (family(from_pos), family(to_pos)) {
        ("GK", _) | (_, "GK") => 0.45,
        ("CB", "CDM") | ("CDM", "CB") => 0.92,
        ("CB", "WB") | ("WB", "CB") => 0.89,
        ("CDM", "CM") | ("CM", "CDM") => 0.94,
        ("CM", "CAM") | ("CAM", "CM") => 0.95,
        ("CAM", "ST") | ("ST", "CAM") => 0.93,
        ("WB", "CM") | ("CM", "WB") => 0.88,
        ("WB", "CDM") | ("CDM", "WB") => 0.87,
        ("WB", "CAM") | ("CAM", "WB") => 0.85,
        ("WB", "ST") | ("ST", "WB") => 0.82,
        ("CM", "ST") | ("ST", "CM") => 0.86,
        ("CDM", "CAM") | ("CAM", "CDM") => 0.84,
        ("CB", "CM") | ("CM", "CB") => 0.84,
        ("CB", "CAM") | ("CAM", "CB") => 0.76,
        ("CB", "ST") | ("ST", "CB") => 0.74,
        ("CDM", "ST") | ("ST", "CDM") => 0.77,
        _ => 0.80,
    }
}

pub fn compute_player_position_ratings(_db_path:&Path,p:&PlayerSummary)->Vec<PositionRating>{
    p.stats.roles.iter().map(|r|PositionRating{pos:r.role.clone(),apps:r.apps,avg_rating:r.avg,
        vpg_index:r.index,star_rating:index_to_stars(r.index),
        familiarity:if r.apps>=4 {1.}else{0.8+0.05*r.apps as f64}}).collect()
}

pub fn adapted_rating_for_pos(db_path: &Path, p: &PlayerSummary, target_pos: &str) -> (f64, f64, f64, &'static str) {
    let pos_ratings = compute_player_position_ratings(db_path, p);
    if pos_ratings.is_empty(){return (0.,0.,0.,"Unrated");}
    if let Some(r)=pos_ratings.iter().find(|r|r.pos.eq_ignore_ascii_case(target_pos)) {
        return (r.vpg_index,r.star_rating,r.familiarity,if r.apps>=4{"Played"}else{"Few reports"});
    }
    if target_pos=="GK" || !pos_ratings.iter().any(|r|r.pos!="GK"){return (0.,0.,0.,"Unrated");}
    // Check best familiarity from any played position (with >= 5 apps) or primary pos
    let mut best_fam = base_familiarity(&p.primary_pos, target_pos);
    let mut base_idx = p.vpg_index;
    for r in &pos_ratings {
        if r.apps >= 5 {
            let f = base_familiarity(&r.pos, target_pos);
            if f * r.vpg_index > best_fam * base_idx {
                best_fam = f;
                base_idx = r.vpg_index;
            }
        }
    }
    let adapted = ((base_idx * best_fam).clamp(15.0, 99.0) * 10.0).round() / 10.0;
    (adapted,index_to_stars(adapted),best_fam,"Projected")
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct SavedSquad {
    pub formation: String,
    pub starters: HashMap<String, String>,      // slot_id -> username
    pub backups: HashMap<String, Vec<String>>,  // slot_id -> ordered backup usernames
}

fn planner(c:&rusqlite::Connection)->rusqlite::Result<()> {
    c.execute_batch("CREATE TABLE IF NOT EXISTS squad_plans (
            plan_key TEXT PRIMARY KEY, formation TEXT NOT NULL, plan_json TEXT NOT NULL,
            updated_utc TEXT);
        CREATE TABLE IF NOT EXISTS studio_squad_session (
            id INTEGER PRIMARY KEY CHECK(id=1), plan_key TEXT NOT NULL, slot TEXT NOT NULL);")
}

pub fn resume(db:&Path)->(String,String) {
    let read=||->rusqlite::Result<(String,String)> {
        let c=open_conn(db)?;
        planner(&c)?;
        c.query_row("SELECT s.plan_key,s.slot FROM studio_squad_session s
            JOIN squad_plans p USING(plan_key)
            WHERE id=1 AND s.plan_key IN ('default','plan_2','plan_3')",[],
            |r|Ok((r.get(0)?,r.get(1)?)))
    };
    read().unwrap_or_else(|_|("default".into(),"CCB".into()))
}

fn remember(c:&rusqlite::Connection,key:&str,slot:&str)->rusqlite::Result<()> {
    c.execute("INSERT INTO studio_squad_session VALUES(1,?1,?2)
        ON CONFLICT(id) DO UPDATE SET plan_key=excluded.plan_key,slot=excluded.slot
        WHERE slot<>excluded.slot OR plan_key<>excluded.plan_key",params![key,slot])?;
    Ok(())
}

pub fn select(db:&Path,key:&str,slot:&str)->rusqlite::Result<()> {
    let c=open_conn(db)?;
    planner(&c)?;
    remember(&c,key,slot)
}

pub fn load_squad_plan_key(db_path: &Path, plan_key: &str) -> SavedSquad {
    match read_plan(db_path,plan_key) {
        Ok(plan)=>plan,
        // A locked database or an invalid plan is never a request to
        // seed a replacement. Empty formation also blocks accidental writes.
        Err(err)=>{eprintln!("Could not restore squad {plan_key} ({err})"); SavedSquad::default()}
    }
}

fn read_plan(db_path:&Path,plan_key:&str)->rusqlite::Result<SavedSquad>{
    use rusqlite::OptionalExtension;
    let conn=open_conn(db_path)?;
    planner(&conn)?;
    let raw:Option<String>=conn.query_row("SELECT plan_json FROM squad_plans WHERE plan_key=?1",
                                        [plan_key],|r|r.get(0)).optional()?;
    if let Some(raw)=raw {
        let mut sq:SavedSquad=serde_json::from_str(&raw).map_err(|_|rusqlite::Error::InvalidQuery)?;
        if sq.formation.is_empty(){return Err(rusqlite::Error::InvalidQuery);}
        if crate::identity::installed(&conn) {
            for (slot,handle) in &mut sq.starters {
                *handle=crate::identity::display(&conn,"squad",plan_key,&format!("starter/{slot}"),handle);
            }
            for (slot,backups) in &mut sq.backups {
                for (i,handle) in backups.iter_mut().enumerate() {
                    *handle=crate::identity::display(&conn,"squad",plan_key,&format!("backup/{slot}/{i}"),handle);
                }
            }
        }
        return Ok(sq)
    }
    let shape=match plan_key{"plan_2"=>"4-2-3-1","plan_3"=>"3-5-2",_=>"3-1-4-2"};
    let seeded=autofill_club_squad(db_path,"Siege",shape);
    // Seed only a genuinely new plan. Concurrent launches cannot replace
    // an edit already made in a different window.
    if !write_plan(db_path,plan_key,&seeded,None)? {return read_plan(db_path,plan_key);}
    Ok(seeded)
}

pub fn save_squad_plan_key(db_path:&Path,plan_key:&str,sq:&SavedSquad)->rusqlite::Result<()> {
    let slot=resume(db_path).1;
    store(db_path,plan_key,sq,&slot)
}

pub fn store(db_path:&Path,plan_key:&str,sq:&SavedSquad,selected:&str)->rusqlite::Result<()> {
    write_plan(db_path,plan_key,sq,Some(selected)).map(|_|())
}

// A seed creates a plan and its identity bindings together. Merely looking up
// an unused plan must never change which plan opens on the next launch.
fn write_plan(db_path:&Path,plan_key:&str,sq:&SavedSquad,selected:Option<&str>)->rusqlite::Result<bool> {
    use rusqlite::OptionalExtension;
    let mut conn=open_conn(db_path)?;
    planner(&conn)?;
    if sq.formation.is_empty(){return Err(rusqlite::Error::InvalidQuery);}
    // Acquire the write lock before reading bindings. A deferred transaction
    // could previously lose the edit during a background league update.
    let tx=conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let old:Option<String>=tx.query_row("SELECT plan_json FROM squad_plans WHERE plan_key=?1",
        [plan_key],|r|r.get(0)).optional()?;
    if selected.is_none() && old.is_some(){return Ok(false);}
    let mut document=match old {
        Some(s) if serde_json::from_str::<SavedSquad>(&s).is_ok() =>
            serde_json::from_str::<serde_json::Value>(&s).map_err(|_|rusqlite::Error::InvalidQuery)?,
        None=>serde_json::json!({}),
        _=>return Err(rusqlite::Error::InvalidQuery),
    };
    let mut saved=sq.clone();
    if crate::identity::installed(&tx) {
        let mut previous=HashMap::new();
        {
            let mut statement=tx.prepare("SELECT slot,original_name,vpg_user_id,state FROM studio_references
                WHERE kind='squad' AND owner=?1")?;
            let rows=statement.query_map([plan_key],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,
                r.get::<_,Option<i64>>(2)?,r.get::<_,String>(3)?)))?;
            for row in rows {
                let (slot,original,uid,state)=row?;
                let label=crate::identity::display(&tx,"squad",plan_key,&slot,&original);
                previous.insert(label,(original,uid,state));
            }
        }
        let starters=saved.starters.iter_mut().map(|(slot,name)|(format!("starter/{slot}"),name));
        let backups=saved.backups.iter_mut().flat_map(|(slot,names)|names.iter_mut().enumerate()
            .map(move |(i,name)|(format!("backup/{slot}/{i}"),name)));
        tx.execute("DELETE FROM studio_references WHERE kind='squad' AND owner=?1",[plan_key])?;
        for (slot,name) in starters.chain(backups) {
            if let Some((original,uid,state))=previous.get(name.as_str()) {
                tx.execute("INSERT INTO studio_references(kind,owner,slot,original_name,vpg_user_id,state)
                    VALUES('squad',?1,?2,?3,?4,?5)",params![plan_key,slot,original,uid,state])?;
                *name=original.clone();
            } else {crate::identity::bind(&tx,"squad",plan_key,&slot,name)?;}
        }
    }
    let fresh=serde_json::json!(&saved);
    for k in ["formation","starters","backups"]{document[k]=fresh[k].clone();}
    tx.execute(
        "INSERT INTO squad_plans (plan_key, formation, plan_json, updated_utc)
         VALUES (?1, ?2, ?3, ?4)
         ON CONFLICT(plan_key) DO UPDATE SET formation=excluded.formation, plan_json=excluded.plan_json, updated_utc=excluded.updated_utc",
        params![plan_key,sq.formation,document.to_string(),chrono::Utc::now().to_rfc3339()],
    )?;
    if let Some(selected)=selected{remember(&tx,plan_key,selected)?;}
    tx.commit()?;
    Ok(true)
}

/// Map the eleven locations together, instead of picking an arbitrary high
/// scorer for each position. The whole depth chart travels with its slot,
/// even if an account has no entry in the refreshed ratings table.
pub fn remap(plan:&mut SavedSquad,formation:&str) {
    if plan.formation==formation || plan.formation.is_empty(){return;}
    let old=formation_slots(&plan.formation);
    let new=formation_slots(formation);
    let scores:Vec<Vec<_>>=old.iter().map(|a|new.iter().map(|b|{
        let same=a.slot_id==b.slot_id;
        let distance=(a.x-b.x).hypot(a.y-b.y);
        20.0-f64::from(distance)*10.0+if same {100.}else if a.pos_group==b.pos_group{2.}else{0.}
    }).collect()).collect();
    let mapping=assign(&scores);
    let mut starters=HashMap::new();
    let mut backups=HashMap::new();
    for (a,target) in old.iter().zip(mapping) {
        let Some(b)=target.map(|i|new[i].slot_id.to_string())else{return;};
        if let Some(name)=plan.starters.get(a.slot_id) {starters.insert(b.clone(),name.clone());}
        if let Some(names)=plan.backups.get(a.slot_id) {backups.insert(b,names.clone());}
    }
    // Preserve data from unknown, newer shapes instead of truncating it.
    if starters.len()!=plan.starters.len() || backups.len()!=plan.backups.len(){return;}
    plan.formation=formation.to_string();
    plan.starters=starters;
    plan.backups=backups;
}

#[allow(dead_code)]
pub fn load_squad_plan(db_path: &Path) -> SavedSquad {
    load_squad_plan_key(db_path, "default")
}

#[allow(dead_code)]
pub fn save_squad_plan(db_path: &Path, sq: &SavedSquad) {
    let _=save_squad_plan_key(db_path,"default",sq);
}

/// Weighted auto-fill score combining BOTH a player's most-played position AND their best position!
pub fn autofill_fit_score(db_path: &Path, p: &PlayerSummary, target_pos: &str) -> f64 {
    let (adapted, _, fam, _) = adapted_rating_for_pos(db_path, p, target_pos);
    let pos_ratings = compute_player_position_ratings(db_path, p);
    let apps_at_pos = pos_ratings
        .iter()
        .find(|r| r.pos.eq_ignore_ascii_case(target_pos))
        .map(|r| r.apps)
        .unwrap_or(0) as f64;
    let total_apps = p.total_apps.max(1) as f64;
    let pos_share = (apps_at_pos / total_apps).clamp(0.0, 1.0);
    let sample_conf = apps_at_pos / (apps_at_pos + 8.0);
    let best_bonus = if p.primary_pos.eq_ignore_ascii_case(target_pos) { 1.0 } else { 0.0 };
    // Strongly rewards players who BOTH play this role regularly AND perform at a high level here!
    let mult = 0.74 + 0.14 * pos_share + 0.10 * sample_conf + 0.05 * best_bonus;
    adapted * mult * (0.85 + 0.15 * fam)
}

/// Maximum weight matching with one private empty option per slot. The
/// rectangular assignment handles short squads without inventing a keeper
/// or listing the same player twice. Costs are fixed before the solve.
fn assign(scores:&[Vec<f64>])->Vec<Option<usize>>{
    let n=scores.len();
    let m=scores.first().map_or(0,Vec::len);
    let columns=m+n;
    let (mut u,mut v)=(vec![0.;n+1],vec![0.;columns+1]);
    let (mut assigned,mut prev)=(vec![0usize;columns+1],vec![0usize;columns+1]);
    for row in 1..=n{
        assigned[0]=row;
        let mut j=0;
        let mut slack=vec![f64::INFINITY;columns+1];
        let mut seen=vec![false;columns+1];
        loop {
            seen[j]=true;
            let i=assigned[j];
            let mut delta=f64::INFINITY;
            let mut next=0;
            for k in 1..=columns {
                if seen[k]{continue;}
                let raw=scores[i-1].get(k-1).copied().unwrap_or(0.);
                let value=if raw.is_finite() && raw>0. {raw}else{0.};
                let cost=-value-u[i]-v[k];
                if cost<slack[k]{slack[k]=cost;prev[k]=j;}
                if slack[k]<delta{delta=slack[k];next=k;}
            }
            for k in 0..=columns{
                if seen[k]{u[assigned[k]]+=delta;v[k]-=delta;}
                else{slack[k]-=delta;}
            }
            j=next;
            if assigned[j]==0{break;}
        }
        loop {
            let from=prev[j];
            assigned[j]=assigned[from];
            j=from;
            if j==0{break;}
        }
    }
    let mut result=vec![None;n];
    for j in 1..=m{
        let i=assigned[j];
        if i>0 && scores[i-1].get(j-1).is_some_and(|x|x.is_finite() && *x>0.){result[i-1]=Some(j-1);}
    }
    result
}

fn slot_score(path:&Path,p:&PlayerSummary,s:&FormationSlot)->f64{
    let exact=p.stats.roles.iter().find(|r|r.role==s.pos_group);
    if s.pos_group=="GK" && exact.is_none(){return 0.;}
    if s.pos_group!="GK" && !p.stats.roles.iter().any(|r|r.role!="GK"){return 0.;}
    let mut score=autofill_fit_score(path,p,s.pos_group);
    if let Some(line)=exact {
        // Only sided VPG positions are evidence of familiarity on a flank.
        // Never assume a CB's side or a player's preferred foot.
        let [left,right]=line.sides;
        let signed=f64::from(left-right)/(f64::from(left+right)+4.);
        if s.slot_id.starts_with('L'){score*=1.+0.045*signed;}
        if s.slot_id.starts_with('R'){score*=1.-0.045*signed;}
    }
    score
}

pub fn fill_gaps(path:&Path,club:&str,plan:&mut SavedSquad) {
    let slots:Vec<_>=formation_slots(&plan.formation).into_iter()
        .filter(|s|!plan.starters.contains_key(s.slot_id)).collect();
    if slots.is_empty(){return;}
    let mut candidates=get_club_dossier(path,club).squad;
    candidates.retain(|p|!plan.starters.values().any(|n|n.eq_ignore_ascii_case(&p.username)));
    candidates.sort_by(|a,b|a.username.cmp(&b.username));
    let scores:Vec<Vec<_>>=slots.iter().map(|s|candidates.iter().map(|p|slot_score(path,p,s)).collect()).collect();
    for (s,index) in slots.iter().zip(assign(&scores)) {
        let Some(player)=index.and_then(|i|candidates.get(i))else{continue;};
        plan.starters.insert(s.slot_id.to_owned(),player.username.clone());
        if let Some(bench)=plan.backups.get_mut(s.slot_id){bench.retain(|n|!n.eq_ignore_ascii_case(&player.username));}
    }
}

pub fn autofill_club_squad(db_path:&Path,club_name:&str,formation:&str)->SavedSquad{
    let slots=formation_slots(formation);
    let mut pool=get_club_dossier(db_path,club_name).squad;
    pool.retain(|p|!p.stats.roles.is_empty());
    pool.sort_by(|a,b|a.username.cmp(&b.username));
    let mut starters=HashMap::new();
    let mut backups:HashMap<String,Vec<String>>=HashMap::new();
    let mut taken=std::collections::HashSet::new();
    let scores:Vec<Vec<_>>=slots.iter().map(|s|pool.iter().map(|p|slot_score(db_path,p,s)).collect()).collect();
    for level in 0..3 {
        let eligible=scores.iter().map(|score|score.iter().enumerate().map(|(i,&v)|{
            if taken.contains(&i){0.}else{v}
        }).collect()).collect::<Vec<_>>();
        for (s,index) in slots.iter().zip(assign(&eligible)) {
            let Some(i)=index else{continue};
            taken.insert(i);
            let name=pool[i].username.clone();
            if level==0{starters.insert(s.slot_id.to_owned(),name);}
            else{backups.entry(s.slot_id.to_owned()).or_default().push(name);}
        }
    }
    SavedSquad{formation:formation.to_owned(),starters,backups}
}

#[cfg(test)]
mod assignment_tests{
    use super::*;
    #[test]
    fn plans_survive_relaunch_formation_changes_and_a_failed_save() {
        let path=std::env::temp_dir().join(format!("siege-plan-{}-{}.sqlite",
            std::process::id(),chrono::Utc::now().timestamp_nanos_opt().unwrap()));
        let c=open_conn(&path).unwrap();
        c.execute_batch("CREATE TABLE studio_migrations(name,version);
            INSERT INTO studio_migrations VALUES('references',1);
            CREATE TABLE studio_aliases(vpg_user_id,handle,last_seen);
            CREATE TABLE studio_references(kind,owner,slot,original_name,vpg_user_id,state,PRIMARY KEY(kind,owner,slot));
            CREATE TABLE player_matches(username,vpg_user_id,match_date);
            CREATE TABLE player_meta(username,vpg_user_id,hydrated_utc);
            INSERT INTO player_matches VALUES ('Original',81,'2026-03-01');").unwrap();
        let mut plan=SavedSquad{formation:"3-1-4-2".into(),..Default::default()};
        for sl in formation_slots(&plan.formation){
            let name=if sl.slot_id=="GK"{"Original".into()}else{format!("Player-{}",sl.slot_id)};
            plan.starters.insert(sl.slot_id.into(),name);
            plan.backups.insert(sl.slot_id.into(),vec![format!("Backup-{}",sl.slot_id)]);
        }
        assert!(write_plan(&path,"plan_2",&plan,None).unwrap());
        assert_eq!(c.query_row("SELECT count(*) FROM studio_references",[],|r|r.get::<_,usize>(0)).unwrap(),22);
        assert!(!write_plan(&path,"plan_2",&SavedSquad{formation:"3-5-2".into(),..Default::default()},None).unwrap());
        select(&path,"plan_2","GK").unwrap();
        assert!(write_plan(&path,"plan_3",&plan,None).unwrap());
        assert_eq!(resume(&path),("plan_2".into(),"GK".into()));
        c.execute("INSERT INTO player_matches VALUES('Renamed',81,'2026-04-04')",[]).unwrap();
        let mut loaded=read_plan(&path,"plan_2").unwrap();
        assert_eq!(loaded.starters["GK"],"Renamed");
        assert_eq!(loaded.backups["GK"],["Backup-GK [unresolved]"]);
        for shape in FORMATIONS {
            remap(&mut loaded,shape);
            assert_eq!(loaded.formation,*shape);
            assert_eq!(loaded.starters.len(),11);
            assert_eq!(loaded.backups.len(),11);
            assert_eq!(loaded.starters["GK"],"Renamed");
            for (slot,player) in &loaded.starters {
                if slot!="GK" {assert_eq!(loaded.backups[slot][0],player.replace("Player-","Backup-"));}
            }
            store(&path,"plan_2",&loaded,"GK").unwrap();
            let check=read_plan(&path,"plan_2").unwrap();
            assert_eq!(check.starters,loaded.starters);
            assert_eq!(check.backups,loaded.backups);
        }
        c.execute_batch("CREATE TRIGGER reject_plan BEFORE UPDATE ON squad_plans BEGIN
            SELECT RAISE(ABORT,'Write failed'); END;").unwrap();
        loaded.starters.remove("GK");
        assert!(store(&path,"plan_2",&loaded,"LCB").is_err());
        assert_eq!(read_plan(&path,"plan_2").unwrap().starters["GK"],"Renamed");
        assert_eq!(resume(&path),("plan_2".into(),"GK".into()));
        assert_eq!(read_plan(&path,"plan_3").unwrap().formation,"3-1-4-2");
        c.execute_batch("DROP TRIGGER reject_plan;
            UPDATE squad_plans SET plan_json='unreadable' WHERE plan_key='plan_3';").unwrap();
        assert!(read_plan(&path,"plan_3").is_err());
        assert!(store(&path,"plan_3",&plan,"GK").is_err());
        assert_eq!(c.query_row("SELECT plan_json FROM squad_plans WHERE plan_key='plan_3'",[],|r|r.get::<_,String>(0)).unwrap(),"unreadable");
        drop(c);
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn keeps_versatile_player_for_the_scarce_slot(){
        assert_eq!(assign(&[vec![10.,9.],vec![9.,1.]]),vec![Some(1),Some(0)]);
        assert_eq!(assign(&[vec![0.],vec![6.],vec![7.]]),vec![None,None,Some(0)]);
        assert_eq!(assign(&[vec![],vec![]]),vec![None,None]);
        assert_eq!(assign(&[vec![0.,f64::NAN],vec![0.,6.]]),vec![None,Some(1)]);
    }
    #[test]
    fn formations_use_distinct_wide_roles(){
        for f in FORMATIONS {
            let slots=formation_slots(f);
            assert_eq!(slots.len(),11);
            assert_eq!(slots.iter().filter(|s|s.pos_group=="GK").count(),1);
            let wing=if *f=="5-2-1-2"{"WB"}else if f.starts_with('3'){"WM"}else{"FB"};
            assert_eq!(slots.iter().filter(|s|s.pos_group==wing).count(),2);
        }
    }
}

#[derive(Clone, Debug)]
pub struct SquadIssue {
    pub severity: &'static str, // "HIGH" | "WARN" | "GOOD"
    pub title: String,
    pub detail: String,
    pub scout_preset: &'static str, // 1-click Auto-Scout link into Scouting!
}

/// Audit position evidence and suggest checks for the selected shape.
pub fn diagnose_squad(db_path: &Path, sq: &SavedSquad) -> (f64, Vec<SquadIssue>) {
    let slots = formation_slots(&sq.formation);
    let mut issues: Vec<SquadIssue> = vec![];
    let mut resolved: Vec<(&FormationSlot, PlayerSummary, f64, f64, &'static str)> = vec![];

    let mut missing_slots = vec![];
    let mut thin_slots = vec![];
    for sl in &slots {
        if let Some(u) = sq.starters.get(sl.slot_id) {
            if let Some(dos) = get_player_summary(db_path, u) {
                let (idx, _, fam, fit) = adapted_rating_for_pos(db_path, &dos, sl.pos_group);
                resolved.push((sl, dos, idx, fam, fit));
            } else {
                missing_slots.push(sl.slot_id);
            }
        } else {
            missing_slots.push(sl.slot_id);
        }
        if sq.backups.get(sl.slot_id).map(|v| v.len()).unwrap_or(0) == 0 {
            thin_slots.push(sl.slot_id);
        }
    }

    let rated:Vec<_>=resolved.iter().map(|x|x.2).filter(|x|*x>0.).collect();
    let xi_avg=if rated.is_empty(){0.}else{(rated.iter().sum::<f64>()/rated.len() as f64*10.).round()/10.};

    if !missing_slots.is_empty() {
        issues.push(SquadIssue {
            severity: "HIGH",
            title: format!("Incomplete XI ({} empty)", missing_slots.len()),
            detail: missing_slots.join(", "),
            scout_preset: "elite",
        });
    }

    // Record evidence gaps and review prompts, without assigning blame from
    // appearance-level VPG figures. Cover and pressure are separate decisions.
    let mut untested=vec![];
    let mut small=vec![];
    let mut side=vec![];
    let mut covered=vec![];
    let mut role_data=Vec::new();
    for (sl,p,_,_,_) in &resolved{
        let Some(r)=p.stats.roles.iter().find(|r|r.role==sl.pos_group)else{
            untested.push(format!("{} at {}",p.username,sl.slot_id));
            continue;
        };
        if r.apps<4{small.push(format!("{} at {} ({})",p.username,sl.slot_id,r.apps));continue;}
        role_data.push((sl.slot_id,r));
        let [l,r]=r.sides;
        if (sl.slot_id.starts_with('L') && l==0 && r>=4) || (sl.slot_id.starts_with('R') && r==0 && l>=4) {
            side.push(format!("{} at {}",p.username,sl.slot_id));
        }
        covered.push(sl.slot_id);
    }
    if !untested.is_empty(){
        let preset=resolved.iter().filter(|(sl,p,_,_,_)|!p.stats.roles.iter().any(|r|r.role==sl.pos_group))
            .map(|(sl,_,_,_,_)|match sl.pos_group{
                "CB"=>"bpcb","CDM"=>"cdm","ST"|"FW"=>"st","WM"|"W"|"WB"|"FB"=>"wb","GK"=>"gk",_=>"creator",
            }).next().unwrap_or("elite");
        issues.push(SquadIssue{severity:"WARN",title:"Projected positions".into(),
            detail:format!("No matching role reports for {}. Verify these assignments in a trial.",untested.join(", ")),scout_preset:preset});
    }
    if !small.is_empty(){issues.push(SquadIssue{severity:"WARN",title:"Under four reports in position".into(),
        detail:small.join(", "),scout_preset:"cons"});}
    if !side.is_empty(){issues.push(SquadIssue{severity:"WARN",title:"Flank switch".into(),
        detail:format!("Only the opposite flank appears in the reports for {}. Check body orientation, overlaps and recovery runs.",side.join(", ")),scout_preset:"wb"});}
    let lines=|role:&str|role_data.iter().filter(|(_,r)|r.role==role).map(|(_,r)|*r).collect::<Vec<_>>();
    let attackers=lines("ST");
    if attackers.len()==2 && attackers.iter().all(|r|r.shots>r.peer_shots && r.passes<r.peer_passes){
        issues.push(SquadIssue{severity:"WARN",title:"Check the two strikers' link play".into(),
            detail:format!("Both take more shots and play fewer passes than the ST average across {} reports. Look for one dropping while the other pins the back line.",attackers.iter().map(|r|r.apps).sum::<i32>()),
            scout_preset:"link_st"});
    }
    let centres=lines("CB");
    if centres.len()>=2 && centres.iter().all(|r|r.passes*1.25<r.peer_passes){
        issues.push(SquadIssue{severity:"WARN",title:"Review the first pass under pressure".into(),
            detail:"The centre-backs record fewer passes than their role peers. Check whether the pivot shows, the outer CB steps out and the far side opens.".into(),scout_preset:"bpcb"});
    }
    if slots.iter().filter(|s|s.pos_group=="CDM").count()==1 && !lines("CDM").is_empty(){
        let pivot=lines("CDM")[0];
        let tag=if pivot.tackles<pivot.peer_tackles {"below"}else{"above"};
        issues.push(SquadIssue{severity:"CHECK",title:"Single pivot on turnovers".into(),
            detail:format!("{:.2} tackles per report, {tag} the CDM average. Check whether the pivot screens the first forward pass and who covers when the near CB steps.",pivot.tackles),
            scout_preset:"cdm"});
    }
    if sq.formation=="3-1-4-2" || sq.formation=="3-5-2" {
        issues.push(SquadIssue{severity:"CHECK",title:"Wide runs and the far-side recovery".into(),
            detail:"Look for the near wide midfielder running beyond when the facing passer has time. On a loss, check who protects the channel and whether the far side narrows.".into(),scout_preset:"wb"});
    }
    if covered.len()==11{issues.push(SquadIssue{severity:"GOOD",title:"Every role has supporting reports".into(),
        detail:"All eleven starters have at least four reports in the assigned role. Check how the units combine in match footage.".into(),scout_preset:""});}

    // 7. Squad Depth Check
    if !thin_slots.is_empty() {
        issues.push(SquadIssue {
            severity: "WARN",
            title: format!("No backup in {} positions", thin_slots.len()),
            detail: thin_slots.join(", "),
            scout_preset: "gems",
        });
    }

    if issues.is_empty() {
        issues.push(SquadIssue {
            severity: "GOOD",
            title: "All positions assigned".into(),
            detail:"Review the sample for each projected role.".into(),
            scout_preset: "",
        });
    }

    (xi_avg, issues)
}

#[allow(dead_code)]
pub fn format_pos_ratings_line(prs: &[PositionRating]) -> String {
    prs.iter()
        .take(5)
        .map(|r| format!("{} {:.1} {} ({}g)", r.pos, r.vpg_index, format_stars(r.star_rating), r.apps))
        .collect::<Vec<_>>()
        .join("    ")
}
