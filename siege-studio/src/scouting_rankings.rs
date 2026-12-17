//! League and category selection share the same snapshots as the player card.
use crate::{AppWindow, MediaCache, PlayerRowItem, db, scouting_season, to_player_row};
use rusqlite::{Connection, params};
use slint::{ComponentHandle, ModelRc, SharedString, VecModel};
use std::path::Path;
use std::sync::{Arc, Mutex};

const PAGE: usize=150;
const BOARDS:&[(&str,&[&str])]=&[
    ("highest_rated",&[]),("top_scorer",&["Goals"]),("top_assist",&["Assists"]),
    ("top_gk",&["Saves","Clean sheets"]),("top_cb",&["Tackles","Clean sheets"]),
    ("top_fb",&["Tackles","Assists","Clean sheets"]),("top_cdm",&["Tackles","Passes","Clean sheets"]),
    ("top_cam",&["Goals","Assists","Passes"]),("top_wingers",&["Goals","Assists","Passes"]),
    ("top_strikers",&["Goals","Assists","Shots"]),
];
fn key(label:&str)->(&'static str,usize){
    match label{
        "Goals"=>("goals",8),"Assists"=>("assists",9),"Passes"=>("passes",10),
        "Tackles"=>("tackles",11),"Saves"=>("saves",12),"Clean sheets"=>("clean",13),
        "Shots"=>("shots",14),_=>unreachable!(),
    }
}
fn labels(items:&[&str])->ModelRc<SharedString>{
    ModelRc::new(VecModel::from(items.iter().copied().map(SharedString::from).collect::<Vec<_>>()))
}

fn official(c:&Connection, media:&Mutex<MediaCache>,league:&str,board:usize,sort:&str,asc:bool,
            page:usize)->rusqlite::Result<Vec<PlayerRowItem>>{
    let (category,columns)=BOARDS[board];
    let order=match sort{
        "username"=>"username COLLATE NOCASE","club"=>"team_name COLLATE NOCASE",
        "league"=>"league","apps"=>"games","avg"=>"grade","rank"=>"place",
        _=>columns.iter().find(|c|**c==sort).map_or("place",|s|key(s).0),
    };
    let dir=if asc{"ASC"}else{"DESC"};
    let raw=scouting_season::board_sql(c)?;
    // Place is the actual rank from this league. Sorting a column must not renumber it.
    let sql=format!("WITH results(league,category,username,team_name,slug,games,place,grade,
                goals,assists,passes,tackles,saves,clean,shots,nation) AS ({raw})
        SELECT * FROM results ORDER BY {order} {dir} NULLS LAST,place,grade DESC,league,
            username COLLATE NOCASE,slug LIMIT ?4 OFFSET ?5");
    let mut stmt=c.prepare(&sql)?;
    let season=scouting_season::current(c);
    let lg=if league=="ALL"{""}else{league};
    let mut records=stmt.query(params![season,category,lg,PAGE+1,page*PAGE])?;
    let mut result=Vec::new();
    while let Some(r)=records.next()? {
        let nat:String=r.get(15)?;
        let (flag,has_flag)=media.lock().unwrap().flag_image(&nat);
        let slug:String=r.get(0)?;
        let league_name=db::league_meta(&slug).0;
        let mut values=Vec::<SharedString>::new();
        for field in columns{
            let value:Option<i32>=r.get(key(field).1)?;
            values.push(value.map(|n|n.to_string()).unwrap_or_default().into());
        }
        let grade=r.get::<_,Option<f64>>(7)?.filter(|x|*x>0. && *x<=10.);
        result.push(PlayerRowItem{
            rank:r.get(6)?,username:r.get::<_,String>(2)?.into(),nat:nat.into(),flag,has_flag,
            club:r.get::<_,String>(3)?.into(),league:if league_name=="VPG"{slug.as_str()}else{league_name}.into(),
            league_code:slug.into(),apps:r.get::<_,i32>(5)?.to_string().into(),extra:ModelRc::new(VecModel::from(values)),
            avg:grade.map(|n|format!("{n:.2}")).unwrap_or_default().into(),..Default::default()
        });
    }
    Ok(result)
}

pub fn refresh(u:&AppWindow,path:&Path,media:&Arc<Mutex<MediaCache>>,rt:&Arc<tokio::runtime::Runtime>,step:i32){
    let mode=u.get_rankings_mode();
    let league=u.get_rank_league();
    let pos=u.get_rank_pos();
    let cat=(u.get_rank_category() as usize).min(BOARDS.len()-1);
    let sort=u.get_rank_sort_col();
    let asc=u.get_rank_sort_asc();
    let sig=format!("{mode}|{league}|{pos}|{cat}|{sort}|{asc}");
    let mut page=if u.get_rank_signature()==sig.as_str(){(u.get_rank_page()+step).max(0) as usize}else{0};
    let fields=if mode==0{&["Goals","Assists"][..]}else{BOARDS[cat].1};
    u.set_rank_fields(labels(fields));
    u.set_rank_show_avg(mode==0 || !matches!(BOARDS[cat].0,"top_scorer"|"top_assist"));
    let fetch=|n:usize|{
        if mode==0 {
            let cards=db::search_page(path,"",&pos,&league,&sort,asc,&Default::default(),PAGE+1,n*PAGE);
            let lock=media.lock().unwrap();
            cards.iter().enumerate().map(|(i,p)|to_player_row(n*PAGE+i+1,p,&lock)).collect()
        }else{
            db::open_conn(path).and_then(|c|official(&c,media,&league,cat,&sort,asc,n)).unwrap_or_else(|e|{
                eprintln!("Rankings failed: {e}"); Vec::new()
            })
        }
    };
    let mut rows=fetch(page);
    if page>0 && rows.is_empty(){page=0;rows=fetch(0);}
    u.set_rank_signature(sig.into());
    u.set_rank_page(page as i32);
    u.set_rank_next(rows.len()>PAGE);
    rows.truncate(PAGE);
    let nats=rows.iter().map(|r|r.nat.to_string()).collect();
    u.set_ranking_rows(ModelRc::new(VecModel::from(rows)));
    if !cfg!(test){crate::queue_flags_download(rt,path,media,u.as_weak(),nats,Vec::new());}
}

pub fn install(u:&AppWindow,path:&Path,media:&Arc<Mutex<MediaCache>>,rt:&Arc<tokio::runtime::Runtime>){
    let (weak,path,media,rt)=(u.as_weak(),path.to_owned(),media.clone(),rt.clone());
    u.set_rank_categories(labels(&BOARDS.iter().map(|r|scouting_season::board_label(r.0)).collect::<Vec<_>>()));
    let step=move|n|if let Some(u)=weak.upgrade(){refresh(&u,&path,&media,&rt,n);};
    let reload=step.clone();
    u.on_refresh_rankings(move||reload(0));
    u.on_page_rankings(move|n|step(n.signum()));
    let weak=u.as_weak();
    u.on_sort_rankings(move|key|if let Some(u)=weak.upgrade(){
        let ascending=if u.get_rank_sort_col()==key{!u.get_rank_sort_asc()}
            else{matches!(key.as_str(),"rank"|"username"|"club"|"pos"|"league")};
        u.set_rank_sort_col(key);u.set_rank_sort_asc(ascending);u.invoke_refresh_rankings();
    });
}
