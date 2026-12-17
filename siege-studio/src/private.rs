//! Private registrations are independent of VPG. Only completed folders enter Match Room.
use crate::{locate_ai_work_root, spawn_hidden_python, AppWindow};
use serde::Deserialize;
use slint::{ComponentHandle, ModelRc, VecModel};
use std::{
    cell::RefCell,
    io::{BufRead, BufReader},
    path::Path,
    rc::Rc,
    sync::Arc,
};

#[derive(Deserialize)]
struct Source {
    path: Option<String>,
    vod: Option<String>,
    start: Option<u32>,
}

#[derive(Deserialize)]
struct Import {
    run_id: String,
    home: String,
    away: String,
    created: String,
    parts: Vec<Source>,
}

fn read(root: &Path) -> Vec<Import> {
    let mut items = Vec::new();
    if let Ok(files) = std::fs::read_dir(root.join(".private")) {
        for entry in files.flatten() {
            if !entry.file_type().is_ok_and(|t| t.is_dir()) {
                continue;
            }
            let path = entry.path().join("source.json");
            if path.is_symlink() || !path.metadata().is_ok_and(|m| m.len() < 65536) {
                continue;
            }
            let Ok(data) = std::fs::read(path) else {
                continue;
            };
            let Ok(item) = serde_json::from_slice::<Import>(&data) else {
                continue;
            };
            if !item.run_id.starts_with("private_")
                || !item
                    .run_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
            {
                continue;
            }
            items.push(item)
        }
    }
    items.sort_by(|a, b| b.created.cmp(&a.created));
    items
}

pub fn install(u: &AppWindow, dir: &Path, rt: Arc<tokio::runtime::Runtime>) {
    let items = Rc::new(RefCell::new(Vec::new()));
    let list = items.clone();
    let weak = u.as_weak();
    let folder = dir.to_owned();
    u.on_private_list(move || {
        let Some(u) = weak.upgrade() else { return };
        let entries = read(&folder);
        let labels = entries
            .iter()
            .map(|e| {
                let action = if folder.join(&e.run_id).join("match_analysis.json").is_file() {
                    "Open"
                } else {
                    "Resume"
                };
                format!(
                    "{action}    {} vs {}    {}",
                    e.home,
                    e.away,
                    e.created.get(..10).unwrap_or("")
                )
                .into()
            })
            .collect::<Vec<slint::SharedString>>();
        *list.borrow_mut() = entries;
        u.set_private_items(ModelRc::new(VecModel::from(labels)));
    });
    let weak = u.as_weak();
    let folder = dir.to_owned();
    u.on_private_pick(move |i| {
        let Some(u) = weak.upgrade() else { return };
        let entries = items.borrow();
        let Some(e) = entries.get(i as usize) else {
            return;
        };
        if folder.join(&e.run_id).join("match_analysis.json").is_file() {
            u.set_vod_import_open(false);
            u.invoke_queue_open_run(e.run_id.clone().into());
            return;
        }
        let src = e
            .parts
            .iter()
            .map(|p| {
                p.path.clone().unwrap_or_else(|| {
                    format!(
                        "https://www.twitch.tv/videos/{}?t={}s",
                        p.vod.as_deref().unwrap_or_default(),
                        p.start.unwrap_or_default()
                    )
                })
            })
            .collect::<Vec<_>>()
            .join("|");
        u.set_vod_import_src(src.into());
        u.set_vod_import_home(e.home.clone().into());
        u.set_vod_import_away(e.away.clone().into());
        u.set_vod_import_id("".into());
        u.set_private_message(
            "Saved recording selected. Import privately to resume analysis.".into(),
        );
    });
    let weak = u.as_weak();
    let dir = dir.to_owned();
    u.on_start_vod_analysis(move |source,home,away,label|{
        let Some(u)=weak.upgrade() else{return};
        if u.get_busy(){return}
        if source.trim().is_empty(){u.set_private_message("Enter a recording path or public Twitch archive.".into());return}
        u.set_busy(true);
        u.set_private_message("Checking private recording…".into());
        let target=dir.clone();
        let ui=weak.clone();
        rt.spawn_blocking(move ||{
            let mut result=String::new();
            if let Ok(mut child)=spawn_hidden_python(&locate_ai_work_root(),&[
                "-m","siege_ai_v2.private_import","--video",source.trim(),"--home",home.trim(),
                "--away",away.trim(),"--label",label.trim(),"--runs-dir",&target.to_string_lossy()]){
                if let Some(output)=child.stdout.take(){
                    for line in BufReader::new(output).lines().map_while(Result::ok){
                        if let Some(rest)=line.strip_prefix("PROGRESS|"){
                            let mut parts=rest.splitn(3,'|').skip(1);
                            if let (Some(pct),Some(msg))=(parts.next(),parts.next()){
                                let txt=format!("{pct}%    {msg}");
                                let ui=ui.clone();
                                let _=slint::invoke_from_event_loop(move ||if let Some(u)=ui.upgrade(){u.set_private_message(txt.into());});
                            }
                        }
                        if let Some(rest)=line.strip_prefix("PRIVATE|"){result=rest.to_owned()}
                    }
                }
                if !child.wait().is_ok_and(|s|s.success()){result.clear()}
            }
            let _=slint::invoke_from_event_loop(move ||if let Some(u)=ui.upgrade(){
                u.set_busy(false);
                u.invoke_private_list();
                if let Some(rid)=result.strip_prefix("ready|"){
                    u.set_vod_import_open(false);
                    u.set_private_message("".into());
                    u.invoke_queue_open_run(rid.into());
                }else if result.starts_with("saved|"){
                    u.set_private_message("Saved privately. Resume when FC is closed and the process list is available.".into());
                }else{
                    u.set_private_message("Import unsuccessful. Check the source, team names and worker availability.".into());
                }
            });
        });
    });
}
