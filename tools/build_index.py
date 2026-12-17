#!/usr/bin/env python3
"""Generate INDEX.md and manifest.json for the unified FC 27 11v11 VPG research dataset."""

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

INCLUDED_TOP_FILES = ["00_START_HERE.md"]
INCLUDED_DIRS = [
    ("01_mechanics", "Verified FC 27 Game-Engine Mechanics, Attributes, PlayStyles & GK Physics"),
    ("02_clubs_builds", "Clubs Season 3 Economy (L70 / 1,869 AP), Archetypes & VPG-Legal Meta Builds"),
    ("03_vpg_rules_and_scene", "Official VPG Rulebooks, Tier Structure, Glossary & Patch Timeline"),
    ("04_11v11_profile", "Unified Competitive 11v11 VPG Profile & AI Coaching Framework"),
    ("05_vod_studies", "Empirical Post-TU 1.3.0 VPG Twitch VOD Studies (3 EP + 2 Elite) & Event Log"),
    ("06_data", "Live VPG Season 20 API CSVs/JSONs & Machine-Readable Structured Datasets"),
    ("tools", "Data Fetching, Twitch VOD Discovery & Index Maintenance Scripts"),
    (".agents/skills", "Database-Powered FC 27 11v11 VPG Workspace Skills"),
]

SKIP_SUBDIRS = {"raw", "__pycache__"}


def extract_title(path: Path) -> str:
    if path.suffix.lower() == ".md":
        try:
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = line.strip()
                if s.startswith("# "):
                    return s[2:].strip()
        except Exception:
            pass
    if path.suffix.lower() == ".json":
        return "Machine-readable JSON dataset"
    if path.suffix.lower() == ".jsonl":
        return "Machine-readable JSONL event log"
    if path.suffix.lower() == ".csv":
        return "Tabular CSV dataset"
    if path.suffix.lower() == ".py":
        return "Python utility script"
    if path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
        return "Visual reference chart"
    return path.name


def main() -> None:
    manifest = {
        "name": "FC 27 11v11 VPG Unified Research & AI Coaching Dataset",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "game_version": "FC 27 TU 1.3.0 / Season 3 (Level 70, 1,869 AP)",
        "entry_point": "00_START_HERE.md",
        "sections": [],
        "total_files": 0,
    }

    md_lines = [
        "# Workspace Index — FC 27 11v11 VPG Research Dataset",
        "",
        f"> Auto-generated on `{manifest['generated_utc']}` by `tools/build_index.py`. Start at [00_START_HERE.md](00_START_HERE.md).",
        "",
    ]

    all_count = 0

    # Top-level entry docs
    top_entries = []
    for fname in INCLUDED_TOP_FILES:
        p = ROOT / fname
        if p.exists():
            all_count += 1
            top_entries.append({
                "path": fname,
                "title": extract_title(p),
                "bytes": p.stat().st_size,
                "type": p.suffix.lstrip("."),
            })

    manifest["sections"].append({
        "directory": ".",
        "description": "Entry Point",
        "files": top_entries,
    })

    for dirname, desc in INCLUDED_DIRS:
        dpath = ROOT / dirname
        if not dpath.exists():
            continue
        files = []
        for p in sorted(dpath.rglob("*")):
            if p.is_dir():
                continue
            if any(part in SKIP_SUBDIRS for part in p.relative_to(dpath).parts):
                continue
            rel = p.relative_to(ROOT).as_posix()
            all_count += 1
            files.append({
                "path": rel,
                "title": extract_title(p),
                "bytes": p.stat().st_size,
                "type": p.suffix.lstrip("."),
            })

        manifest["sections"].append({
            "directory": dirname,
            "description": desc,
            "files": files,
        })

        md_lines.append(f"## `{dirname}/` — {desc}")
        md_lines.append("")
        md_lines.append("| File | Description | Size |")
        md_lines.append("|---|---|---:|")
        for f in files:
            kb = f"{f['bytes'] / 1024:.1f} KB"
            md_lines.append(f"| [{f['path']}]({f['path']}) | {f['title']} | {kb} |")
        md_lines.append("")

    manifest["total_files"] = all_count

    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (ROOT / "INDEX.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Indexed {all_count} files -> INDEX.md and manifest.json")


if __name__ == "__main__":
    main()
