use std::env;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    println!("cargo:rerun-if-changed=ui");
    println!("cargo:rerun-if-changed=../config/taxonomy.json");
    println!("cargo:rerun-if-changed=assets/vpgscout.ico");

    let config = slint_build::CompilerConfiguration::new()
        .with_style("fluent-dark".into());
    slint_build::compile_with_config("ui/app.slint", config)
        .expect("Slint UI compilation failed");

    // Embed VPGScout Windows executable icon & version metadata using MSVC rc.exe (zero extra crates).
    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
        let ico = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap())
            .join("assets")
            .join("vpgscout.ico");
        if ico.is_file() {
            let rc_path = out_dir.join("vpgscout.rc");
            let res_path = out_dir.join("vpgscout.res");
            let ico_escaped = ico.to_string_lossy().replace('\\', "\\\\");
            let rc_content = format!("1 ICON \"{ico_escaped}\"\n");
            if std::fs::write(&rc_path, rc_content).is_ok() {
                if let Ok(status) = Command::new("rc.exe")
                    .args(["/nologo", "/fo"])
                    .arg(&res_path)
                    .arg(&rc_path)
                    .status()
                {
                    if status.success() && res_path.is_file() {
                        println!("cargo:rustc-link-arg={}", res_path.display());
                    }
                }
            }
        }
    }
}
