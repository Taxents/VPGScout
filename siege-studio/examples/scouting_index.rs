//! Build the same production index without compiling or opening the Slint shell.
//! Used for repeated offline matchday trials against disposable database copies.
#![allow(dead_code)]
#[cfg(not(test))]
#[path = "../src/library.rs"]
mod db;
#[cfg(not(test))]
#[path = "../src/identity.rs"]
mod identity;
#[cfg(not(test))]
#[path = "../src/rating.rs"]
mod rating;
#[cfg(not(test))]
#[path = "../src/scouting_attributes.rs"]
mod scouting_attributes;
#[cfg(not(test))]
#[path = "../src/scouting_cache.rs"]
mod scouting_cache;
#[cfg(not(test))]
#[path = "../src/scouting_history.rs"]
mod scouting_history;
#[cfg(not(test))]
#[path = "../src/scouting_scope.rs"]
mod scouting_scope;
#[cfg(not(test))]
#[path = "../src/scouting_season.rs"]
mod scouting_season;
#[cfg(not(test))]
#[path = "../src/scouting_stats.rs"]
mod scouting_stats;

#[cfg(not(test))]
fn main() -> Result<(), String> {
    let mut args = std::env::args_os().skip(1);
    let force = match args.next().as_deref().and_then(|s| s.to_str()) {
        Some("--refresh-scouting") => false,
        Some("--rebuild-scouting") => true,
        _ => return Err("Supply --refresh-scouting or --rebuild-scouting and a test database".into()),
    };
    let path = std::path::PathBuf::from(args.next().ok_or("Missing test database")?);
    let started = std::time::Instant::now();
    let (cards, changed) = rating::refresh_ratings(&path, force)?;
    println!("{cards} scouting cards. Rebuilt {changed}. {:?}", started.elapsed());
    Ok(())
}
