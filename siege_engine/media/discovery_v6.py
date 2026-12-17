"""Multi-Platform & Local-Recording VOD Discovery (YouTube via yt-dlp + Local OBS/ShadowPlay).

Extends VOD discovery beyond 7-day-expiring Twitch VODs without recording live streams:
  1. `scan_local_recordings()`: matches local `.mp4`/`.mkv`/`.ts` recordings in `Videos/`
     by timestamp against unanalyzed VPG fixtures (`kickoff_utc +- tolerance_min`).
  2. `search_youtube_vods()`: queries YouTube via local `yt-dlp` (zero cloud/API keys)
     for club match uploads that survive Twitch's 7-14 day VOD expiration.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess


VIDEO_EXTS = frozenset({".mp4", ".mkv", ".ts", ".mov", ".flv"})


@dataclass(frozen=True)
class DiscoveredVod:
    match_id: int
    source_type: str  # "local_file" | "youtube_vod"
    locator: str      # absolute file path or YouTube URL
    title: str
    delta_min: float


def _parse_iso_utc(s: str) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def scan_local_recordings(
    conn,
    folders: list[str | Path] | None = None,
    *,
    tolerance_min: float = 45.0,
    min_size_mb: float = 40.0,
) -> list[DiscoveredVod]:
    """Match local OBS/ShadowPlay recordings against completed fixtures without active video."""
    if folders is None:
        home = Path.home()
        folders = [home / "Videos", home / "Videos" / "Captures", home / "Videos" / "OBS"]
    files: list[tuple[Path, datetime]] = []
    min_bytes = int(min_size_mb * 1024 * 1024)
    for root in folders:
        p = Path(root)
        if not p.is_dir():
            continue
        for fp in p.rglob("*"):
            if fp.is_file() and fp.suffix.lower() in VIDEO_EXTS:
                try:
                    st = fp.stat()
                    if st.st_size >= min_bytes:
                        mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
                        files.append((fp, mtime))
                except OSError:
                    continue
    if not files:
        return []

    rows = conn.execute(
        """SELECT f.match_id, f.home_team, f.away_team, f.kickoff_utc
           FROM fixtures f
           WHERE f.status='complete' AND f.is_forfeit=0
             AND f.match_id NOT IN (SELECT match_id FROM video_active)
           ORDER BY f.kickoff_utc DESC LIMIT 300"""
    ).fetchall()

    hits: list[DiscoveredVod] = []
    for mid, ht, at, ko_str in rows:
        ko = _parse_iso_utc(ko_str or "")
        if ko is None:
            continue
        best: tuple[float, Path] | None = None
        for fp, mtime in files:
            # Recording finishes ~15-25 min after kickoff
            delta_m = abs((mtime - ko).total_seconds() / 60.0 - 18.0)
            if delta_m <= tolerance_min and (best is None or delta_m < best[0]):
                best = (delta_m, fp)
        if best is not None:
            hits.append(
                DiscoveredVod(
                    match_id=int(mid),
                    source_type="local_file",
                    locator=str(best[1]),
                    title=f"{ht} vs {at} ({best[1].name})",
                    delta_min=round(best[0], 1),
                )
            )
    return hits


def search_youtube_vods(
    home_team: str,
    away_team: str,
    *,
    max_results: int = 4,
    timeout: float = 15.0,
) -> list[dict]:
    """Search YouTube for a VPG match upload using local `yt-dlp` (optional, never raises)."""
    query = f"ytsearch{int(max_results)}:VPG {home_team} {away_team}"
    try:
        proc = subprocess.run(
            ["yt-dlp", "--dump-json", "--flat-playlist", "--no-warnings", query],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not proc.stdout:
            return []
        out = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                vid = obj.get("id")
                if vid:
                    out.append(
                        {
                            "id": str(vid),
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "title": str(obj.get("title") or ""),
                            "duration": obj.get("duration"),
                            "channel": str(obj.get("channel") or obj.get("uploader") or ""),
                        }
                    )
            except Exception:
                continue
        return out
    except Exception:
        return []
