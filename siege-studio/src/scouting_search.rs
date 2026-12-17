//! FM-style conditions are typed here. Values are always SQL parameters.
//! A missing measurement fails a condition, including "less than".
use crate::db::{open_conn, ScoutFilter};
use crate::{AppWindow,ConditionRow};
use rusqlite::{params,types::Value,Connection};
use serde::{Deserialize,Serialize};
use slint::{ComponentHandle,Model,ModelRc,SharedString,VecModel};
use std::path::Path;

#[derive(Clone,Debug,Serialize,Deserialize,Default)]
pub struct Rule{
    pub field:String,
    pub op:String,
    pub value:String,
}

const TRAITS:&[(&str,&str)]=&[
    ("Passing involvement / 20","passes"),("Final pass / 20","assists"),
    ("Goal threat / 20","goals"),("Shot involvement / 20","shots"),
    ("Shot conversion / 20","conversion"),("Tackle activity / 20","tackles"),
    ("Save volume / 20","saves"),("Team clean sheets / 20","clean"),
    ("Shot stopping / 20","stopping"),
    ("Rating consistency / 20","steady"),("Season goal involvement / 20","output"),
];

const JOBS:&[(&str,&str)]=&[
    ("Outside CB games","WCB"),("Central CB games","CCB"),("Back four CB games","CB4"),
    ("Lone pivot games","DM1"),("Double pivot games","DM2"),("Wide mid in a three","WM3"),
];

// These fields use the same checked match sample as the open profile.
// The prefix distinguishes a count of observations from a season total.
const EVIDENCE:&[(&str,&str)]=&[
    ("Observed matches","observed_matches"),
    ("Observed possessions won","won"),("Observed possessions lost","lost"),
    ("Observed runs tracked in behind","tracked"),("Observed wide 1v1s won","wide"),
    ("Observed runner tracking %","tracked_pct"),("Observed wide 1v1 win %","wide_pct"),
    ("Observed 1v1 win %","duels_pct"),("Observed shots blocked","blocks"),
    ("Observed clearances","clearances"),("Observed saves","saves"),
    ("Observed 1v1s won","duels"),("Observed interceptions","interceptions"),
    ("Observed cutbacks stopped","cutstop"),("Observed cover stops","cover"),
    ("Observed aerial wins","aerial"),("Observed counters stopped","counters"),
    ("Observed pass completion %","passing_pct"),("Observed pressured passing %","pressure_pct"),
    ("Observed completed passes","passing"),("Observed passes received","receptions"),
    ("Observed outlet completion %","outlets_pct"),("Observed save rate %","save_pct"),
    ("Observed progressive passes","progressive"),("Observed line-breaking passes","lines"),
    ("Observed progressive carries","carry"),("Observed runs in behind","runs"),
    ("Observed take-ons won","takeon"),("Observed box touches","box"),
    ("Observed take-on success %","takeon_pct"),("Observed shot conversion %","conversion_pct"),
    ("Observed shots","shots"),("Observed goals","goals"),
    ("Observed key passes","key"),("Observed cutbacks completed","cutbacks"),
    ("Observed layoffs retained","layoff"),
    ("Observed 1v1 stops","stops"),("Observed crosses claimed","claims"),
    ("Observed keeper catches","catches"),
    ("Observed sweeps won","sweeps"),("Observed net xT","xt"),
    ("Observed xT created","xt_created"),("Observed xT conceded","xt_conceded"),
    ("Observed xG","xg"),("Observed xA","xa"),
];

fn observed(field:&str)->Option<&'static str>{
    // Keep saved searches written before the net/created/conceded split.
    if field=="Observed xT gained"{return Some("xt");}
    EVIDENCE.iter().find(|f|f.0==field).map(|p|p.1)
}

const NUMBERS:&[(&str,&str)]=&[
    ("Season appearances","nullif(json_extract(stats_summary_json,'$.season.apps'),0)"),
    ("Role appearances","(SELECT nullif(json_extract(l.value,'$.matches'),0) FROM json_each(stats_summary_json,'$.roles') l WHERE json_extract(l.value,'$.role')=primary_pos LIMIT 1)"),
    ("Season goals","json_extract(stats_summary_json,'$.season.goals')"),
    ("Season assists","json_extract(stats_summary_json,'$.season.assists')"),
    ("Season G + A","(json_extract(stats_summary_json,'$.season.goals')+json_extract(stats_summary_json,'$.season.assists'))"),
    ("Season rating","json_extract(stats_summary_json,'$.season.rating')"),
    ("Scouting rating","nullif(vpg_index,0)"),("Match reports","CASE WHEN json_extract(stats_summary_json,'$.basis')='linked fixtures' THEN total_apps END"),
    ("Role average","(SELECT nullif(json_extract(l.value,'$.avg'),0) FROM json_each(stats_summary_json,'$.roles') l WHERE json_extract(l.value,'$.role')=primary_pos LIMIT 1)"),
    ("Leagues played","nullif(json_array_length(stats_summary_json,'$.season.leagues'),0)"),
];

const RATES:&[(&str,&str,usize)]=&[
    ("Passes per game","passes_pg",0),("Tackles per game","tackles_pg",1),
    ("Shots per game","shots_pg",2),
    ("Goals per game","goals_pg",3),("Assists per game","assists_pg",4),
    ("Saves per game","saves_pg",5),("Clean sheets %","clean_sheet_pct",6),
];

// Keep category menus short. Use the same field names for saved searches and SQL.
const GROUPS:&[&str]=&["General","Attributes","Lineup","Per game","Defence","On ball","Attack"];
fn group(field:&str)->&'static str {
    if TRAITS.iter().any(|t|t.0==field) {return "Attributes";}
    if JOBS.iter().any(|t|t.0==field) {return "Lineup";}
    if RATES.iter().any(|t|t.0==field) {return "Per game";}
    match observed(field) {
        Some("observed_matches")=>"General",
        Some("passing"|"passing_pct"|"pressure_pct"|"progressive"|"lines"|"carry"|"won"|"lost"|"receptions"
            |"xt"|"xt_created"|"xt_conceded")=>"On ball",
        Some("runs"|"takeon"|"takeon_pct"|"shots"|"goals"|"conversion_pct"|"box"|"key"|"cutbacks"|"layoff"|"xg"|"xa")=>"Attack",
        Some(_)=>"Defence",
        None=>"General",
    }
}

fn fields()->impl Iterator<Item=&'static str>{
    NUMBERS.iter().map(|x|x.0).chain(TRAITS.iter().map(|x|x.0))
        .chain(JOBS.iter().map(|x|x.0)).chain(RATES.iter().map(|x|x.0))
        .chain(EVIDENCE.iter().map(|x|x.0))
}
fn strings<'a>(items:impl Iterator<Item=&'a str>)->ModelRc<SharedString>{
    ModelRc::new(VecModel::from(items.map(SharedString::from).collect::<Vec<_>>()))
}
fn select_field(row:&mut ConditionRow,field:&str){
    let label=group(field);
    row.group=label.into();
    row.options=strings(fields().filter(|name|group(name)==label));
    row.field=field.into();
}

fn expression(field:&str,league:bool,role:&str)->Option<String>{
    if let Some((_,sql))=NUMBERS.iter().find(|x|x.0==field){return Some(sql.to_string());}
    if let Some((_,key))=TRAITS.iter().find(|x|x.0==field){
        return Some(format!("(SELECT json_extract(a.value,'$.grade') FROM json_each(stats_summary_json,'$.attributes') a
                        WHERE json_extract(a.value,'$.key')='{key}' LIMIT 1)"));
    }
    if let Some((_,job))=JOBS.iter().find(|x|x.0==field){
        let family=match *job{"DM1"|"DM2"=>"CDM","WM3"=>"WM",_=>"CB"};
        if !role.is_empty() && role!="ALL" && role!=family{return Some("NULL".into());}
        let restriction=if league{" AND job.league_slug=current_league_slug"}else{""};
        return Some(format!("(SELECT nullif(count(*),0) FROM studio_assignments job
            JOIN fixtures fx ON fx.match_id=job.match_id AND fx.season=json_extract(stats_summary_json,'$.season.label')
            WHERE job.uid=json_extract(stats_summary_json,'$.account') AND job.job='{job}'{restriction})"));
    }
    if let Some((_,key,i))=RATES.iter().find(|x|x.0==field){
        return Some(format!("CASE WHEN json_extract(stats_summary_json,'$.field_reports[{i}]')>0
                    THEN json_extract(stats_summary_json,'$.{key}') END"));
    }
    None
}

fn operator(name:&str)->Option<&'static str>{
    match name{"At least"=>Some(">="),"At most"=>Some("<="),"Exactly"=>Some("="),
               "Above"=>Some(">"),"Below"=>Some("<"), _=>None}
}

fn number(text:&str)->Option<f64>{
    text.trim().replace(',',".").parse::<f64>().ok().filter(|v|v.is_finite() && *v>=0.)
}

fn threshold(field:&str,text:&str)->Option<f64>{
    if observed(field)==Some("xt"){
        text.trim().replace(',',".").parse::<f64>().ok().filter(|v|v.is_finite())
    }else{number(text)}
}

/// The catalog validates roster hashes, active revisions and withdrawals.
/// Stage only the fields requested, on the connection that runs this search.
/// Missing measurements deliberately have no row, even for "At most 0".
pub fn stage_evidence(c:&Connection,db:&Path,f:&ScoutFilter,league:&str,role:&str,season:&str)->rusqlite::Result<()>{
    let mut keys=f.rules.iter().filter(|r|!r.value.trim().is_empty())
        .filter_map(|r|observed(&r.field)).collect::<Vec<_>>();
    if keys.is_empty() && !f.video_only{return Ok(())}
    keys.sort_unstable();
    keys.dedup();
    let book=crate::scouting_videos::catalog(db);
    c.execute_batch("CREATE TEMP TABLE scout_observed(uid INTEGER NOT NULL,field TEXT NOT NULL,
        amount REAL NOT NULL,PRIMARY KEY(uid,field)) WITHOUT ROWID")?;
    let mut insert=c.prepare("INSERT INTO temp.scout_observed VALUES(?1,?2,?3)")?;
    if f.video_only{
        for (uid,n) in book.links_in(role,league,season){
            insert.execute(params![uid,"links",n])?;
        }
    }
    if !keys.is_empty(){
        book.visit_values(role,league,season,&keys,|uid,key,n|insert.execute(params![uid,key,n]).map(|_|()))?;
    }
    Ok(())
}

pub fn conditions(filters:&ScoutFilter,league:&str,role:&str,historical:bool,args:&mut Vec<Value>,clauses:&mut Vec<String>){
    let scoped=!league.is_empty() && league!="ALL";
    if filters.video_only {
        clauses.push("EXISTS(SELECT 1 FROM temp.scout_observed ev WHERE ev.uid=json_extract(stats_summary_json,'$.account')
            AND ev.field='links' AND ev.amount>0)".into());
    }
    if filters.main_only && !role.is_empty() && role!="ALL"{
        if historical{
            clauses.push("selected_main=primary_pos".into());
        }else if scoped{
            clauses.push("EXISTS(SELECT 1 FROM studio_league_rows m WHERE m.slug=current_league_slug
                  AND m.selected='ALL' AND m.handle=lower(username) AND m.role=primary_pos)".into());
        }else{
            clauses.push("EXISTS(SELECT 1 FROM player_ratings m WHERE m.username=studio_role_cards.username
                        AND m.primary_pos=studio_role_cards.primary_pos)".into());
        }
    }
    // A report minimum also applies to the actual denominator of each rate.
    // A grade with no action line cannot meet a passes-per-game sample floor.
    // Fail an invalid rule atomically. Earlier binds in this group must not
    // survive after its SQL has been discarded.
    let start = (args.len(), clauses.len());
    let mut group=Vec::new();
    let min_reports=filters.rules.iter().filter(|r|!filters.any && r.field=="Match reports")
        .filter_map(|r|number(&r.value).and_then(|n|match r.op.as_str(){
            "At least"|"Exactly"=>Some(n.ceil()),"Above"=>Some(n.floor()+1.),_=>None,
        })).fold(0.,f64::max);
    for rule in &filters.rules {
        if rule.value.trim().is_empty(){continue;}
        let value_sql=if let Some(field)=observed(&rule.field){
            Some(format!("(SELECT ev.amount FROM temp.scout_observed ev
                WHERE ev.uid=json_extract(stats_summary_json,'$.account') AND ev.field='{field}')"))
        }else{expression(&rule.field,scoped,role)};
        let (Some(key),Some(op),Some(value))=(value_sql,operator(&rule.op),threshold(&rule.field,&rule.value)) else{
            args.truncate(start.0);
            clauses.truncate(start.1);
            clauses.push("0".into());return;
        };
        if min_reports>0. {
            if let Some((_,_,i))=RATES.iter().find(|rate|rate.0==rule.field){
                args.push(min_reports.into());
                clauses.push(format!("json_extract(stats_summary_json,'$.field_reports[{i}]')>=?{}",args.len()));
            }
        }
        args.push(value.into());
        // A lower bound can prove a floor, never equality or a ceiling.
        let precise=if matches!(rule.field.as_str(),"Season appearances"|"Season goals"|"Season assists"|"Season G + A")
            && matches!(op,"="|"<="|"<"){
            "coalesce(json_extract(stats_summary_json,'$.season.minimum'),0)=0 AND "
        }else{""};
        group.push(format!("({precise}{key} {op} ?{})",args.len()));
    }
    if !group.is_empty(){
        clauses.push(format!("({})",group.join(if filters.any{" OR "}else{" AND "})));
    }
}

pub fn collect(u:&AppWindow)->Vec<Rule>{
    u.get_search_conditions().iter().map(|row|Rule{field:row.field.to_string(),
        op:row.operation.to_string(),value:row.value.to_string()}).collect()
}

fn rows(rules:&[Rule])->ModelRc<ConditionRow>{
    ModelRc::new(VecModel::from(rules.iter().map(|r|{
        let mut row=ConditionRow{operation:r.op.clone().into(),value:r.value.clone().into(),..Default::default()};
        select_field(&mut row,&r.field);
        row
    }).collect::<Vec<_>>()))
}

#[derive(Serialize,Deserialize)]
struct Search{
    filters:ScoutFilter,position:String,league:String,query:String,sort:String,ascending:bool,
}

fn schema(c:&Connection)->rusqlite::Result<()>{
    c.execute_batch("CREATE TABLE IF NOT EXISTS studio_saved_searches(
        label TEXT PRIMARY KEY COLLATE NOCASE, definition TEXT NOT NULL, updated TEXT NOT NULL);")
}

fn load_names(u:&AppWindow,db:&Path){
    let Ok(c)=open_conn(db) else{return;};
    if schema(&c).is_err(){return;}
    let Ok(mut statement)=c.prepare("SELECT label FROM studio_saved_searches ORDER BY label COLLATE NOCASE")else{return;};
    let Ok(results)=statement.query_map([],|r|r.get::<_,String>(0))else{return;};
    let mut titles:Vec<SharedString>=vec!["Saved searches".into()];
    titles.extend(results.flatten().map(SharedString::from));
    u.set_saved_searches(ModelRc::new(VecModel::from(titles)));
}

fn save(c:&Connection,label:&str,search:&Search)->Result<(),String>{
    let label=label.trim();
    if label.is_empty() || label.eq_ignore_ascii_case("Saved searches") || label.chars().count()>70{
        return Err("Enter a search name of up to 70 characters".into());
    }
    if search.filters.rules.iter().any(|r|threshold(&r.field,&r.value).is_none() || operator(&r.op).is_none() ||
                                              (expression(&r.field,false,"ALL").is_none() && observed(&r.field).is_none())){
        return Err("Enter a number for each condition".into());
    }
    schema(c).map_err(|e|e.to_string())?;
    c.execute("INSERT INTO studio_saved_searches VALUES(?1,?2,datetime('now'))
        ON CONFLICT(label) DO UPDATE SET definition=excluded.definition,updated=excluded.updated",
        params![label,serde_json::to_string(search).map_err(|e|e.to_string())?]).map_err(|e|e.to_string())?;
    Ok(())
}

pub fn read(u:&AppWindow)->ScoutFilter{
    ScoutFilter {
        season:u.get_scout_season().to_string(),
        nationality:u.get_f_nat().to_string(),exclude_club:u.get_f_exclude_club().to_string(),
        hidden_gems_only:u.get_f_hidden_gems(),video_only:u.get_f_video(),linked_only:u.get_f_linked(),
        main_only:u.get_f_main(),any:u.get_match_any(),rules:collect(u),..Default::default()
    }
}

// One editor for presets, saved searches and manual conditions.
const PRESETS:&[(&str,&str,&str,&[(&str,&str)])]=&[
    ("elite","High rating","ALL",&[("Season appearances","15"),("Scouting rating","72"),("Rating consistency / 20","14")]),
    ("gems","Above role","ALL",&[("Season appearances","10")]),
    ("gk","Clean sheets","GK",&[("Match reports","10"),("Clean sheets %","30")]),
    ("bpcb","Passing CB","CB",&[("Match reports","10"),("Passes per game","8.5"),("Tackles per game","1")]),
    ("stopper_cb","Stopper CB","CB",&[("Match reports","10"),("Tackles per game","1.4"),("Clean sheets %","25")]),
    ("wide_cb","Outside CB","CB",&[("Outside CB games","5"),("Tackle activity / 20","12")]),
    ("cdm","Ball winner","CDM",&[("Match reports","10"),("Tackles per game","1.4"),("Passes per game","10")]),
    ("creator","Creator","CAM",&[("Match reports","10"),("Assists per game","0.35"),("Passes per game","11")]),
    ("wb","Wide mid","WM",&[("Match reports","10"),("Tackles per game","1.1"),("Passes per game","8.5")]),
    ("link_st","Link-up ST","ST",&[("Match reports","10"),("Assists per game","0.30"),("Passes per game","8")]),
    ("st","Scoring ST","ST",&[("Match reports","10"),("Goals per game","0.65")]),
    ("cons","Consistent","ALL",&[("Season appearances","15"),("Rating consistency / 20","16")]),
];
pub fn reset(u:&AppWindow){
    u.set_search_conditions(ModelRc::default());u.set_search_name("".into());u.set_search_notice("".into());
    u.set_match_any(false);u.set_quick_filters(false);u.set_f_nat("".into());u.set_f_exclude_club("".into());
    u.set_f_hidden_gems(false);u.set_f_linked(false);u.set_f_video(false);u.set_f_main(false);
}
pub fn preset(u:&AppWindow,key:&str){
    let Some(&(id,_,position,criteria))=PRESETS.iter().find(|p|p.0==key||p.1==key)else{return;};
    reset(u);
    if position!="ALL"{u.set_scout_pos(position.into());}
    u.set_f_hidden_gems(id=="gems");
    let rules=criteria.iter().map(|&(field,value)|Rule{field:field.into(),op:"At least".into(),
        value:value.into()}).collect::<Vec<_>>();
    u.set_search_conditions(rows(&rules));
}

fn restore(u:&AppWindow,v:Search){
    let f=v.filters;
    let active=u.get_scout_seasons().row_data(0).unwrap_or_default();
    u.set_scout_season(if f.season.is_empty(){active}else{f.season.into()});
    u.set_scout_query(v.query.into());u.set_scout_pos(v.position.into());u.set_scout_league(v.league.into());
    u.set_scout_sort_col(v.sort.into());u.set_scout_sort_asc(v.ascending);
    u.set_quick_filters(!f.nationality.is_empty() || !f.exclude_club.is_empty());
    u.set_f_nat(f.nationality.into());u.set_f_exclude_club(f.exclude_club.into());
    u.set_f_hidden_gems(f.hidden_gems_only);u.set_f_video(f.video_only);u.set_f_linked(f.linked_only);
    u.set_f_main(f.main_only);u.set_match_any(f.any);u.set_search_conditions(rows(&f.rules));
    u.invoke_refresh_scouting();
}

pub fn league_index(u:&AppWindow,slug:&str)->i32{
    u.get_scout_league_codes().iter().position(|v|v==slug).unwrap_or_default() as i32
}

pub fn load_leagues(u:&AppWindow,db:&Path) {
    if let Ok(labels)=open_conn(db).and_then(|c|crate::scouting_period::seasons(&c)){
        let previous=u.get_scout_seasons().row_data(0);
        if let Some(current)=labels.first(){
            if u.get_scout_season().is_empty() || previous.is_some_and(|p|p==u.get_scout_season()){
                u.set_scout_season(current.clone().into());
            }
        }
        u.set_scout_seasons(strings(labels.iter().map(String::as_str)));
    }
    let source=crate::db::get_leagues(db);
    if source.is_empty() {return;}
    let mut codes=vec![SharedString::from("ALL")];
    let mut labels=vec![SharedString::from("All leagues")];
    let mut leagues=Vec::new();
    for item in source {
        let known=crate::db::league_meta(&item.league_slug).0;
        let name=if known!="VPG"{known}else if !item.name.is_empty() && item.name!="VPG"{
            item.name.as_str()
        }else{item.league_slug.as_str()};
        let title:SharedString=if labels.iter().any(|label|label==name){
            format!("{name} ({})",item.league_slug).into()
        }else{name.into()};
        labels.push(title.clone());
        codes.push(item.league_slug.clone().into());
        leagues.push(crate::LeagueItem{slug:item.league_slug.into(),name:title,region:item.region.into(),
            teams:item.teams_count,fixtures:item.fixtures_count,players:item.lb_players,sync_mode:item.sync_mode.into()});
    }
    u.set_competition_names(ModelRc::new(VecModel::from(labels[1..].to_vec())));
    u.set_leagues(ModelRc::new(VecModel::from(leagues)));
    u.set_scout_league_options(ModelRc::new(VecModel::from(labels)));
    u.set_scout_league_codes(ModelRc::new(VecModel::from(codes)));
    u.set_scout_league_index(league_index(u,&u.get_scout_league()));
    u.set_rank_league_index(league_index(u,&u.get_rank_league()));
    u.set_comp_left((league_index(u,&u.get_selected_league_slug())-1).max(0));
    u.set_comp_right((league_index(u,&u.get_selected_league2_slug())-1).max(0));
}

pub fn install(u:&AppWindow,db:&Path){
    load_leagues(u,db);
    let weak=u.as_weak();
    u.on_choose_league(move |name|{
        let Some(u)=weak.upgrade()else{return;};
        if let Some(i)=u.get_scout_league_options().iter().position(|item|item==name){
            if let Some(code)=u.get_scout_league_codes().row_data(i) {
                u.set_scout_league(code);
                u.set_scout_league_index(i as i32);
                u.invoke_refresh_scouting();
            }
        }
    });
    let weak=u.as_weak();
    u.on_move_results(move |step|{
        if let Some(u)=weak.upgrade(){
            if step<0 || u.get_scout_next(){
                u.set_scout_page((u.get_scout_page()+step.signum()).max(0));
                u.invoke_refresh_scouting();
            }
        }
    });
    u.set_search_groups(strings(GROUPS.iter().copied()));
    u.set_search_presets(strings(std::iter::once("Presets").chain(PRESETS.iter().map(|p|p.1))));
    let weak=u.as_weak();
    u.on_reset_scout_filters(move||if let Some(u)=weak.upgrade(){reset(&u);u.invoke_refresh_scouting();});
    let weak=u.as_weak();
    u.on_apply_scout_preset(move|name|if let Some(u)=weak.upgrade(){preset(&u,&name);u.invoke_refresh_scouting();});
    load_names(u,db);
    let weak=u.as_weak();
    u.on_change_condition(move |i,key,value|{
        let Some(u)=weak.upgrade()else{return;};
        let model=u.get_search_conditions();
        let Some(mut item)=model.row_data(i as usize)else{return;};
        match key.as_str(){
            "group"=>{
                let Some(option)=fields().find(|name|group(name)==value.as_str())else{return;};
                select_field(&mut item,option);
            }
            "field"=>select_field(&mut item,&value),
            "op"=>item.operation=value,"value"=>item.value=value,_=>return,
        }
        model.set_row_data(i as usize,item);
        let invalid=model.iter().any(|r|!r.value.trim().is_empty() && threshold(&r.field,&r.value).is_none());
        u.set_search_notice(if invalid{"Enter a valid number"}else{""}.into());
        if key=="value"{u.invoke_filter_scouting();}else{u.invoke_refresh_scouting();}
    });
    let weak=u.as_weak();
    u.on_edit_conditions(move |index|{
        let Some(u)=weak.upgrade()else{return;};
        let mut rules=collect(&u);
        if index<0{
            let field=fields().find(|f|!rules.iter().any(|r|r.field==*f)).unwrap_or("Season appearances");
            rules.push(Rule{field:field.to_string(),op:"At least".into(),value:String::new()});
        }else if (index as usize)<rules.len(){rules.remove(index as usize);}
        u.set_search_conditions(rows(&rules));
        u.set_search_notice("".into());
        u.invoke_refresh_scouting();
    });
    let weak=u.as_weak();
    let path=db.to_owned();
    u.on_store_search(move ||{
        let Some(u)=weak.upgrade()else{return;};
        let search=Search{filters:read(&u),position:u.get_scout_pos().to_string(),league:u.get_scout_league().to_string(),
           query:u.get_scout_query().to_string(),sort:u.get_scout_sort_col().to_string(),ascending:u.get_scout_sort_asc()};
        let result=open_conn(&path).map_err(|e|e.to_string()).and_then(|c|save(&c,&u.get_search_name(),&search));
        match result{
            Ok(())=>{load_names(&u,&path);u.set_search_notice("Saved".into());}
            Err(e)=>u.set_search_notice(e.into()),
        }
    });
    let weak=u.as_weak();
    let path=db.to_owned();
    u.on_load_search(move |label|{
        let Some(u)=weak.upgrade()else{return;};
        if label=="Saved searches"{return;}
        let data=open_conn(&path).ok().and_then(|c|c.query_row(
            "SELECT definition FROM studio_saved_searches WHERE label=?1",[label.as_str()],|r|r.get::<_,String>(0)).ok());
        if let Some(search)=data.and_then(|d|serde_json::from_str::<Search>(&d).ok()){
            u.set_search_name(label);
            u.set_search_notice("".into());
            restore(&u,search);
        }else{u.set_search_notice("Could not load this search".into());}
    });
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn incomplete_counts_can_prove_only_a_floor(){
        let c=Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE cards(stats_summary_json TEXT);").unwrap();
        for minimum in [true,false]{
            c.execute("INSERT INTO cards VALUES(?1)",[serde_json::json!({"season":{"apps":47,"minimum":minimum}}).to_string()]).unwrap();
        }
        for (op,val,expected) in [("At least",47,2),("Above",46,2),("Exactly",47,1),("At most",47,1),("Below",48,1)]{
            let f=ScoutFilter{rules:vec![Rule{field:"Season appearances".into(),op:op.into(),value:val.to_string()}],..Default::default()};
            let(mut args,mut where_)=Default::default();
            conditions(&f,"ALL","ALL",false,&mut args,&mut where_);
            let sql=format!("SELECT count(*) FROM cards WHERE {}",where_.join(" AND "));
            assert_eq!(c.query_row(&sql,rusqlite::params_from_iter(args),|r|r.get::<_,i32>(0)).unwrap(),expected);
        }
    }

    #[test]
    fn observed_counts_never_use_unknown_as_zero_or_duplicate_the_player(){
        let c=Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TEMP TABLE scout_observed(uid,field,amount,PRIMARY KEY(uid,field));
            INSERT INTO scout_observed VALUES(7,'won',0),(7,'links',4),(8,'links',9),(9,'won',0);
            CREATE TABLE cards AS SELECT json_object('account',column1) stats_summary_json FROM (VALUES(7),(8),(9));").unwrap();
        let rule=Rule{field:"Observed possessions won".into(),op:"At most".into(),value:"0".into()};
        let f=ScoutFilter{video_only:true,rules:vec![rule.clone(),rule],..Default::default()};
        let(mut args,mut where_)=Default::default();
        conditions(&f,"ALL","ALL",false,&mut args,&mut where_);
        assert_eq!(args.len(),2);
        let sql=format!("SELECT group_concat(json_extract(stats_summary_json,'$.account')) FROM cards WHERE {}",where_.join(" AND "));
        assert_eq!(c.query_row(&sql,rusqlite::params_from_iter(args),|r|r.get::<_,String>(0)).unwrap(),"7");
        assert_eq!(expression("Outside CB games",false,"GK").as_deref(),Some("NULL"));
        assert!(expression("Outside CB games",true,"CB").unwrap().contains("job.league_slug"));
    }
    #[test]
    fn scouting_rules_use_parameter_values_and_nulls_fail(){
        assert_eq!(observed("Observed save rate %"),Some("save_pct"));
        assert_eq!(group("Observed save rate %"),"Defence");
        assert_eq!(observed("Observed keeper catches"),Some("catches"));
        assert_eq!(group("Observed keeper catches"),"Defence");
        assert_ne!(observed("Observed keeper catches"),observed("Observed crosses claimed"));
        assert_ne!(observed("Observed keeper catches"),observed("Observed saves"));
        assert_eq!(observed("Observed layoffs retained"),Some("layoff"));
        assert_eq!(group("Observed layoffs retained"),"Attack");
        assert_eq!(threshold("Observed net xT","-0,02"),Some(-0.02));
        assert_eq!(threshold("Observed goals","-1"),None);
        assert_eq!(threshold("Observed net xT","-infinity"),None);
        let c=Connection::open_in_memory().unwrap();
        let mut filter=ScoutFilter::default();
        for field in ["Season assists","Final pass / 20"]{
            filter.rules.push(Rule{field:field.into(),op:"At most".into(),value:"8".into()});
        }
        let test=|f:&ScoutFilter|{
            let(mut args,mut where_)=Default::default();
            conditions(f,"ALL","ALL",false,&mut args,&mut where_);
            let sql=format!("SELECT count(*) FROM (SELECT '{{\"season\":{{\"assists\":0}}}}' AS stats_summary_json) WHERE {}",where_.join(" AND "));
            c.query_row(&sql,rusqlite::params_from_iter(args),|r|r.get::<_,i32>(0)).unwrap()
        };
        assert_eq!(test(&filter),0);filter.any=true;assert_eq!(test(&filter),1);
        filter.rules[1].value="bad".into();assert_eq!(test(&filter),0);
    }
    #[test]
    fn scouting_saved_search_roundtrip(){
        let c=Connection::open_in_memory().unwrap();
        let mut f=ScoutFilter{main_only:true,any:true,..Default::default()};
        f.rules.push(Rule{field:"Tackle activity / 20".into(),op:"At least".into(),value:"14".into()});
        let s=Search{filters:f,position:"CDM".into(),league:"Elite-A".into(),query:"".into(),
                     sort:"index".into(),ascending:false};
        save(&c,"Pivot",&s).unwrap();
        let v:String=c.query_row("SELECT definition FROM studio_saved_searches WHERE label='pivot'",[],|r|r.get(0)).unwrap();
        let t:Search=serde_json::from_str(&v).unwrap();
        assert_eq!(t.filters.rules.len(),1);assert!(t.filters.main_only && t.filters.any);
        assert_eq!(t.position,"CDM");assert_eq!(t.league,"Elite-A");
    }
}
