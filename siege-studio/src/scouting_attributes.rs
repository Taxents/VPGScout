//! Relative 11v11 attributes. The value describes the named observation,
//! never an input attribute, a success rate without attempts or a VOD verdict.
use crate::scouting_season::{Book, Season};
use crate::scouting_stats::{Ledger, RoleLine};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap,HashMap};

#[derive(Debug,Clone,Default,Serialize,Deserialize)]
#[serde(default)]
pub struct Attribute {
    pub key:String,
    pub label:String,
    pub grade:i32,
    #[serde(default)]
    pub percentile:f64,
    pub sample:i32,
    pub peers:usize,
    pub source:String,
    pub detail:String,
}

#[derive(Default, Debug, Clone)]
pub struct Profile {
    pub style:String,
    pub level:String,
    pub attributes:Vec<Attribute>,
    pub pros:Vec<String>,
    pub cons:Vec<String>,
}

#[derive(Debug,Copy,Clone,PartialEq,Eq,Ord,PartialOrd)]
enum Kind {Passes, Assists, Shots, Goals, Finishing, Tackles, Saves, Stopping, Clean, Steady, SeasonOutput}
use Kind::*;

#[derive(Clone,Debug)]
struct Observation {
    kind:Kind, value:f64, sample:i32, source:&'static str, detail:String,
}

impl Kind {
    fn info(self,role:&str)->(&'static str,&'static str,&'static str,&'static str,&'static str) {
        match self {
            Passes=>match role {
                "GK"=>("passes","Outlet involvement","Often involved in the first pass out","Plays fewer passes out than other keepers","Active distributor"),
                "CB"|"FB"|"WB"=>("passes","Build-up involvement","Frequently involved in passing out from the back","Less involved in build-up than others in this role","Build-up defender"),
                "CDM"=>("passes","Pivot involvement","Sees plenty of the ball in the pivot","Plays fewer passes than other pivots","Passing pivot"),
                "ST"|"FW"=>("passes","Link-up volume","Links play often for a forward","Has little passing involvement for a forward","Link forward"),
                _=>("passes","Passing involvement","Regularly involved in the passing game","Plays fewer passes than others in this role","Passing outlet"),
            },
            Assists=>("assists","Final pass","Regularly sets up goals","Rarely sets up goals","Provider"),
            Shots=>("shots","Shot involvement","Gets shots away often for this role","Gets few shots away for this role","Frequent shooter"),
            Goals=>("goals","Goal threat","Scores regularly compared with others in this role","Scores less often than others in this role","Goal threat"),
            Finishing=>("conversion","Shot conversion","Converts a high share of shots into goals","Converts a low share of shots into goals","Efficient finisher"),
            Tackles=>("tackles","Tackle activity","Makes tackles frequently for this role","Makes fewer tackles than others in this role","Active tackler"),
            Saves=>("saves","Save volume","Makes a high number of saves per match","Records fewer saves per match than other keepers","Busy keeper"),
            Clean=>("clean","Team clean sheets","Often part of a side that keeps a clean sheet","Fewer team clean sheets in this role","Clean sheets"),
            Steady=>("steady","Rating consistency","Consistent match ratings","Inconsistent match ratings","Consistent performer"),
            Stopping=>("stopping","Shot stopping","Saves a high share of shots on target","Concedes a high share of shots on target","Shot stopper"),
            SeasonOutput=>("output","Season goal involvement","Produces goals or assists regularly across the season","Limited goal involvement across the season","Goal contributor"),
        }
    }

    fn set(role:&str)->&'static [Kind]{
        match role{
            "GK"=>&[Stopping,Saves,Passes,Clean,Steady],
            "CB"=>&[Tackles,Passes,Clean,Steady,Goals,Assists],
            "FB"|"WB"=>&[Passes,Assists,Tackles,Clean,Steady,SeasonOutput],
            "CDM"=>&[Passes,Tackles,Assists,Clean,Steady,SeasonOutput],
            "CM"|"CAM"|"WM"|"W"=>&[Passes,Assists,Goals,Shots,Finishing,Tackles,Steady,SeasonOutput],
            "ST"|"FW"=>&[Goals,Finishing,Shots,Passes,Assists,Tackles,Steady,SeasonOutput],
            _=>&[],
        }
    }
}

fn category(role:&str)->Option<&'static str>{
    match role {
        "GK"=>Some("top_gk"),"CB"=>Some("top_cb"),"FB"=>Some("top_fb"),
        "CDM"=>Some("top_cdm"),"CAM"=>Some("top_cam"),"WM"|"W"=>Some("top_wingers"),
        "ST"=>Some("top_strikers"),_=>None,
    }
}

fn observed(line:Option<&RoleLine>,season:&Season,role:&str,all:bool)->Vec<Observation>{
    let mut out=Vec::new();
    let mut board_rows=Vec::new();
    // A public board is a fallback for players without a detailed sample.
    // Overlapping CAM/CDM tables are not separate role appearances.
    let isolated=season.primary()==role && season.roles.keys().all(|r|r==role);
    if isolated && !season.leagues.is_empty(){
        for lg in &season.leagues {
            let Some(name)=category(role) else{break;};
            let mut candidates=lg.ranks.iter().filter(|v|v.category==name);
            let Some(row)=candidates.next() else{continue;};
            if candidates.next().is_some() || row.games<1 || lg.apps>0 && row.games>lg.apps {continue;}
            if lg.ranks.iter().any(|other| other.category!=name && category_conflict(name,&other.category)
                                      && other.games==row.games && other.rating==row.rating) {continue;}
            board_rows.push(row);
        }
    }
    let board_n=board_rows.iter().map(|r|r.games).sum::<i32>();
    for &kind in Kind::set(role){
        if kind==SeasonOutput {
            if all && season.official && season.apps>=5 && season.primary()==role
                && (season.listed==0 || season.roles.get(role).copied().unwrap_or(0)*4>=3*season.listed) {
                if let (Some(g),Some(a))=(season.goals,season.assists) {
                    out.push(Observation{kind,value:f64::from(g+a)/f64::from(season.apps),
                        sample:season.apps,source:"Season totals",detail:format!("{} goals and {} assists in {} league appearances",g,a,season.apps)});
                }
            }
            continue;
        }
        if kind==Stopping {
            if let Some(r)=line.filter(|r|r.faced>=16 && r.keeper_games>=5) {
                out.push(Observation{kind,value:f64::from(r.paired_saves)/f64::from(r.faced),
                    sample:r.faced,source:"Match reports",detail:format!("{} saves from {} on target in {} matches",
                        r.paired_saves,r.faced,r.keeper_games)});
            }
            continue;
        }
        if kind==Steady {
            if let Some(r)=line.filter(|r|r.apps>=6 && r.consistency>0){
                out.push(Observation{kind,value:f64::from(r.consistency),sample:r.apps,
                    source:"Match reports",detail:format!("Variation across {} match ratings",r.apps)});
            }
            continue;
        }
        if kind==Finishing{
            let (mut goals,mut shots,mut games)=line.map_or((0,0,0),|r|(r.paired_goals,r.paired_shots,r.shot_games));
            let mut source="Match reports";
            if board_n>games {
                let collect=||->Option<(i32,i32)> {
                    let mut g=0;let mut s=0;
                    for row in &board_rows {
                        if row.goals?>row.shots? {return None;}
                        g+=row.goals?;s+=row.shots?;
                    }
                    Some((g,s))
                };
                if let Some((g,s))=collect(){goals=g;shots=s;games=board_n;source="Role leaderboard";}
            }
            if shots>=8 && games>=4 && goals<=shots {
                out.push(Observation{kind,value:f64::from(goals)/f64::from(shots),sample:shots,source,
                    detail:format!("{goals} goals from {shots} shots in {games} reports")});
            }
            continue;
        }
        let (field,label) = match kind {
            Passes=>(0,"passes"), Tackles=>(1,"tackles"), Shots=>(2,"shots"),
            Goals=>(3,"goals"), Assists=>(4,"assists"), Saves=>(5,"saves"), Clean=>(6,"clean sheets"),
            _=>unreachable!(),
        };
        let (mut total,mut n)=line.map_or((0,0),|r|(r.totals[field],r.valid[field]));
        let mut source="Match reports";
        let board_total:Option<i32>=board_rows.iter().map(|row|{
            match kind {
                Passes=>row.passes,Tackles=>row.tackles,Shots=>row.shots,
                Goals=>row.goals,Assists=>row.assists,Saves=>row.saves,Clean=>row.clean,_=>None,
            }
        }).sum();
        if let Some(value)=board_total.filter(|_|board_n>n && board_n>=4){
            // A completely empty leaderboard line has no action evidence.
            if board_rows.iter().all(|r|r.rating.is_some() && [r.passes,r.tackles,r.shots,r.goals,
                     r.assists,r.saves,r.clean].into_iter().flatten().any(|v|v>0)) {
                total=value;n=board_n;source="Role leaderboard";
            }
        }
        if n>=4 && (kind!=Clean || total<=n) {
            out.push(Observation{kind,value:f64::from(total)/f64::from(n),sample:n,source,
                detail:format!("{total} {label} in {n} reports")});
        }
    }
    out
}

fn category_conflict(a:&str,b:&str)->bool{
    matches!((a,b),("top_cam","top_cdm")|("top_cdm","top_cam"))
}

#[derive(Default)]
pub struct Model {
    peers:BTreeMap<(String,Kind),Vec<f64>>,
}

impl Model {
    pub fn fit(ledger:&Ledger,book:&Book)->Self {
        Self::fit_rows(&ledger.ids,&ledger.profiles,&book.seasons)
    }
    pub fn fit_rows(ids:&HashMap<String,i64>,profiles:&HashMap<i64,Vec<RoleLine>>,seasons:&HashMap<String,Season>)->Self {
        let mut model=Self::default();
        for (name,season) in seasons {
            let lines=ids.get(name).and_then(|id|profiles.get(id));
            let roles:Vec<_>=if let Some(lines)=lines {
                lines.iter().map(|line|(line.role.as_str(),Some(line))).collect()
            }else{vec![(season.primary(),None)]};
            for (role,line) in roles {
                for o in observed(line,season,role,true) {
                    model.peers.entry((role.to_owned(),o.kind)).or_default().push(o.value);
                }
            }
        }
        for list in model.peers.values_mut(){list.sort_by(f64::total_cmp);}
        model
    }

    pub fn profile(&self, role:&str, line:Option<&RoleLine>,season:&Season,all:bool)->Profile{
        let mut output=Profile::default();
        let mut findings=Vec::new();
        for obs in observed(line,season,role,all) {
            let fallback_role = match role { "FW" => "ST", "W" => "WM", "WB" => "FB", _ => "" };
            let values = self.peers.get(&(role.to_owned(), obs.kind))
                .filter(|v| v.len() >= 16)
                .or_else(|| if !fallback_role.is_empty() { self.peers.get(&(fallback_role.to_owned(), obs.kind)) } else { None });
            let Some(values) = values else {continue;};
            let Some((ranked_grade,percentile,n))=rank(values,obs.value,obs.sample) else{continue;};
            // Consistency is already a calibrated 1-20 score; do not crush it via double-ranking.
            let grade = if obs.kind == Steady {
                obs.value.round().clamp(1., 20.) as i32
            } else {
                ranked_grade
            };
            let (key,label,pro,con,style)=obs.kind.info(role);
            output.attributes.push(Attribute{key:key.into(),label:label.into(),grade,
                percentile:(percentile*100.0).round(),sample:obs.sample,
                peers:n,source:obs.source.into(),detail:obs.detail});
            // Workload and team outcomes alone cannot be individual strengths or faults.
            if matches!(obs.kind,Clean|Saves|SeasonOutput) || obs.sample<5 {continue;}
            if matches!(obs.kind,Goals|Assists|Shots) && matches!(role,"CB"|"GK"|"CDM") && percentile<0.5 {continue;}
            if obs.kind==Steady && grade>=13 && line.is_some_and(|l|l.avg<l.peer_grade) {continue;}
            // Require an actual difference. Ties at zero are common among defenders.
            if grade>=13 && percentile>=0.68 && obs.value>0. {
                findings.push((grade,obs.kind,pro,style,true));
            }else if grade<=8 && percentile<=0.32 {
                findings.push((grade,obs.kind,con,style,false));
            }
        }
        findings.sort_by_key(|(n,k,..)|(std::cmp::Reverse((2*n-21i32).abs()),*k));
        // Goal production is more informative than attempt volume in a short list.
        // Preserve the second finding only when its direction differs.
        let scored=|positive|findings.iter().any(|(_,kind,_,_,good)|*kind==Goals && *good==positive);
        let goal_signal=[scored(false),scored(true)];
        for (_,kind,text,style,positive) in findings {
            let target=if positive {&mut output.pros} else {&mut output.cons};
            if target.len()>=3 {continue;}
            if kind==Shots && goal_signal[positive as usize] {continue;}
            let valid_archetype = match role {
                "CB" => !matches!(kind, Goals | Assists | Shots | Finishing | SeasonOutput),
                "GK" => matches!(kind, Stopping | Saves | Passes | Steady),
                "CDM" => !matches!(kind, Goals | Shots | Finishing | SeasonOutput),
                _ => true,
            };
            if positive && output.style.is_empty() && valid_archetype {output.style=style.to_owned();}
            target.push(text.to_string());
        }
        if output.style.is_empty() {
            output.style=match role {
                "GK"=>"Goalkeeper","CB"=>"Centre back","FB"=>"Full back","WB"=>"Wing back",
                "CDM"=>"Holding midfielder","CM"=>"Central midfielder","CAM"=>"Attacking midfielder",
                "WM"=>"Wide midfielder","W"=>"Winger","FW"=>"Second striker","ST"=>"Striker",_=>""
            }.to_string();
        }
        output.level=match line.map_or(0,|r|r.apps) {
            0 if season.apps>0=>"Season record",0=>"Archive",1..=3=>"Small sample",4..=11=>"Emerging",_=>"Established",
        }.into();
        output
    }
}

// Midrank among other players with the same role. Six observations at the
// middle of the scale moderate extremes. All ties and sparse cohorts abstain.
fn rank(sorted:&[f64],value:f64,sample:i32)->Option<(i32,f64,usize)>{
    if sample<4 || sorted.len()<16 || sorted.first()==sorted.last() || !value.is_finite() {return None;}
    let lower=sorted.partition_point(|x|*x<value);
    let upper=sorted.partition_point(|x|*x<=value);
    let own=usize::from(upper>lower);
    let n=sorted.len()-own;
    let pct=(lower as f64 + (upper-lower-own) as f64 * 0.5)/n as f64;
    let adjusted=0.5+(pct-0.5)*f64::from(sample)/(f64::from(sample)+6.);
    Some(((1.+19.*adjusted).round().clamp(1.,20.) as i32,pct,n))
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn scouting_attributes_keep_ties_and_small_samples_honest(){
        let mut values=vec![0.;18];values.extend([1.,2.,3.]);
        assert_eq!(rank(&values,0.,30).unwrap().2,20);
        assert!(rank(&values,0.,30).unwrap().0>=9);
        assert!(rank(&values,3.,30).unwrap().0>rank(&values,3.,4).unwrap().0);
        assert_eq!(rank(&values,0.,2),None);
        assert_eq!(rank(&[1.;25],1.,40),None);
        assert_eq!(rank(&[0.,1.],0.,30),None);
    }
    #[test]
    fn scouting_attributes_require_paired_conversion_attempts(){
        let l=RoleLine{paired_goals:2,paired_shots:7,shot_games:8,..Default::default()};
        let has=|r:&RoleLine|observed(Some(r),&Season::default(),"ST",false).iter().any(|o|o.kind==Finishing);
        assert!(!has(&l));
        assert!(has(&RoleLine{paired_shots:10,..l}));
    }
}
