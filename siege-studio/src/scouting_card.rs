//! Desktop projection of the same role attributes and league records used by search.
use crate::db::PlayerSummary;
use crate::scouting_season::board_label;
use crate::{AppWindow,ScoutValue,TraitValue};
use slint::{ModelRc,VecModel};

fn value(label:&str, v: impl Into<String>) -> ScoutValue {
    ScoutValue {label:label.into(),value:v.into().into(),note:Default::default()}
}

fn count(n:Option<i32>)->String{
    n.map(|v|v.to_string()).unwrap_or_else(||"".to_string())
}

fn appearances(season:&crate::scouting_season::Season)->ScoutValue {
    let mut metric=value("Appearances",season.appearance_label());
    // League tables can exceed the lineups available to us. Leave the gap
    // explicit rather than assigning extra appearances to a player's main role.
    let unassigned=season.apps-season.roles.values().sum::<i32>();
    let suffix=if season.minimum{"+"}else{""};
    if unassigned>0 {
        metric.note=format!("{unassigned}{suffix} without role").into();
    }
    metric
}

pub fn notes(video:Option<&[String]>,vpg:&[String])->ModelRc<slint::SharedString>{
    let mut notes=Vec::new();
    let mut seen=std::collections::BTreeSet::new();
    for items in [video.unwrap_or_default(),vpg] {
        for note in items.iter().map(|s|s.trim()).filter(|s|!s.is_empty()) {
            let clean = note
                .strip_prefix("VPG · ").or_else(|| note.strip_prefix("VPG - "))
                .or_else(|| note.strip_prefix("Video · ")).or_else(|| note.strip_prefix("Video - "))
                .unwrap_or(note).trim();
            if !clean.is_empty() && seen.insert(clean.to_lowercase()){
                notes.push(clean.into());
            }
            if notes.len()==5 {break;}
        }
        if notes.len()==5{break;}
    }
    ModelRc::new(VecModel::from(notes))
}

fn stat_item(label: &str, v: impl Into<String>, note: impl Into<String>) -> ScoutValue {
    ScoutValue { label: label.into(), value: v.into().into(), note: note.into().into() }
}

fn delta_note(val: f64, peer: f64, role: &str) -> String {
    if peer <= 0.0 { return String::new(); }
    let d = val - peer;
    if d >= 0.0 { format!("+{d:.2} vs {role} avg") } else { format!("{d:.2} vs {role} avg") }
}

/// Combine all roles in the current season when `All roles` is selected (`role_filter` is empty).
fn effective_role_line(
    s: &PlayerSummary,
    _career: &[crate::db::SeasonCareerRow],
) -> Option<(String, crate::scouting_stats::RoleLine)> {
    let specific_role = !s.stats.role_filter.is_empty() && !s.stats.role_filter.eq_ignore_ascii_case("ALL");
    let mut base = if specific_role {
        s.stats.roles.iter().find(|r| r.role == s.stats.role_filter).cloned()?
    } else if s.stats.roles.is_empty() {
        return None;
    } else {
        let mut agg = crate::scouting_stats::RoleLine {
            role: s.primary_pos.clone(),
            group: s.primary_pos.clone(),
            consistency: s.consistency_20,
            ..Default::default()
        };
        let mut avg_num = 0.0;
        let mut peer_grade_num = 0.0;
        let mut peer_p_num = 0.0;
        let mut peer_t_num = 0.0;
        let mut peer_sh_num = 0.0;
        let mut peer_g_num = 0.0;
        let mut peer_a_num = 0.0;
        let mut peer_sv_num = 0.0;
        for r in &s.stats.roles {
            agg.apps += r.apps;
            agg.matches += r.matches;
            agg.populated += r.populated;
            agg.paired_goals += r.paired_goals;
            agg.paired_shots += r.paired_shots;
            agg.shot_games += r.shot_games;
            agg.paired_saves += r.paired_saves;
            agg.faced += r.faced;
            agg.keeper_games += r.keeper_games;
            agg.cards += r.cards;
            agg.sides[0] += r.sides[0];
            agg.sides[1] += r.sides[1];
            for i in 0..7 {
                agg.totals[i] += r.totals[i];
                agg.valid[i] += r.valid[i];
            }
            let a = f64::from(r.apps.max(0));
            avg_num += r.avg * a;
            peer_grade_num += r.peer_grade * a;
            peer_p_num += r.peer_passes * f64::from(r.valid[0].max(0));
            peer_t_num += r.peer_tackles * f64::from(r.valid[1].max(0));
            peer_sh_num += r.peer_shots * f64::from(r.valid[2].max(0));
            peer_g_num += r.peer_goals * f64::from(r.valid[3].max(0));
            peer_a_num += r.peer_assists * f64::from(r.valid[4].max(0));
            peer_sv_num += r.peer_saves * f64::from(r.valid[5].max(0));
        }
        if agg.apps > 0 {
            agg.avg = avg_num / f64::from(agg.apps);
            agg.peer_grade = peer_grade_num / f64::from(agg.apps);
        }
        if agg.valid[0] > 0 { agg.peer_passes = peer_p_num / f64::from(agg.valid[0]); }
        if agg.valid[1] > 0 { agg.peer_tackles = peer_t_num / f64::from(agg.valid[1]); }
        if agg.valid[2] > 0 { agg.peer_shots = peer_sh_num / f64::from(agg.valid[2]); }
        if agg.valid[3] > 0 { agg.peer_goals = peer_g_num / f64::from(agg.valid[3]); }
        if agg.valid[4] > 0 { agg.peer_assists = peer_a_num / f64::from(agg.valid[4]); }
        if agg.valid[5] > 0 { agg.peer_saves = peer_sv_num / f64::from(agg.valid[5]); }
        agg
    };

    if base.valid[0] > 0 { base.passes = f64::from(base.totals[0]) / f64::from(base.valid[0]); }
    if base.valid[1] > 0 { base.tackles = f64::from(base.totals[1]) / f64::from(base.valid[1]); }
    if base.valid[2] > 0 { base.shots = f64::from(base.totals[2]) / f64::from(base.valid[2]); }
    if base.valid[3] > 0 { base.goals = f64::from(base.totals[3]) / f64::from(base.valid[3]); }
    if base.valid[4] > 0 { base.assists = f64::from(base.totals[4]) / f64::from(base.valid[4]); }
    if base.valid[5] > 0 { base.saves = f64::from(base.totals[5]) / f64::from(base.valid[5]); }
    if base.valid[6] > 0 { base.clean = f64::from(base.totals[6]) / f64::from(base.valid[6]); }

    let label = if specific_role { s.stats.role_filter.clone() } else { s.primary_pos.clone() };
    Some((label, base))
}

/// Build position-tailored per-game & consistency match performance metrics.
pub fn vpg_deep_stats(
    s: &PlayerSummary,
    recent: &[crate::db::RecentMatchRow],
    career: &[crate::db::SeasonCareerRow],
) -> Vec<ScoutValue> {
    let eff = effective_role_line(s, career);
    let role = eff.as_ref().map(|(r, _)| r.as_str()).unwrap_or(s.primary_pos.as_str());
    let line = eff.as_ref().map(|(_, l)| l);
    let mut out = Vec::new();
    if let Some(r) = line {
        let push_rating = |out: &mut Vec<ScoutValue>| {
            if r.apps > 0 {
                out.push(stat_item("Role avg rating", format!("{:.2}", r.avg),
                    if r.peer_grade > 0.0 { delta_note(r.avg, r.peer_grade, role) } else { format!("{} reports", r.apps) }));
            }
        };
        let push_goals = |out: &mut Vec<ScoutValue>| {
            if r.valid[3] > 0 {
                out.push(stat_item("Goals / game", format!("{:.2}", r.goals),
                    format!("{} total · {}", r.totals[3], delta_note(r.goals, r.peer_goals, role))));
            }
        };
        let push_assists = |out: &mut Vec<ScoutValue>| {
            if r.valid[4] > 0 {
                out.push(stat_item("Assists / game", format!("{:.2}", r.assists),
                    format!("{} total · {}", r.totals[4], delta_note(r.assists, r.peer_assists, role))));
            }
        };
        let push_ga = |out: &mut Vec<ScoutValue>| {
            if r.valid[3] > 0 && r.valid[4] > 0 {
                out.push(stat_item("G + A / game", format!("{:.2}", r.goals + r.assists),
                    format!("{} G · {} A", r.totals[3], r.totals[4])));
            }
        };
        let push_shots = |out: &mut Vec<ScoutValue>| {
            if r.valid[2] > 0 {
                out.push(stat_item("Shots / game", format!("{:.2}", r.shots),
                    format!("{} total · {}", r.totals[2], delta_note(r.shots, r.peer_shots, role))));
            }
        };
        let push_conv = |out: &mut Vec<ScoutValue>| {
            if r.paired_shots > 0 {
                out.push(stat_item("Shot conversion", format!("{:.1}%", 100.0 * f64::from(r.paired_goals) / f64::from(r.paired_shots)),
                    format!("{} / {} shots", r.paired_goals, r.paired_shots)));
            }
        };
        let push_passes = |out: &mut Vec<ScoutValue>| {
            if r.valid[0] > 0 {
                out.push(stat_item("Passes / game", format!("{:.1}", r.passes),
                    format!("{} total · {}", r.totals[0], delta_note(r.passes, r.peer_passes, role))));
            }
        };
        let push_tackles = |out: &mut Vec<ScoutValue>| {
            if r.valid[1] > 0 {
                out.push(stat_item("Tackles / game", format!("{:.2}", r.tackles),
                    format!("{} total · {}", r.totals[1], delta_note(r.tackles, r.peer_tackles, role))));
            }
        };
        let push_clean = |out: &mut Vec<ScoutValue>| {
            if r.valid[6] > 0 {
                out.push(stat_item("Clean sheets", format!("{:.0}%", 100.0 * r.clean),
                    format!("{} / {} matches", r.totals[6], r.valid[6])));
            }
        };

        push_rating(&mut out);
        match role {
            "GK" => {
                if r.faced > 0 {
                    out.push(stat_item("Save %", format!("{:.1}%", 100.0 * f64::from(r.paired_saves) / f64::from(r.faced)),
                        format!("{} / {} faced", r.paired_saves, r.faced)));
                }
                if r.valid[5] > 0 {
                    out.push(stat_item("Saves / game", format!("{:.2}", r.saves), format!("{} total", r.totals[5])));
                }
                push_clean(&mut out);
                push_passes(&mut out);
            }
            "CB" => {
                push_clean(&mut out);
                push_tackles(&mut out);
                push_passes(&mut out);
                if r.totals[3] > 0 { push_goals(&mut out); }
            }
            "FB" | "WB" => {
                push_passes(&mut out);
                push_tackles(&mut out);
                push_assists(&mut out);
                push_clean(&mut out);
            }
            "CDM" => {
                push_passes(&mut out);
                push_tackles(&mut out);
                push_clean(&mut out);
                push_assists(&mut out);
            }
            "WM" | "W" => {
                push_ga(&mut out);
                push_assists(&mut out);
                push_goals(&mut out);
                push_passes(&mut out);
                push_shots(&mut out);
            }
            "ST" | "FW" => {
                push_goals(&mut out);
                push_conv(&mut out);
                push_shots(&mut out);
                push_assists(&mut out);
                push_ga(&mut out);
                push_passes(&mut out);
            }
            _ => {
                // CM / CAM / other midfield
                push_passes(&mut out);
                push_assists(&mut out);
                push_goals(&mut out);
                push_ga(&mut out);
                push_shots(&mut out);
                push_tackles(&mut out);
            }
        }
        if r.consistency > 0 {
            out.push(stat_item("Consistency", format!("{}/20", r.consistency), format!("{} rated games", r.apps)));
        }
        if r.sides[0] + r.sides[1] > 0 {
            out.push(stat_item("Side split", format!("{}L / {}R", r.sides[0], r.sides[1]), "Recorded flank"));
        }
        if r.cards > 0 {
            out.push(stat_item("Cards", r.cards.to_string(), "Disciplinary"));
        }
    }
    if !recent.is_empty() {
        let mut w = 0; let mut d = 0; let mut l = 0;
        let mut hi = 0.0_f64; let mut lo = 10.0_f64; let mut elite = 0;
        for m in recent {
            match m.result.as_str() { "W" => w += 1, "D" => d += 1, "L" => l += 1, _ => {} }
            if m.match_rating > hi { hi = m.match_rating; }
            if m.match_rating > 0.0 && m.match_rating < lo { lo = m.match_rating; }
            if m.match_rating >= 8.0 { elite += 1; }
        }
        if w + d + l > 0 {
            out.push(stat_item("Recent W-D-L", format!("{w}-{d}-{l}"), format!("Last {} matches", w + d + l)));
        }
        if hi > 0.0 && lo <= hi {
            out.push(stat_item("Grade range", format!("{lo:.1} – {hi:.1}"),
                format!("{:.0}% ≥ 8.0 ({elite}/{})", 100.0 * elite as f64 / recent.len() as f64, recent.len())));
        }
    }
    out
}

/// Build an in-depth, position-tailored playstyle profile from real role stats and video telemetry.
pub fn playstyle_traits(
    s: &PlayerSummary,
    observed: Option<&crate::scouting_videos::Profile>,
) -> Vec<ScoutValue> {
    let role = s.primary_pos.as_str();
    let line = s.stats.roles.iter().find(|r| r.role == role);
    let mut traits = Vec::new();
    let mut add = |label: &str, value: String, note: String| {
        if traits.len() < 6 {
            traits.push(stat_item(label, value, note));
        }
    };

    if !s.playstyle_tag.is_empty() {
        let note = line.map(|r| format!("{role} · {} reports", r.apps)).unwrap_or_else(|| role.to_string());
        add("Role archetype", s.playstyle_tag.clone(), note);
    }

    if let Some(r) = line {
        match role {
            "ST" | "FW" => {
                if r.paired_shots >= 6 {
                    let conv = 100.0 * f64::from(r.paired_goals) / f64::from(r.paired_shots);
                    let tag = if conv >= 32.0 { "Clinical finisher" } else if conv >= 20.0 { "Reliable finisher" } else { "Volume finisher" };
                    add("Finishing style", tag.into(), format!("{conv:.1}% ({}/{})", r.paired_goals, r.paired_shots));
                }
                if r.valid[0] >= 4 && r.peer_passes > 0.0 {
                    let tag = if r.passes >= r.peer_passes * 1.15 { "Link-up forward" }
                        else if r.passes <= r.peer_passes * 0.85 { "Penalty-box poacher" }
                        else { "Balanced forward" };
                    add("Involvement", tag.into(), format!("{:.1} passes/g ({})", r.passes, delta_note(r.passes, r.peer_passes, role)));
                }
                if r.valid[4] >= 4 && r.peer_assists > 0.0 && r.assists >= r.peer_assists * 1.25 {
                    add("Playmaking", "Creative striker".into(), format!("{:.2} assists/g", r.assists));
                }
            }
            "WM" | "W" => {
                if r.valid[3] >= 4 && r.valid[4] >= 4 {
                    let tag = if r.goals > r.assists * 1.25 { "Inside forward" }
                        else if r.assists > r.goals * 1.25 { "Touchline creator" }
                        else { "Dual-threat wide" };
                    add("Attacking bias", tag.into(), format!("{:.2} G/g · {:.2} A/g", r.goals, r.assists));
                }
            }
            "CM" | "CAM" => {
                if r.valid[0] >= 4 && r.peer_passes > 0.0 {
                    let tag = if r.passes >= r.peer_passes * 1.15 { "Tempo controller" }
                        else if r.valid[3] >= 4 && r.goals >= r.peer_goals * 1.25 { "Box-crashing mid" }
                        else if r.valid[1] >= 4 && r.tackles >= r.peer_tackles * 1.2 { "Box-to-box engine" }
                        else { "Balanced midfielder" };
                    add("Midfield profile", tag.into(), format!("{:.1} P/g · {:.2} T/g", r.passes, r.tackles));
                }
            }
            "CDM" => {
                if r.valid[0] >= 4 && r.valid[1] >= 4 {
                    let tag = if r.passes >= r.peer_passes * 1.15 && r.tackles >= r.peer_tackles * 1.1 { "Complete pivot" }
                        else if r.passes >= r.peer_passes * 1.15 { "Deep-lying playmaker" }
                        else if r.tackles >= r.peer_tackles * 1.15 { "Ball-winning anchor" }
                        else { "Holding pivot" };
                    add("Pivot style", tag.into(), format!("{:.1} P/g · {:.2} T/g", r.passes, r.tackles));
                }
            }
            "CB" => {
                if r.valid[0] >= 4 && r.valid[1] >= 4 {
                    let tag = if r.passes >= r.peer_passes * 1.15 { "Ball-playing CB" }
                        else if r.tackles >= r.peer_tackles * 1.2 { "Aggressive stopper" }
                        else { "Positional defender" };
                    add("Defending style", tag.into(), format!("{:.1} P/g · {:.2} T/g", r.passes, r.tackles));
                }
            }
            "FB" | "WB" => {
                if r.valid[4] >= 4 && r.valid[1] >= 4 {
                    let tag = if r.assists >= r.peer_assists * 1.25 { "Attacking wingback" }
                        else if r.tackles >= r.peer_tackles * 1.15 { "Defensive fullback" }
                        else { "Two-way fullback" };
                    add("Flank style", tag.into(), format!("{:.2} A/g · {:.2} T/g", r.assists, r.tackles));
                }
            }
            "GK" => {
                if r.faced >= 8 {
                    let pct = 100.0 * f64::from(r.paired_saves) / f64::from(r.faced);
                    let tag = if pct >= 76.0 { "Elite shot-stopper" } else if pct >= 68.0 { "Reliable keeper" } else { "Developing keeper" };
                    add("Keeping style", tag.into(), format!("{pct:.1}% save rate"));
                }
            }
            _ => {}
        }
        if r.sides[0] + r.sides[1] >= 3 {
            let (l, ri) = (r.sides[0], r.sides[1]);
            let pref = if l > ri * 2 { "Left-side specialist" } else if ri > l * 2 { "Right-side specialist" } else { "Two-sided" };
            add("Flank preference", pref.into(), format!("{l}L / {ri}R appearances"));
        }
    }

    if let Some(obs) = observed {
        let m = obs.source.len().max(1);
        let parse_count = |v: &str| v.split_whitespace().next().and_then(|s| s.parse::<usize>().ok()).unwrap_or(0);
        if let Some(st) = obs.stat_by_key("runs") {
            let n = parse_count(st.value.as_str());
            if n >= 8 && n / m >= 4 {
                add("Off-ball movement", "Channel runner".into(), format!("{n} runs in {m} matches"));
            }
        }
        if let Some(st) = obs.stat_by_key("progressive") {
            let n = parse_count(st.value.as_str());
            if n >= 6 && n / m >= 3 {
                add("Progression", "Vertical passer".into(), format!("{n} progressive passes"));
            }
        }
        if let Some(st) = obs.stat_by_key("pressure") {
            let n = parse_count(st.value.as_str());
            if n >= 6 {
                add("Press resistance", st.value.to_string(), "Passes under pressure".into());
            }
        }
        if let Some(st) = obs.stat_by_key("box") {
            let n = parse_count(st.value.as_str());
            if n >= 8 && n / m >= 3 {
                add("Box presence", format!("{n} touches"), format!("Across {m} matches"));
            }
        }
    }
    traits
}

/// Build an FM-style in-depth drill-down panel for any clicked 1-20 attribute or video stat.
pub fn drilldown(
    target: &str,
    s: &PlayerSummary,
    recent: &[crate::db::RecentMatchRow],
    career: &[crate::db::SeasonCareerRow],
    observed: Option<&crate::scouting_videos::Profile>,
) -> (String, String, Vec<ScoutValue>) {
    let eff = effective_role_line(s, career);
    let role = eff.as_ref().map(|(r, _)| r.as_str()).unwrap_or(s.primary_pos.as_str());
    let line = eff.as_ref().map(|(_, l)| l);
    let attr = s.stats.attributes.iter().find(|a| a.key == target || a.label.eq_ignore_ascii_case(target));
    let mut cards = Vec::new();
    let title = attr.map(|a| format!("{}  ({}/20)", a.label, a.grade)).unwrap_or_else(|| target.to_string());
    let subtitle = if let Some(a) = attr {
        format!("p{:.0} among {} {} peers · {}", a.percentile, a.peers, role, a.detail)
    } else if let Some(obs) = observed {
        format!("{} tracked match{}", obs.source.len(), if obs.source.len()==1{""}else{"es"})
    } else {
        format!("{role} breakdown")
    };

    let push_obs = |cards: &mut Vec<ScoutValue>, keys: &[&str]| {
        if let Some(obs) = observed {
            for &k in keys {
                if let Some(st) = obs.stat_by_key(k) {
                    cards.push(st);
                }
            }
        }
    };

    let mapped_key = match target.to_lowercase().as_str() {
        "goals / game" | "g + a / game" | "shots / game" | "shot conversion" => "goals",
        "assists / game" => "assists",
        "passes / game" => "passes",
        "tackles / game" => "tackles",
        "role avg rating" | "consistency" | "grade range" | "recent w-d-l" => "steady",
        "saves / game" | "save %" | "clean sheets" => "stopping",
        _ => target,
    };
    let key = attr.map(|a| a.key.as_str()).unwrap_or(mapped_key);
    match key {
        "goals" | "conversion" | "shots" | "output" => {
            if let Some(g) = s.stats.season.goals {
                cards.push(stat_item("Season goals", g.to_string(), format!("{} apps", s.stats.season.apps)));
            }
            if let Some(r) = line {
                if r.valid[3] > 0 {
                    cards.push(stat_item("Goals / game", format!("{:.2}", r.goals), delta_note(r.goals, r.peer_goals, role)));
                }
                if r.valid[2] > 0 {
                    cards.push(stat_item("Shots / game", format!("{:.2}", r.shots), delta_note(r.shots, r.peer_shots, role)));
                }
                if r.paired_shots > 0 {
                    cards.push(stat_item("Shot conversion",
                        format!("{:.1}%", 100.0 * f64::from(r.paired_goals) / f64::from(r.paired_shots)),
                        format!("{} goals / {} shots", r.paired_goals, r.paired_shots)));
                }
            }
            push_obs(&mut cards, &["shots", "goals", "conversion", "xg", "box", "runs", "takeon", "layoffs"]);
            let recent_g: i32 = recent.iter().filter_map(|m| m.goals).sum();
            let recent_n = recent.iter().filter(|m| m.goals.is_some()).count();
            if recent_n > 0 {
                cards.push(stat_item("Recent scoring", format!("{recent_g} goals"), format!("Last {recent_n} reports")));
            }
        }
        "assists" => {
            if let Some(a) = s.stats.season.assists {
                cards.push(stat_item("Season assists", a.to_string(), format!("{} apps", s.stats.season.apps)));
            }
            if let Some(r) = line {
                if r.valid[4] > 0 {
                    cards.push(stat_item("Assists / game", format!("{:.2}", r.assists), delta_note(r.assists, r.peer_assists, role)));
                }
                if r.valid[3] > 0 && r.valid[4] > 0 {
                    cards.push(stat_item("G + A / game", format!("{:.2}", r.goals + r.assists), format!("{} G · {} A", r.totals[3], r.totals[4])));
                }
            }
            push_obs(&mut cards, &["key", "xa", "cutbacks", "progressive", "lines", "passing", "receptions"]);
            let recent_a: i32 = recent.iter().filter_map(|m| m.assists).sum();
            let recent_n = recent.iter().filter(|m| m.assists.is_some()).count();
            if recent_n > 0 {
                cards.push(stat_item("Recent assists", format!("{recent_a} assists"), format!("Last {recent_n} reports")));
            }
        }
        "passes" => {
            if let Some(r) = line {
                if r.valid[0] > 0 {
                    cards.push(stat_item("Passes / game", format!("{:.1}", r.passes), delta_note(r.passes, r.peer_passes, role)));
                    cards.push(stat_item("Total passes", r.totals[0].to_string(), format!("{} reports", r.valid[0])));
                }
            }
            push_obs(&mut cards, &["touches", "passing", "pressure", "progressive", "lines", "carry", "receptions", "outlets", "xt", "xt_created", "xt_conceded"]);
        }
        "tackles" => {
            if let Some(r) = line {
                if r.valid[1] > 0 {
                    cards.push(stat_item("Tackles / game", format!("{:.2}", r.tackles), delta_note(r.tackles, r.peer_tackles, role)));
                    cards.push(stat_item("Total tackles", r.totals[1].to_string(), format!("{} reports", r.valid[1])));
                }
            }
            push_obs(&mut cards, &["balance", "won", "lost", "interceptions", "clearances", "duels", "wide", "tracked", "cover", "counters", "cutstop", "aerial"]);
        }
        "steady" => {
            if let Some(r) = line {
                cards.push(stat_item("Role avg rating", format!("{:.2}", r.avg), delta_note(r.avg, r.peer_grade, role)));
                if r.consistency > 0 {
                    cards.push(stat_item("Consistency", format!("{}/20", r.consistency), format!("{} rated games", r.apps)));
                }
                if r.prior_pct >= 0.1 {
                    cards.push(stat_item("Historical weight", format!("{:.0}%", r.prior_pct), "Previous seasons"));
                }
            }
            if !recent.is_empty() {
                let mut hi = 0.0_f64; let mut lo = 10.0_f64; let mut elite = 0; let mut sum = 0.0;
                for m in recent {
                    if m.match_rating > hi { hi = m.match_rating; }
                    if m.match_rating > 0.0 && m.match_rating < lo { lo = m.match_rating; }
                    if m.match_rating >= 8.0 { elite += 1; }
                    sum += m.match_rating;
                }
                cards.push(stat_item("Last 10 avg", format!("{:.2}", sum / recent.len() as f64), format!("Range {lo:.1}–{hi:.1}")));
                cards.push(stat_item("8.0+ match rate", format!("{:.0}%", 100.0 * elite as f64 / recent.len() as f64), format!("{elite} of {}", recent.len())));
            }
        }
        "stopping" | "saves" | "clean" => {
            if let Some(r) = line {
                if r.faced > 0 {
                    cards.push(stat_item("Save %", format!("{:.1}%", 100.0 * f64::from(r.paired_saves) / f64::from(r.faced)),
                        format!("{} / {} on target", r.paired_saves, r.faced)));
                }
                if r.valid[5] > 0 {
                    cards.push(stat_item("Saves / game", format!("{:.2}", r.saves), format!("{} total", r.totals[5])));
                }
                if r.valid[6] > 0 {
                    cards.push(stat_item("Clean sheets", format!("{:.0}%", 100.0 * r.clean), format!("{} / {}", r.totals[6], r.valid[6])));
                }
            }
            push_obs(&mut cards, &["save", "saves", "stops", "claims", "sweeps", "outlets"]);
        }
        _ => {
            // Clicked a video metric directly: show matching video stat + related cluster
            if let Some(obs) = observed {
                let all = obs.all_fields();
                if let Some(exact) = all.iter().find(|v| v.label.as_str().eq_ignore_ascii_case(target)) {
                    cards.push(exact.clone());
                }
                for item in all.into_iter().filter(|v| !v.label.as_str().eq_ignore_ascii_case(target)).take(7) {
                    cards.push(item);
                }
            }
        }
    }
    (title, subtitle, cards)
}

pub fn show(db:&std::path::Path,ui:&AppWindow,s:&PlayerSummary,leagues:&[crate::scouting_season::Competition],
            _career:&[crate::db::SeasonCareerRow],observed:Option<&crate::scouting_videos::Profile>){
    let mut labels:Vec<slint::SharedString>=vec!["All leagues".into()];
    let mut codes:Vec<slint::SharedString>=vec!["".into()];
    let mut rows=Vec::new();
    let mut selected=0;
    for (i,lg) in leagues.iter().enumerate(){
        let index=(i+1) as i32;
        if lg.slug==s.stats.league {selected=index;}
        let label=if lg.name.is_empty(){lg.slug.clone()}else{lg.name.clone()};
        labels.push(label.clone().into());
        codes.push(lg.slug.clone().into());
        let ranks=lg.ranks.iter().filter(|r|r.rank>0 && (r.rating.is_some() ||
            r.goals.unwrap_or(0)+r.assists.unwrap_or(0)>0))
            .map(|r|format!("{} #{}",board_label(&r.category),r.rank)).collect::<Vec<_>>().join("    ");
        rows.push(crate::LeagueBreakdown{name:label.into(),selection:index,
            apps:if lg.apps>0 {format!("{}{} apps",lg.apps,if lg.minimum {"+"}else{""})}else{"".to_string()}.into(),
            goals:lg.goals.map(|n|format!("{n} goals")).unwrap_or_default().into(),
            assists:lg.assists.map(|n|format!("{n} assists")).unwrap_or_default().into(),
            rating:lg.rating.map(|r|format!("{r:.2}")).unwrap_or_else(||"".into()).into(),rank:ranks.into()});
    }
    ui.set_d_league_codes(ModelRc::new(VecModel::from(codes)));
    ui.set_d_league_options(ModelRc::new(VecModel::from(labels)));
    ui.set_d_league_index(selected);
    ui.set_d_league_slug(s.stats.league.clone().into());
    ui.set_d_competitions(ModelRc::new(VecModel::from(rows)));
    let role=&s.primary_pos;
    let specific_role = !s.stats.role_filter.is_empty() && !s.stats.role_filter.eq_ignore_ascii_case("ALL");
    let season=&s.stats.season;
    let line=s.stats.roles.iter().find(|r|r.role==*role);
    let role_scoped = specific_role && line.is_some();
    let active=season.apps>0 || role_scoped;
    let title=if !active {String::new()} else if role_scoped {
        format!("Season {} · {role}",season.label.trim_start_matches('S'))
    } else {
        format!("Season {}",season.label.trim_start_matches('S'))
    };
    ui.set_d_season_label(title.into());
    let archive=s.confidence_tier=="Historical";
    let source=if role_scoped { format!("{role} totals") }
        else if archive && s.stats.basis=="archive"{"Archive · minimum".into()}
        else if archive && s.stats.basis=="mixed"{"Mixed · minimum".into()}
        else if season.minimum {"Minimum appearances".into()} else if season.official {"League totals".into()} else {"Linked appearances".into()};
    ui.set_d_season_source(source.into());
    let mut metrics = if let Some(row) = line.filter(|_| role_scoped) {
        let tot_apps = row.matches.max(row.apps);
        let mut apps_val = value("Appearances", tot_apps.to_string());
        if row.apps > 0 && row.apps != tot_apps {
            apps_val.note = format!("{} rated", row.apps).into();
        }
        vec![apps_val]
    } else {
        vec![appearances(season)]
    };
    if let Some(row)=line.filter(|_| role=="GK"){
        for (i,label) in [(5,"Saves / game"),(6,"Clean sheets")] {
            if row.valid[i]==0 {continue;}
            let amount=if i==5 {format!("{:.1}",row.saves)} else {format!("{:.0}%",100.*row.clean)};
            let mut metric=value(label,amount);
            metric.note=format!("{} GK reports",row.valid[i]).into();
            metrics.push(metric);
        }
        if observed.is_some_and(|p|!p.fields().is_empty()) && row.faced>0 {
            let mut metric=value("Save percentage",format!("{:.0}%",100.*f64::from(row.paired_saves)/f64::from(row.faced)));
            metric.note=format!("{} / {} on target",row.paired_saves,row.faced).into();
            metrics.push(metric);
        }
    } else if let Some(row) = line.filter(|_| role_scoped) {
        let g = row.totals[3];
        let a = row.totals[4];
        metrics.extend([
            value("Goals", g.to_string()),
            value("Assists", a.to_string()),
            value("G + A", (g + a).to_string()),
        ]);
    } else {
        let g = season.goals.unwrap_or(0);
        let a = season.assists.unwrap_or(0);
        metrics.extend([
            value("Goals", g.to_string()),
            value("Assists", a.to_string()),
            value("G + A", (g + a).to_string()),
        ]);
    }
    let mut grade = if let Some(row) = line.filter(|_| role_scoped) {
        value("Match rating", if row.apps > 0 { format!("{:.2}", row.avg) } else { String::new() })
    } else {
        let mut g = value("Match rating", season.rating.map(|x|format!("{x:.2}")).unwrap_or_default());
        if season.rated>0 && season.rated!=season.apps { g.note=format!("{} rated",season.rated).into(); }
        g
    };
    if role_scoped {
        if let Some(row) = line {
            if row.apps > 0 && row.apps != row.matches.max(row.apps) {
                grade.note = format!("{} rated", row.apps).into();
            }
        }
    }
    metrics.push(grade);
    ui.set_d_season_metrics(ModelRc::new(VecModel::from(metrics)));
    let best=season.leagues.iter().find(|lg|!lg.ranks.is_empty());
    let mut titles=Vec::new();
    if let Some(lg)=best{
        let pos_tag = |cat: &str| -> Option<&'static str> {
            match cat {
                "top_gk" => Some("GK"),
                "top_cb" => Some("CB"),
                "top_fb" => Some("FB"),
                "top_cdm" => Some("CDM"),
                "top_cam" => Some("CAM"),
                "top_wingers" => Some("WM"),
                "top_strikers" => Some("ST"),
                _ => None,
            }
        };
        let role_matches = |cat: &str| -> bool {
            match role.as_str() {
                "GK" => cat == "top_gk",
                "CB" => cat == "top_cb",
                "FB" | "WB" => cat == "top_fb",
                "CDM" => cat == "top_cdm",
                "CAM" => cat == "top_cam",
                "CM" => cat == "top_cdm" || cat == "top_cam",
                "WM" | "W" => cat == "top_wingers",
                "ST" | "FW" => cat == "top_strikers",
                _ => false,
            }
        };
        let pos_rank = lg.ranks.iter()
            .filter(|r| r.rank > 0 && r.rating.is_some() && role_matches(&r.category))
            .min_by_key(|r| r.rank)
            .or_else(|| lg.ranks.iter()
                .filter(|r| r.rank > 0 && r.rating.is_some() && pos_tag(&r.category).is_some())
                .min_by_key(|r| r.rank));
        if let Some(r) = pos_rank {
            if let Some(tag) = pos_tag(&r.category) {
                titles.push(format!("{tag} #{}", r.rank));
            }
        }
        for cat in ["highest_rated", "top_scorer", "top_assist"] {
            if let Some(r) = lg.ranks.iter().find(|r| {
                r.category == cat && r.rank > 0
                    && (r.rating.is_some() || r.goals.unwrap_or(0) + r.assists.unwrap_or(0) > 0)
            }) {
                titles.push(format!("{} #{}", board_label(&r.category), r.rank));
            }
        }
    }
    let league=best.map(|l|l.name.as_str()).unwrap_or_default();
    ui.set_d_rank_title(format!("{league}   League ranks").trim().into());
    ui.set_d_rank_line(titles.join("    ").into());
    ui.set_d_role_label(role.clone().into());
    ui.set_d_focus_role(role.clone().into());
    ui.set_d_attribute_detail("".into());
    let traits:Vec<_>=s.stats.attributes.iter().map(|a|TraitValue{
        key:a.key.clone().into(),
        label:a.label.clone().into(),value:a.grade,
        detail:format!("{}    {}    {} peers",a.source,a.detail,a.peers).into(),
    }).collect();
    let half=traits.len().div_ceil(2);
    ui.set_d_attributes_left(ModelRc::new(VecModel::from(traits[..half].to_vec())));
    ui.set_d_attributes_right(ModelRc::new(VecModel::from(traits[half..].to_vec())));
    let source=if let Some(row)=line {
        let prior=if row.prior_pct>=0.1{format!("    {:.0}% previous seasons in rating",row.prior_pct)}else{String::new()};
        format!("{} {} reports    {} lineups{prior}",row.apps,role,row.matches)
    }else{"League tables".to_string()};
    ui.set_d_attribute_source(source.into());
    let mut focus=observed.map(|o|o.fields()).unwrap_or_default();
    let measured=!focus.is_empty();
    let mut imported=0;
    if !archive && !measured && role!="GK" && !crate::worker_ipc::enabled(db) {
        if let Some(data)=s.stats.account.and_then(|id|crate::db::approved_actions(db,id,role,&s.stats.league)){
            if matches!(role.as_str(),"CB"|"FB"|"WB"|"WM"|"CDM"|"CM"){
                if let Some((won,lost))=data.possessions{
                    focus.push(value("Possessions won / lost",format!("{won} / {lost}")));
                }
            }
            if role=="CDM" {
                if let Some(n)=data.lines{focus.push(value("Line-breaking passes",n.to_string()));}
            }
            if matches!(role.as_str(),"ST"|"W"|"WB"|"WM"){
                if let Some(n)=data.runs{focus.push(value("Off-ball runs",n.to_string()));}
            }
            if matches!(role.as_str(),"CAM"|"W"|"FW"){
                if let Some(n)=data.key_passes{focus.push(value("Key passes",n.to_string()));}
            }
            if !focus.is_empty(){imported=data.games;}
        }
    }
    if let Some(row)=line.filter(|_|!measured && imported==0){
        if role=="GK" && row.faced>0 {
            let mut metric=value("Save percentage",format!("{:.0}%",100.*f64::from(row.paired_saves)/f64::from(row.faced)));
            metric.note=format!("{} / {} on target",row.paired_saves,row.faced).into();
            focus.insert(0,metric);
        }
        if role=="ST" && row.paired_shots>0 {
            let mut metric=value("Shot conversion",format!("{:.0}%",100.*f64::from(row.paired_goals)/f64::from(row.paired_shots)));
            metric.note=format!("{} / {} shots",row.paired_goals,row.paired_shots).into();
            focus.insert(0,metric);
        }
    }
    let source=if let Some(obs)=observed.filter(|_|measured){
        let n=obs.source.len();
        let label=match obs.job.as_str(){
            "WCB"=>"Outside CB","CCB"=>"Central CB","CB4"=>"CB in a four",
            "DM1"=>"Lone pivot","DM2"=>"Double pivot","WM3"=>"Wide midfielder",_=>role.as_str()
        };
        ui.set_d_focus_role(label.into());
        format!("Video · {n} match{}",if n==1{""}else{"es"})
    }else if imported>0 {format!("{imported} approved match{}",if imported==1{""}else{"es"})}else{"Match reports".to_string()};
    let all_video = observed.map(|o|o.all_fields()).unwrap_or_default();
    ui.set_d_video_all(ModelRc::new(VecModel::from(all_video)));
    let ptraits = playstyle_traits(s, observed);
    ui.set_d_playstyle_traits(ModelRc::new(VecModel::from(ptraits)));
    focus.truncate(5);
    ui.set_d_focus(ModelRc::new(VecModel::from(focus)));
    ui.set_d_focus_source(source.into());
}

#[cfg(test)]
mod tests {
    use super::*;
    use slint::Model;
    #[test]
    fn season_gap_and_sources_are_explicit() {
        let season=crate::scouting_season::Season {
            apps:47,roles:[("CDM".into(),13),("ST".into(),26)].into(),..Default::default()
        };
        assert_eq!(appearances(&season).note,"8 without role");
        assert_eq!(appearances(&crate::scouting_season::Season{minimum:true,..season}).note,"8+ without role");
        let rows=notes(Some(&["4 of 7 passes".into()]),&["4 of 7 passes".into(),"9 saves".into()]);
        assert_eq!(rows.row_count(),2);
        assert_eq!(rows.row_data(0).unwrap(),"4 of 7 passes");
        assert_eq!(rows.row_data(1).unwrap(),"9 saves");
    }
}
