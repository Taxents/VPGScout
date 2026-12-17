//! Verified, match-bound projections shared with the web directory.
#[path="scouting_sql.rs"]
mod sql;
pub(super) use sql::{read as from_database,valid_roster};

use super::{read_small,sha,Catalog,Entry};
use crate::{ScoutValue, VideoMoment};
use serde::Deserialize;
use std::collections::{BTreeMap,HashMap,HashSet};
use std::path::Path;

#[derive(Debug,Deserialize)]
struct Source {
    key:String,
    league:String,
    season:String,
}

#[derive(Default,Debug,Deserialize)]
pub(super) struct Index {
    schema:i32,
    sources:BTreeMap<i32,Source>,
    players:HashMap<i64,Player>,
}

#[derive(Debug,Deserialize)]
struct Player {
    profiles:Vec<Profile>,
    clips:Vec<Clip>,
}

#[derive(Debug,Deserialize)]
pub struct Profile {
    pub job:String,
    pub source:Vec<i32>,
    pub pros:Vec<String>,
    pub cons:Vec<String>,
    role:String,
    league:String,
    order:Vec<String>,
    stats:HashMap<String,Stat>,
    values:HashMap<String,f64>,
}

#[derive(Debug,Deserialize)]
struct Stat {label:String,value:String,note:String,n:u32}

impl Stat {
    fn supported(&self)->bool {
        self.n>0 && !self.label.trim().is_empty() && !self.value.trim().is_empty()
    }

    fn explanation(&self)->String {
        if self.value.ends_with('%') && self.note.is_empty(){format!("n={}",self.n)}
        else{self.note.split_whitespace().collect::<Vec<_>>().join(" ")}
    }
}

#[derive(Debug,Deserialize)]
struct Clip {
    mid:i32,
    at:i32,
    clock:Option<u32>,
    date:String,
    key:String,
    league:String,
    role:String,
    kind:String,
    title:String,
    versus:String,
}

impl Profile {
    pub fn fields(&self)->Vec<ScoutValue>{
        let mut labels=HashSet::new();
        self.order.iter().filter_map(|k|self.stats.get(k))
            .filter(|item|item.supported() && labels.insert(item.label.trim().to_lowercase()))
            .take(5).map(|item|ScoutValue{label:item.label.clone().into(),
            value:item.value.clone().into(),note:item.explanation().into()}).collect()
    }

    /// Return ALL supported tracked video metrics (per-game rates for counting/value stats + % stats).
    pub fn all_fields(&self)->Vec<ScoutValue>{
        let mut labels=HashSet::new();
        let mut out=Vec::new();
        let games = self.source.len().max(1) as f64;
        let g_lbl = if self.source.len() == 1 { "1 VOD".to_string() } else { format!("{} VODs", self.source.len().max(1)) };
        let format_item = |k: &str, item: &Stat| -> ScoutValue {
            let per_game_meta: Option<(&str, bool)> = match k {
                "xt" => Some(("xT / game", true)),
                "xt_created" => Some(("xT created / game", true)),
                "xg" => Some(("xG / game", true)),
                "xa" => Some(("xA / game", true)),
                "won" => Some(("Possessions won / game", false)),
                "lost" => Some(("Possessions lost / game", false)),
                "interceptions" => Some(("Interceptions / game", false)),
                "progressive" => Some(("Progressive passes / game", false)),
                "carry" => Some(("Progressive carries / game", false)),
                "lines" => Some(("Line-breaking passes / game", false)),
                "runs" => Some(("Runs in behind / game", false)),
                "box" => Some(("Box touches / game", false)),
                "receptions" => Some(("Passes received / game", false)),
                "clearances" => Some(("Clearances / game", false)),
                "key" => Some(("Key passes / game", false)),
                "cutbacks" => Some(("Cutbacks / game", false)),
                "counters" => Some(("Counters stopped / game", false)),
                "touches" => Some(("Controls / game", false)),
                _ => None,
            };
            if let (Some((pg_label, is_signed)), Some(&raw_val)) = (per_game_meta, self.values.get(k)) {
                let rate = raw_val / games;
                let val_str = if is_signed && k.starts_with("xt") {
                    format!("{rate:+.2}")
                } else {
                    format!("{rate:.2}")
                };
                let tot_str = if is_signed {
                    if k.starts_with("xt") { format!("{raw_val:+.2} total · {g_lbl}") }
                    else { format!("{raw_val:.2} total · {g_lbl}") }
                } else {
                    format!("{} total · {g_lbl}", raw_val.round() as i64)
                };
                return ScoutValue { label: pg_label.into(), value: val_str.into(), note: tot_str.into() };
            }
            ScoutValue{label:item.label.clone().into(),
                value:item.value.clone().into(),note:item.explanation().into()}
        };

        const EXTRA_ORDER: &[&str] = &[
            "xt","xg","xa","won","lost","interceptions","progressive","lines","carry","runs","box","key",
            "passing","pressure","receptions","cutbacks","counters","clearances","duels","wide","tracked",
            "takeon","layoffs","touches","cover","cutstop","aerial","save","saves","stops","claims","sweeps","outlets"
        ];
        // Prioritise xT/xG/xA and possessions won/lost per game right at the top, then focus & rest.
        for k in ["xt","xg","xa","won","lost"].into_iter()
            .chain(self.order.iter().map(String::as_str))
            .chain(EXTRA_ORDER.iter().copied())
        {
            if k == "balance" {
                // Skip combined "won / lost" when per-game "won" & "lost" are shown individually.
                if self.values.contains_key("won") || self.values.contains_key("lost") {
                    continue;
                }
            }
            if let Some(item)=self.stats.get(k) {
                if item.supported() {
                    let sv = format_item(k, item);
                    if labels.insert(sv.label.as_str().trim().to_lowercase()) {
                        out.push(sv);
                    }
                }
            } else if let Some(&raw_val) = self.values.get(k) {
                if matches!(k, "xt" | "xg" | "xa" | "won" | "lost") && raw_val.is_finite() {
                    let dummy = Stat { label: k.into(), value: format!("{raw_val:.2}"), note: String::new(), n: 1 };
                    let sv = format_item(k, &dummy);
                    if labels.insert(sv.label.as_str().trim().to_lowercase()) {
                        out.push(sv);
                    }
                }
            }
        }
        let mut rest:Vec<_>=self.stats.iter()
            .filter(|(k, item)| k.as_str() != "balance" && item.supported())
            .collect();
        rest.sort_by(|a,b|a.1.label.cmp(&b.1.label));
        for (k, item) in rest {
            let sv = format_item(k, item);
            if labels.insert(sv.label.as_str().trim().to_lowercase()) {
                out.push(sv);
            }
        }
        out
    }

    pub fn stat_by_key(&self, key: &str) -> Option<ScoutValue> {
        self.stats.get(key).filter(|s|s.supported()).map(|item|ScoutValue{
            label:item.label.clone().into(),
            value:item.value.clone().into(),
            note:item.explanation().into(),
        })
    }
}

/// Build a real 14x21 attacking-oriented (left->right) season pitch heatmap from SQLite video events
/// (oriented origin/destination coordinates + match timelines when available).
pub fn season_heatmap(db: &Path, uid: i64, role: &str, league: &str, season: &str) -> (Vec<Vec<f64>>, usize, usize) {
    let Ok(c) = rusqlite::Connection::open_with_flags(db, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY) else {
        return (Vec::new(), 0, 0);
    };
    let has_table: bool = c.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name='active_video_credits')",
        [], |r| r.get(0)
    ).unwrap_or(false);
    if !has_table { return (Vec::new(), 0, 0); }
    let mut grid = vec![vec![0.0_f64; 21]; 14];
    let mut matches = HashSet::<i64>::new();
    let mut points = 0usize;
    let role_filter = if role.is_empty() || role == "ALL" { "" } else { role };
    let league_filter = if league == "ALL" { "" } else { league };
    let sql = "SELECT c.match_id, c.duty, e.data_json, COALESCE(pm.position,''), COALESCE(f.league_slug,''), COALESCE(f.season,''), COALESCE(e.event_type,''), COALESCE(e.side,-1), COALESCE(pm.team_name,''), COALESCE(f.home_team,''), COALESCE(f.away_team,''), COALESCE(e.reason,'')
        FROM active_video_credits c
        JOIN video_events e USING(match_id, revision_sha, event_id)
        LEFT JOIN fixtures f ON f.match_id = c.match_id
        LEFT JOIN player_matches pm ON pm.match_id = c.match_id AND pm.vpg_user_id = c.vpg_user_id
        WHERE c.vpg_user_id = ?1";
    let Ok(mut st) = c.prepare(sql) else { return (Vec::new(), 0, 0); };
    let Ok(rows) = st.query_map([uid], |r| {
        Ok((
            r.get::<_, i64>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, String>(3)?,
            r.get::<_, String>(4)?,
            r.get::<_, String>(5)?,
            r.get::<_, String>(6)?,
            r.get::<_, i64>(7)?,
            r.get::<_, String>(8)?,
            r.get::<_, String>(9)?,
            r.get::<_, String>(10)?,
            r.get::<_, String>(11)?,
        ))
    }) else { return (Vec::new(), 0, 0); };

    let mut add_pt = |x: f64, y: f64, mid: i64, weight: f64, count_action: bool| {
        if x.is_finite() && y.is_finite() && (0.0..=105.0).contains(&x) && (0.0..=68.0).contains(&y) {
            let gx = ((x / 105.0) * 21.0).floor().clamp(0.0, 20.0) as usize;
            let gy = ((y / 68.0) * 14.0).floor().clamp(0.0, 13.0) as usize;
            grid[gy][gx] += weight;
            matches.insert(mid);
            if count_action {
                points += 1;
            }
        }
    };

    let extract_xy = |v: &serde_json::Value, key: &str| -> Option<(f64, f64)> {
        let arr = v.get(key)?.as_array()?;
        if arr.len() >= 2 {
            Some((arr[0].as_f64()?, arr[1].as_f64()?))
        } else {
            None
        }
    };

    for row in rows.flatten() {
        let (mid, duty, data_json, pos, lg, seas, etype, ev_side, p_team, h_team, a_team, reason) = row;
        if !season.is_empty() && !seas.is_empty() && seas != season { continue; }
        if !league_filter.is_empty() && lg != league_filter { continue; }
        if !role_filter.is_empty() && crate::scouting_stats::position(&pos) != role_filter { continue; }
        let Ok(v) = serde_json::from_str::<serde_json::Value>(&data_json) else { continue; };
        // Skip pre-fix un-oriented burst/oracle rows that were saved in raw pitch coords (prevents two-sided mirroring)
        if matches!(reason.as_str(), "burst_handoff_recovery" | "box_impulse_shot_recovery" | "scoreboard_goal_oracle")
            && !v.get("oriented").and_then(|b| b.as_bool()).unwrap_or(false)
        {
            continue;
        }
        // Events are stored oriented in `ev_side`'s attacking direction (left=own goal, right=attacking goal).
        // If this player belongs to the OPPOSITE team from `ev_side` (e.g. GK save, defender interception/duel),
        // flip (x, y) -> (105 - x, 68 - y) so left is ALWAYS this player's own goal and right is attacking goal!
        let player_side = if !p_team.is_empty() && p_team == h_team {
            0i64
        } else if !p_team.is_empty() && p_team == a_team {
            1i64
        } else {
            -1i64
        };
        let flip_xy = player_side >= 0 && ev_side >= 0 && player_side != ev_side;
        let orient = |x: f64, y: f64| -> (f64, f64) {
            if flip_xy { (105.0 - x, 68.0 - y) } else { (x, y) }
        };
        let key = if duty == "receiver" { "destination" } else { "origin" };
        if let Some((rx, ry)) = extract_xy(&v, key) {
            let (x, y) = orient(rx, ry);
            add_pt(x, y, mid, 1.0, true);
            // For movement events (carries, runs, dribbles), trace intermediate corridor points
            // so the heatmap reflects actual pitch coverage rather than isolated dots.
            if duty == "actor" && (etype.contains("carry") || etype.contains("run") || etype.contains("dribble")) {
                if let Some((rdx, rdy)) = extract_xy(&v, "destination") {
                    let (dx, dy) = orient(rdx, rdy);
                    for step in 1..=4 {
                        let frac = step as f64 / 4.0;
                        add_pt(x + (dx - x) * frac, y + (dy - y) * frac, mid, 0.35, false);
                    }
                }
            }
        } else if duty == "actor" {
            for k in ["xy", "position", "point", "start_xy", "end_xy"] {
                if let Some((rx, ry)) = extract_xy(&v, k) {
                    let (x, y) = orient(rx, ry);
                    add_pt(x, y, mid, 1.0, true);
                    break;
                }
            }
        }
    }
    if points == 0 {
        return (Vec::new(), 0, 0);
    }
    (grid, matches.len(), points)
}

impl Index {
    pub(super) fn read(db:&Path,reports:&BTreeMap<i32,Entry>)->Option<Self> {
        let path=db.with_file_name("scouting-dossiers").join("observations.json");
        let raw=read_small(&path,64*1024*1024)?;
        if raw.len()<66 || raw[64]!=b'\n' || sha(&raw[65..]).as_bytes()!=&raw[..64]{return None;}
        let mut index:Self=serde_json::from_slice(&raw[65..]).ok()?;
        if index.schema!=1{return None;}
        let valid:HashSet<i32>=index.sources.iter().filter_map(|(&mid,src)|{
            let entry=reports.get(&mid)?;
            (entry.manifest.key==src.key && entry.league==src.league && entry.season==src.season
                && entry.summary.is_some()).then_some(mid)
        }).collect();
        // An expected value depends on the other fixtures too. Discard
        // estimates while a correction to its training set is pending.
        let complete=valid.len()==index.sources.len();
        index.players.retain(|uid,player|{
            let participant=|mid:&i32|{
                let entry=reports.get(mid)?;
                let p=entry.summary.as_ref()?.players.get(uid)?;
                if p.withdrawn || !valid.contains(mid) {return None;}
                Some((entry,p,p.focus.as_ref()?))
            };
            player.profiles.retain_mut(|p|{
                if !complete {
                    for key in ["xg","xa","xt"]{p.values.remove(key);p.stats.remove(key);}
                }
                !p.source.is_empty() && p.source.iter().all(|mid|{
                    participant(mid).is_some_and(|(entry,actor,focus)|{
                        (p.league.is_empty() || p.league==entry.league) &&
                        !focus.events.is_empty() && focus.role==crate::scouting_stats::position(&actor.role)
                        && (p.role=="ALL" || p.role==focus.role)
                    })
                })
            });
            if player.clips.len()>3{player.clips.clear();}
            player.clips.retain(|clip| {
                participant(&clip.mid).is_some_and(|(entry,actor,focus)|{
                    let Some(summary)=entry.summary.as_ref()else{return false;};
                    clip.key==entry.manifest.key && entry.league==clip.league && clip.date==summary.date
                    && clip.role==focus.role && clip.versus==summary.clubs[1-actor.side].name
                    && matches!(clip.kind.as_str(),"outside"|"angle"|"last"|"save"|"assist")
                    && focus.major.iter().any(|e|e.at==clip.at && e.kind==clip.kind && e.title==clip.title
                                               && e.clock==clip.clock)
                })
            });
            !player.profiles.is_empty() || !player.clips.is_empty()
        });
        Some(index)
    }
}

fn scope(league:&str)->&str{if league=="ALL"{""}else{league}}

impl Catalog {
    pub fn profile(&self,uid:i64,role:&str,league:&str)->Option<&Profile>{
        self.profile_in(uid,role,league,&self.current_season)
    }
    pub fn profile_in(&self,uid:i64,role:&str,league:&str,season:&str)->Option<&Profile>{
        let role=if role.is_empty(){"ALL"}else{role};
        self.observed.players.get(&uid)?.profiles.iter().find(|p|p.role==role &&
            p.league==scope(league) && !p.source.is_empty() && p.source.iter().all(|mid|
                self.reports.get(mid).is_some_and(|e|e.season==season)))
    }
    pub fn highlights(&self,uid:i64,role:&str,league:&str)->Vec<VideoMoment>{
        self.highlights_in(uid,role,league,&self.current_season)
    }
    pub fn highlights_in(&self,uid:i64,role:&str,league:&str,season:&str)->Vec<VideoMoment>{
        self.observed.players.get(&uid).into_iter().flat_map(|p|p.clips.iter())
            .filter(|c| (role.is_empty() || role=="ALL" || role==c.role)
                  && self.reports.get(&c.mid).is_some_and(|r|r.season==season)
                  && (scope(league).is_empty() || c.league==league))
            .map(|c|VideoMoment{
                mid:c.mid,moment:c.at,report:c.key.clone().into(),title:c.title.clone().into(),
                detail:format!("vs {}    {}    {}",c.versus,c.date,c.role).into(),
                cue:c.clock.map(|t|format!("{}:{:02}",t/60,t%60)).unwrap_or_default().into(),
            }).collect()
    }
    /// Gather a scoped slice once. This keeps pagination and search O(fixtures
    /// × participants) instead of rescanning every fixture per player.
    pub fn links_in(&self,role:&str,league:&str,season:&str)->BTreeMap<i64,u32>{
        let mut totals=BTreeMap::<i64,u32>::new();
        for r in self.reports.values().filter(|e|e.season==season && (scope(league).is_empty()||e.league==league)) {
            let Some(s)=&r.summary else{continue};
            for (&uid,p) in &s.players {
                if role!="ALL" && !role.is_empty() && crate::scouting_stats::position(&p.role)!=role{continue;}
                let n=p.observed_count();
                if n>0{*totals.entry(uid).or_default()+=n;}
            }
        }
        totals
    }
    pub fn visit_values(&self,role:&str,league:&str,season:&str,fields:&[&str],
        mut store:impl FnMut(i64,&str,f64)->rusqlite::Result<()>)->rusqlite::Result<()> {
        for &uid in self.observed.players.keys() {
            let Some(p)=self.profile_in(uid,role,league,season) else{continue};
            for &key in fields {
                let value=if key=="observed_matches"{Some(p.source.len() as f64)}else{p.values.get(key).copied()};
                if let Some(number)=value.filter(|v|v.is_finite()){store(uid,key,number)?;}
            }
        }
        Ok(())
    }
}

impl Catalog {
    /// Compare only the selected role and season. Event counts have different
    /// exposures and missing opportunities, so they never decide a winner.
    pub fn comparison(&self,a:Option<i64>,b:Option<i64>,role:&str,season:&str,league:&str)
            ->Vec<crate::scouting_compare::CompareMetricRow>{
        use crate::scouting_compare::CompareMetricRow;
        let profiles=[a,b].map(|id|id.and_then(|uid|self.profile_in(uid,role,league,season)));
        if profiles.iter().all(Option::is_none){return vec![]}
        let [left,right]=profiles.map(|p|p.map(|d|d.source.len().to_string()).unwrap_or_default());
        let mut rows=vec![CompareMetricRow{label:"Observed matches".into(),val_a:left,val_b:right,..Default::default()}];
        // A full first card must not hide the other player's leading role
        // evidence. Rank each key by the better of its two card positions,
        // then prefer a shared priority. Swapping the players keeps the rows.
        let mut ranks=BTreeMap::<&str,[usize;2]>::new();
        for (side,profile) in profiles.iter().enumerate() {
            if let Some(p)=profile {
                for (rank,key) in p.order.iter().enumerate() {
                    let position=&mut ranks.entry(key).or_insert([usize::MAX;2])[side];
                    *position=(*position).min(rank);
                }
            }
        }
        let mut keys=ranks.into_iter().collect::<Vec<_>>();
        keys.sort_unstable_by_key(|&(key,[a,b])|(a.min(b),a.max(b),key));
        let mut labels=HashSet::new();
        for (key,_) in keys {
            let stats=profiles.map(|p|p.and_then(|d|d.stats.get(key)).filter(|s|s.supported()));
            let Some(label)=stats.iter().flatten().next().map(|s|s.label.clone()) else {continue};
            if !labels.insert(label.trim().to_lowercase()){continue;}
            let [val_a,val_b]=stats.map(|v|v.map(|s|s.value.clone()).unwrap_or_default());
            let [note_a,note_b]=stats.map(|v|v.map(Stat::explanation).unwrap_or_default());
            rows.push(CompareMetricRow{label:format!("{label}    Video"),val_a,val_b,note_a,note_b,winner:0});
            if rows.len()==6{break}
        }
        rows
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn catches_stay_separate_in_search_cards_and_either_side_of_compare(){
        let profile=|fields:&[(&str,&str,&str)]|{
            let mut stats=HashMap::new();
            let mut values=HashMap::new();
            let mut order=Vec::new();
            for &(key,label,value) in fields {
                order.push(key.to_owned());
                stats.insert(key.to_owned(),Stat{label:label.into(),value:value.into(),note:String::new(),n:1});
                values.insert(key.to_owned(),value.parse::<f64>().unwrap());
            }
            Profile{role:"GK".into(),job:"GK".into(),source:vec![7],league:"elite".into(),
                    stats,values,order,pros:vec![],cons:vec![]}
        };
        let mut book=Catalog::default();
        book.reports.insert(7,Entry{league:"elite".into(),season:"2026".into(),folder:Default::default(),
            manifest:super::super::Manifest{fixture:7,revision:String::new(),key:String::new(),files:HashMap::new()},
            summary:None});
        let a=profile(&[("saves","Saves","2"),("claims","Crosses claimed","1"),
                        ("sweeps","Sweeps won","3"),("stops","1v1 stops","1"),("passing","Passes","4")]);
        let b=profile(&[("catches","Keeper catches","1")]);
        let fields=b.fields();
        assert_eq!(fields.len(),1);
        assert_eq!(fields[0].label,"Keeper catches");
        assert_eq!(fields[0].value,"1");
        book.observed.players.insert(20,Player{profiles:vec![a],clips:vec![]});
        book.observed.players.insert(21,Player{profiles:vec![b],clips:vec![]});
        let mut hits=vec![];
        book.visit_values("GK","elite","2026",&["catches"],|uid,_,value|{
            hits.push((uid,value)); Ok(())
        }).unwrap();
        assert_eq!(hits,vec![(21,1.)]);
        for (role,league,year) in [("GK","elite","2025"),("GK","cup","2026"),("CB","elite","2026")] {
            assert!(book.comparison(Some(20),Some(21),role,year,league).is_empty());
        }
        let compare=|a,b|book.comparison(Some(a),Some(b),"GK","2026","elite");
        let rows=compare(20,21);
        let reversed=compare(21,20);
        assert_eq!(rows.len(),6);
        assert_eq!(rows.len(),reversed.len());
        for (r,rr) in rows.iter().zip(&reversed) {
            assert_eq!(r.label,rr.label);
            assert_eq!(r.val_a,rr.val_b);
            assert_eq!(r.val_b,rr.val_a);
            assert_eq!(r.winner,0);
        }
        let catch=rows.iter().find(|r|r.label=="Keeper catches    Video").unwrap();
        assert!(catch.val_a.is_empty());
        assert_eq!(catch.val_b,"1");
    }
    #[test]
    fn keeper_outlets_keep_denominator_and_do_not_repeat_passing(){
        let p:Profile=serde_json::from_value(serde_json::json!({
            "role":"GK","league":"","source":[3,4],"pros":[],"cons":[],"job":"GK",
            "order":["outlets","passing","saves","blocks","claims"],"values":{},
            "stats":{
                "outlets":{"label":"Outlet completion","value":"75%","n":9,"note":"6 / 8   1 unclear   67–78%"},
                "passing":{"label":"Outlet completion","value":"75%","n":9,"note":"6 / 8"},
                "saves":{"label":"Saves","value":"1","n":1,"note":""},
                "blocks":{"label":"Blocks","value":"3","n":0,"note":""},
                "claims":{"label":"Claims","value":"","n":4,"note":""}
            }
        })).unwrap();
        let rows=p.fields();
        assert_eq!(rows.len(),2);
        assert_eq!(rows[0].note,"6 / 8 1 unclear 67–78%");
        assert_eq!(rows[1].label,"Saves");
    }
}
